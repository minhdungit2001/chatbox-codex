import asyncio
import logging
import os
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from PIL import Image

from .codex import CodexClient, CodexError
from .files import RuntimeFiles, safe_filename
from .sandbox import ATTACHMENTS, guest_permissions, guest_sandbox_ready, sandbox_ready

logger = logging.getLogger(__name__)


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

    def start_turn(self, session_id, prompt, images, model: str | None = None, *, guest: bool = False, agent_prompt: str = ""):
        local_id = self.store.create_turn(session_id, prompt, images)
        run = Run(session_id=session_id, local_id=local_id, client=self.codex)
        self.active = run
        self.task = asyncio.create_task(self._run(run, prompt, images, model, guest, agent_prompt))

    async def delete_session(self, session_id: str, thread_id: str | None):
        self.deleting = True
        try:
            self.store.mark_deleting(session_id)
            if thread_id is not None:
                if await self.prepare() != "ready":
                    raise CodexError("Codex chưa sẵn sàng để xóa lịch sử. Hãy thử lại.")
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

    async def _run(self, run, prompt, images, model: str | None, guest: bool, agent_prompt: str):
        status = "interrupted"
        error = None
        attachment_dir = None
        output = None
        try:
            session = self.store.session(run.session_id)
            output = self.files.output_dir(run.session_id, run.local_id)
            if guest:
                run.client = CodexClient(
                    output.parent, lambda method, params: self._notify(method, params, run.client),
                    guest_permissions(output.parent), expected_profile="chatbox-guest",
                )
                await run.client.start()
            run.thread_id = await run.client.open_thread(session["thread_id"], output.parent)
            if run.stop_requested:
                return
            if session["thread_id"] is None:
                self.store.bind_thread(run.session_id, run.thread_id)
            inputs = [{"type": "text", "text": prompt}] if prompt else []
            mode = agent_prompt or "Use normal assistant behavior. Prior role selections have ended."
            inputs.append({"type": "text", "text": f"[ChatBox mode for this turn only] {mode}"})
            inputs.append({"type": "text", "text": (
                f"[ChatBox output] Save all files produced for this request under {output}. "
                "Use this directory even when a request mentions the runtime-data root. "
                "Use descriptive lowercase ASCII filenames with hyphens and the correct extension, such as anh-ket-qua.png. "
                "Link delivered files using their full paths. ChatBox imports native image generation results automatically."
            )})
            image_ids = self.store.session_image_ids(run.session_id)
            if image_ids:
                attachment_dir = TemporaryDirectory(dir=ATTACHMENTS)
                inputs.extend(self._attachment_inputs(run.session_id, Path(attachment_dir.name), image_ids, images))
            params = {"threadId": run.thread_id, "input": inputs, "cwd": str(output)}
            if model is not None:
                params["model"] = model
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
                    if method == "item/completed" and params["item"]["type"] == "imageGeneration":
                        self._save_generated_image(output, params["item"])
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
            if attachment_dir is not None:
                try:
                    attachment_dir.cleanup()
                except OSError:
                    self.sandbox_ok = False
                    self.guest_sandbox_ok = False
                    self._set_connection("sandbox")
                    logger.exception("Unable to remove temporary attachments")
            if output is not None and status == "completed":
                try:
                    for file in self.files.normalize_outputs(output.relative_to(self.workspace).as_posix()):
                        path = file["path"]
                        run.items[f"output:{path}"] = {"id": f"output:{path}", "type": "output", **file}
                except OSError:
                    logger.exception("Unable to list turn outputs")
            self.active = None
            self.store.update_turn(run.local_id, run.items, status, error)

    def _save_generated_image(self, output: Path, item: dict):
        if item.get("failure") or not item.get("savedPath"):
            return
        try:
            root = (Path(os.environ["CODEX_HOME"]) / "generated_images").resolve(strict=True)
            source = Path(item["savedPath"]).resolve(strict=True)
            if not source.is_relative_to(root) or not source.is_file():
                return
            with source.open("rb") as stream:
                content = stream.read(32 * 1024 * 1024 + 1)
            if len(content) > 32 * 1024 * 1024:
                return
            with Image.open(BytesIO(content), formats=["PNG", "JPEG", "WEBP"]) as image:
                extension = image.format.lower()
                image.verify()
            relative = output.relative_to(self.workspace).as_posix()
            name = safe_filename("anh-ket-qua", suffix=f".{extension}", unique=True)
            self.files.save(f"{relative}/{name}", content)
        except (KeyError, OSError, ValueError, Image.DecompressionBombError):
            logger.warning("Unable to import Codex-generated image", exc_info=True)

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
                f"[ChatBox attachments] This session's original attachments are available in "
                f"{directory} for this turn. Files are numbered by upload order. Commands can "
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
