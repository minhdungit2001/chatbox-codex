import asyncio
import logging
import os
from base64 import b64decode
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from PIL import Image

from .codex import CodexClient, CodexError
from .editor import describe_image_result, display_size, read_image_request
from .files import IMAGE_MIME, RuntimeFiles, asset_mime, raster_signature, safe_filename
from .sandbox import ATTACHMENTS, guest_permissions, guest_sandbox_ready, sandbox_ready

logger = logging.getLogger(__name__)
SKILLS_DIRECTORY = Path("/etc/codex/skills")
EDITOR_INSTRUCTIONS = Path("/app/agents/editor.md")
MAX_GENERATED_IMAGE_BYTES = 32 * 1024 * 1024
EDITOR_COORDINATOR_MODEL = "gpt-6.2-sol"


@dataclass
class Run:
    session_id: str
    local_id: str
    client: CodexClient
    events: asyncio.Queue = field(default_factory=asyncio.Queue)
    items: dict = field(default_factory=dict)
    thread_id: str | None = None
    turn_id: str | None = None
    stop_requested: bool = False


class ChatService:
    def __init__(self, store, workspace, data_dir, files: RuntimeFiles):
        self.store = store
        self.workspace = workspace
        self.data_dir = data_dir
        self.files = files
        self.codex = CodexClient(workspace / "output", self._notify)
        self.active = None
        self.task = None
        self.deleting = False
        self.sandbox_ok = False
        self.checked_sandbox = False
        self.guest_sandbox_ok = None
        self.connection_state = "checking"
        self.connection_lock = asyncio.Lock()

    def readiness(self, *, guest: bool = False) -> str:
        if guest and self.guest_sandbox_ok is False:
            return "sandbox"
        if guest and self.guest_sandbox_ok is None and self.connection_state == "ready":
            return "checking"
        return self.connection_state

    def _set_connection(self, state: str) -> str:
        if self.connection_state != state:
            self.connection_state = state
            self.store.on_change()
        return state

    async def monitor_connection(self):
        while True:
            if self.connection_state not in {"ready", "sandbox"}:
                await self.prepare()
            await asyncio.sleep(15)

    async def prepare(self, *, guest: bool = False):
        async with self.connection_lock:
            if not self.checked_sandbox:
                self.sandbox_ok = await sandbox_ready(self.workspace, self.data_dir)
                self.checked_sandbox = True
            if not self.sandbox_ok:
                return self._set_connection("sandbox")
            if guest and self.guest_sandbox_ok is None:
                self.guest_sandbox_ok = await guest_sandbox_ready(self.workspace)
                self.store.on_change()
            if guest and not self.guest_sandbox_ok:
                return "sandbox"
            if self.active is not None:
                return self._set_connection("ready")
            try:
                if self.codex.process is None or self.codex.process.returncode is not None:
                    await self.codex.close()
                    await self.codex.start()
                return self._set_connection("ready" if await self.codex.account_ready() else "auth")
            except (CodexError, OSError):
                return self._set_connection("offline")

    def start_turn(
        self, session_id, prompt, images, model: str | None = None, *,
        guest: bool = False, skill_name: str | None = None, reference_path: str | None = None,
    ):
        local_id = self.store.create_turn(session_id, prompt, images, reference_path)
        run = Run(session_id=session_id, local_id=local_id, client=self.codex)
        self.active = run
        self.task = asyncio.create_task(self._run(run, prompt, images, model, guest, skill_name, reference_path))

    async def delete_session(self, session_id: str, *thread_ids: str | None):
        self.deleting = True
        try:
            self.store.mark_deleting(session_id)
            if any(thread_ids):
                if await self.prepare() != "ready":
                    raise CodexError("Codex chưa sẵn sàng để xóa lịch sử. Hãy thử lại.")
                for thread_id in dict.fromkeys(filter(None, thread_ids)):
                    await self.codex.delete_thread(thread_id)
            self.files.delete_session(session_id)
            for image_id in self.store.session_image_ids(session_id):
                (self.store.uploads / image_id).unlink(missing_ok=True)
            self.store.delete_session(session_id)
        finally:
            self.deleting = False

    def _notify(self, method, params, client: CodexClient | None = None):
        if method == "transport/closed" and client is None:
            self._set_connection("offline")
        run = self.active
        if run is None or run.client is not (client or self.codex):
            return
        if method == "transport/closed" or (
            run.thread_id is not None and params.get("threadId") == run.thread_id
        ):
            run.events.put_nowait((method, params))

    async def _run(self, run, prompt, images, model: str | None, guest: bool, skill_name: str | None,
                   reference_path: str | None):
        status = "interrupted"
        error = None
        attachment_dir = None
        editor_work = None
        editor_image = None
        image_attempted = False
        output = None
        sources = {}
        selected_source = None
        try:
            session = self.store.session(run.session_id)
            editor = skill_name == "editor"
            thread_id = session["editor_thread_id" if editor else "thread_id"]
            image_ids = self.store.session_image_ids(run.session_id)
            if editor or image_ids:
                attachment_dir = TemporaryDirectory(dir=ATTACHMENTS)
            if editor:
                staged = Path(attachment_dir.name)
                editor_work = staged / "work"
                editor_work.mkdir()
                output = editor_work
                workspace = editor_work
            else:
                output = self.files.output_dir(run.session_id, run.local_id)
                workspace = output.parent
            if guest or editor_work is not None:
                if thread_id:
                    await self.codex.release_thread(thread_id)
                run.client = CodexClient(
                    workspace, lambda method, params: self._notify(method, params, run.client),
                    guest_permissions(workspace), expected_profile="chatbox-guest",
                )
                await run.client.start()
            instructions = None
            if editor:
                instructions = EDITOR_INSTRUCTIONS.read_text(encoding="utf-8").split("---", 2)[-1].strip()
            run.thread_id = await run.client.open_thread(thread_id, workspace, developer_instructions=instructions)
            if run.stop_requested:
                return
            if thread_id is None:
                self.store.bind_thread(run.session_id, run.thread_id, editor=editor)
            inputs = [{"type": "text", "text": prompt}] if prompt else []
            if skill_name is None:
                inputs.append({"type": "text", "text": (
                    "[ChatBox mode for this turn only] Use normal assistant behavior. "
                    "Prior role selections have ended."
                )})
            elif not editor:
                inputs.append({
                    "type": "skill",
                    "name": skill_name,
                    "path": str(SKILLS_DIRECTORY / skill_name / "SKILL.md"),
                })
            if editor_work is not None:
                if thread_id is None:
                    previous = self.store.recent_prompts(run.session_id)
                    if previous:
                        inputs.append({"type": "text", "text": (
                            "[Earlier user requests from this ChatBox session, for context only]\n"
                            + "\n".join(previous)
                        )})
                raw_input = staged / "input"
                raw_input.mkdir()
                current = [self.files.input_path(run.session_id, image["id"]) for image in images]
                recent = self.store.recent_output_images(run.session_id)
                history = [self.files.input_path(run.session_id, image_id) for image_id in image_ids[-4:]]
                candidates = list(dict.fromkeys([*current, *([reference_path] if reference_path else []), *recent, *history]))
                sources = await asyncio.to_thread(self._stage_editor_inputs, raw_input, candidates)
                if reference_path:
                    selected_source = next((name for name, (path, _) in sources.items() if path == reference_path), None)
                    if selected_source is None:
                        raise CodexError("Không tìm thấy ảnh raw đã chọn.")
                source_listing = "\n".join(
                    f"{name}: {file} ({path})" for name, (path, file) in sources.items()
                ) or "(none)"
                inputs.append({"type": "text", "text": (
                    "[ChatBox Editor inputs for this turn]\n"
                    f"Explicitly selected source: {selected_source or '(none)'}. "
                    "If selected, it is the required base for this delivery. Use its staged raw path. "
                    f"Current-turn upload paths: {', '.join(current) or '(none)'}. "
                    f"Available raw sources by ID:\n{source_listing}"
                )})
            else:
                inputs.append({"type": "text", "text": (
                    f"[ChatBox output] Save all files produced for this request under {output}. "
                    "Use this directory even when a request mentions the runtime-data root. "
                    "Use descriptive lowercase ASCII filenames with hyphens and the correct extension, such as anh-ket-qua.png. "
                    "Link delivered files using their full paths. ChatBox imports native image generation results automatically."
                )})
                if image_ids:
                    raw_input = Path(attachment_dir.name) / "input"
                    raw_input.mkdir()
                    inputs.extend(await asyncio.to_thread(self._attachment_inputs, run.session_id, raw_input, image_ids, images))
            params = {"threadId": run.thread_id, "input": inputs, "cwd": str(output)}
            turn_model = EDITOR_COORDINATOR_MODEL if editor else model
            if turn_model is not None:
                params["model"] = turn_model
            result = await run.client.request("turn/start", params)
            run.turn_id = result["turn"]["id"]
            if run.stop_requested:
                try:
                    await self._interrupt(run)
                except CodexError:
                    # Keep ownership until the turn finishes or the transport closes.
                    pass
            while True:
                method, params = await run.events.get()
                if method == "transport/closed":
                    raise CodexError("Mất kết nối với Codex trong khi chạy.")
                if method == "turn/completed" and params["turn"]["id"] == run.turn_id:
                    turn = params["turn"]
                    status = turn["status"]
                    if status == "failed":
                        error = (turn.get("error") or {}).get("message", "Codex gặp lỗi.")
                    break
                if params.get("turnId") == run.turn_id:
                    if method == "item/started" and params["item"]["type"] == "imageGeneration":
                        image_attempted = True
                    if method == "item/completed" and params["item"]["type"] == "imageGeneration":
                        image_attempted = True
                        if not editor:
                            self._save_generated_image(output, params["item"])
                        elif editor_image is None and not run.stop_requested:
                            item = params["item"]
                            content = await asyncio.to_thread(self._editor_image_bytes, run.thread_id, item)
                            if content:
                                editor_image = (item, content)
                    if self._apply_item(run, method, params):
                        self.store.update_turn(run.local_id, run.items)
        except CodexError as exc:
            status, error = "failed", str(exc)
        except (KeyError, TypeError, ValueError, OSError):
            status, error = "failed", "Codex trả về dữ liệu không hợp lệ."
            if run.client is self.codex:
                await self.codex.close()
        finally:
            if run.client is not self.codex:
                await run.client.close()
            if editor_work is not None and status == "completed":
                if run.stop_requested:
                    status = "interrupted"
                else:
                    try:
                        delivered = await asyncio.to_thread(
                            self._publish_editor, run, editor_work, sources, selected_source, editor_image, image_attempted,
                        )
                        if delivered:
                            path = delivered["path"]
                            run.items[f"output:{path}"] = {"id": f"output:{path}", "type": "output", **delivered}
                            reference_path = reference_path or delivered.get("source_image")
                        elif run.stop_requested:
                            status = "interrupted"
                    except (OSError, ValueError) as exc:
                        report = str(exc) if isinstance(exc, ValueError) else "Không lưu được tệp GPT Image."
                        status, error = "failed", f"Chưa có ảnh Editor mới. {report}"
                        logger.warning("Unable to publish Editor output", exc_info=True)
            if attachment_dir is not None:
                try:
                    attachment_dir.cleanup()
                except OSError:
                    self.sandbox_ok = False
                    self.guest_sandbox_ok = False
                    self._set_connection("sandbox")
                    logger.exception("Unable to remove temporary attachments")
            if output is not None and editor_work is None and status == "completed":
                try:
                    for file in self.files.normalize_outputs(output.relative_to(self.workspace).as_posix()):
                        path = file["path"]
                        run.items[f"output:{path}"] = {"id": f"output:{path}", "type": "output", **file}
                except OSError:
                    logger.exception("Unable to list turn outputs")
            self.active = None
            self.store.update_turn(run.local_id, run.items, status, error, reference_path)

    def _save_generated_image(self, output: Path, item: dict):
        if item.get("failure") or not item.get("savedPath"):
            return
        try:
            root = (Path(os.environ["CODEX_HOME"]) / "generated_images").resolve(strict=True)
            source = Path(item["savedPath"]).resolve(strict=True)
            if not source.is_relative_to(root) or not source.is_file():
                return
            with source.open("rb") as stream:
                content = stream.read(MAX_GENERATED_IMAGE_BYTES + 1)
            if len(content) > MAX_GENERATED_IMAGE_BYTES:
                return
            with Image.open(BytesIO(content), formats=["PNG", "JPEG", "WEBP"]) as image:
                extension = image.format.lower()
                image.verify()
            relative = output.relative_to(self.workspace).as_posix()
            name = safe_filename("anh-ket-qua", suffix=f".{extension}", unique=True)
            self.files.save(f"{relative}/{name}", content)
        except (KeyError, OSError, ValueError, Image.DecompressionBombError):
            logger.warning("Unable to import Codex-generated image", exc_info=True)

    @staticmethod
    def _editor_image_bytes(thread_id: str, item: dict) -> bytes | None:
        if item.get("failure") or item.get("status") != "completed":
            return None
        try:
            saved_path = item.get("savedPath")
            if saved_path:
                root = (Path(os.environ["CODEX_HOME"]) / "generated_images").resolve()
                source = Path(saved_path).resolve()
                if source.parent != root / thread_id:
                    return None
                if source.is_file():
                    with source.open("rb") as stream:
                        content = stream.read(MAX_GENERATED_IMAGE_BYTES + 1)
                    return content if 0 < len(content) <= MAX_GENERATED_IMAGE_BYTES else None
            inline = item.get("result")
            if isinstance(inline, str) and len(inline) <= 4 * ((MAX_GENERATED_IMAGE_BYTES + 2) // 3):
                content = b64decode(inline, validate=True)
                return content if 0 < len(content) <= MAX_GENERATED_IMAGE_BYTES else None
        except (KeyError, OSError, ValueError):
            logger.warning("Unable to read GPT Image result", exc_info=True)
        return None

    def _stage_editor_inputs(self, directory: Path, candidates: list[str]) -> dict[str, tuple[str, Path]]:
        sources = {}
        for path in candidates:
            try:
                stream = self.files.open(path)
            except FileNotFoundError:
                continue
            with stream:
                if (raster_signature(stream.read(12)) or asset_mime(path)) not in IMAGE_MIME:
                    continue
                stream.seek(0)
                source_id = f"image-{len(sources) + 1}"
                target = directory / f"{source_id}-{Path(path).name}"
                with target.open("wb") as staged:
                    copyfileobj(stream, staged)
            sources[source_id] = (path, target)
        return sources

    def _publish_editor(self, run: Run, directory: Path, sources: dict[str, tuple[str, Path]],
                        selected_source: str | None, generated: tuple[dict, bytes] | None, image_attempted: bool):
        if generated is None:
            if image_attempted:
                raise ValueError("GPT Image không trả về tệp ảnh dùng được.")
            return None

        item, content = generated
        notes = []
        try:
            request = read_image_request(directory)
        except (OSError, ValueError):
            request = None
            notes.append("Chưa có thông tin đầy đủ về yêu cầu đã gửi GPT Image.")

        declared_source = request.source if request else None
        expected_source = selected_source or declared_source
        expected_path, expected_file = sources.get(expected_source, (None, None))
        observed = item.get("inputImages") or []
        observed_file = observed[0].get("path") if observed else None
        if expected_file and observed_file and observed_file != str(expected_file):
            notes.append("Ảnh nền GPT Image ghi nhận khác ảnh nguồn dự kiến.")
        elif selected_source and request and declared_source != selected_source:
            notes.append("Ảnh nền trong yêu cầu GPT Image khác ảnh bạn đã chọn.")
        source_path = next((path for path, staged in sources.values() if str(staged) == observed_file), expected_path)

        size = request.size if request else None
        if size is None and expected_file is not None:
            size = display_size(expected_file)
            if size is None:
                notes.append("Chưa đọc được kích thước ảnh nguồn để đối chiếu.")
        suffix, note = describe_image_result(content, size)
        if note:
            notes.append(note)
        if run.stop_requested:
            return None
        path = f"output/{run.session_id}/{run.local_id}/anh-editor{suffix}"
        result = self.files.publish(path, BytesIO(content))
        return {
            **result,
            "source_image": source_path,
            "image_prompt": request.prompt if request else None,
            "image_generation_id": item.get("generationId"),
            "image_notes": notes,
        }

    def _attachment_inputs(self, session_id: str, directory: Path, image_ids: list[str], images: list[dict]):
        paths = {}
        for index, image_id in enumerate(image_ids, start=1):
            try:
                source = self.files.open(self.files.input_path(session_id, image_id))
            except FileNotFoundError:
                continue
            path = directory / f"{index:06d}-{image_id}"
            with source, path.open("wb") as target:
                copyfileobj(source, target)
            paths[image_id] = path

        if any(image["id"] not in paths for image in images):
            raise CodexError("Không tìm thấy tệp ảnh gốc của lượt này.")
        if not paths:
            return []
        return [
            {"type": "text", "text": (
                f"[ChatBox attachments] This session's attachment copies are available in "
                f"{directory} for this turn. These are byte-for-byte copies of the canonical raw inputs. "
                "Use them at full resolution for analysis and editing. "
                "Files are numbered by upload order. Commands can "
                "read these files directly. For video or animated images, inspect streams with ffprobe "
                "and extract representative frames with ffmpeg. For multi-picture JPEG/MPO or APNG, "
                "Pillow can read individual frames. Extract audio when requested, and distinguish "
                "frame analysis from audio analysis. Save generated files in the working directory."
            )},
            *({"type": "localImage", "path": str(paths[image["id"]])}
              for image in images if image["mime"] in {"image/png", "image/jpeg", "image/webp"}
              and not image.get("multiframe")),
        ]

    def _apply_item(self, run, method, params):
        if method == "item/agentMessage/delta":
            item_id = params["itemId"]
            item = run.items.setdefault(item_id, {"id": item_id, "type": "message", "text": ""})
            item["text"] += params["delta"]
            return True
        if method not in {"item/started", "item/completed"}:
            return False
        raw = params["item"]
        item_id = raw["id"]
        match raw["type"]:
            case "agentMessage":
                prior = run.items.get(item_id, {}).get("text", "")
                item = {"type": "message", "text": raw["text"] or prior}
            case "commandExecution":
                item = {
                    "type": "command", "text": raw["command"], "status": raw["status"],
                }
                actions = {
                    "read": "Đọc nội dung tệp",
                    "listFiles": "Liệt kê tệp",
                    "search": "Tìm kiếm nội dung",
                }
                purposes = dict.fromkeys(actions[action["type"]] for action in raw.get("commandActions", [])
                                         if action["type"] in actions)
                if purposes:
                    item["purpose"] = " · ".join(purposes)
            case "fileChange":
                item = {
                    "type": "file", "text": "\n".join(change["path"] for change in raw["changes"]),
                    "status": raw["status"],
                }
            case "mcpToolCall" | "dynamicToolCall" | "collabToolCall":
                tool = raw["tool"]
                server = raw.get("server") or raw.get("namespace")
                item = {"type": "tool", "tool": f"{server}/{tool}" if server else tool,
                        "status": raw["status"]}
                action_name = (raw.get("appContext") or {}).get("actionName")
                if action_name:
                    item["purpose"] = action_name
            case "webSearch" | "imageView" | "imageGeneration":
                labels = {"webSearch": "Tìm kiếm web", "imageView": "Xem ảnh", "imageGeneration": "Tạo ảnh"}
                item = {"type": "tool", "tool": labels[raw["type"]],
                        "status": raw.get("status") or ("completed" if method == "item/completed" else "inProgress")}
                target = raw.get("query") or raw.get("path")
                if target:
                    item["purpose"] = target
            case _:
                return False
        run.items[item_id] = {"id": item_id, **item}
        return True

    async def stop(self, session_id):
        run = self.active
        if run is None or run.session_id != session_id:
            return False
        if not run.stop_requested:
            run.stop_requested = True
            if run.turn_id is not None:
                await self._interrupt(run)
        return True

    async def _interrupt(self, run):
        try:
            await run.client.request("turn/interrupt", {
                "threadId": run.thread_id, "turnId": run.turn_id,
            })
        except CodexError:
            run.stop_requested = False
            raise

    async def close(self):
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self.codex.close()
