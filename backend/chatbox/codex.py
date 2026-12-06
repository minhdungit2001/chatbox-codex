import asyncio
import json
import os
from pathlib import Path


class CodexError(Exception):
    pass


class CodexClient:
    def __init__(self, workspace: Path, notify, options: tuple[str, ...] = (), *, expected_profile: str | None = None):
        self.workspace = workspace
        self.notify = notify
        self.options = options
        self.expected_profile = expected_profile
        self.process = None
        self.reader = None
        self.pending = {}
        self.request_id = 0
        self.loaded = set()

    async def start(self):
        self.loaded.clear()
        self.process = await asyncio.create_subprocess_exec(
            os.getenv("CHATBOX_APP_SERVER", "codex"), *self.options,
            "app-server", "--stdio", "--strict-config",
            cwd=self.workspace,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            # A 32 MiB inline image expands to about 43 MiB in JSON/base64.
            limit=48 * 1024 * 1024,
        )
        self.reader = asyncio.create_task(self._read(self.process))
        try:
            await self.request("initialize", {
                "clientInfo": {"name": "chatbox-local", "title": "ChatBox", "version": "0.1.0"},
            })
            await self._write({"method": "initialized"})
        except BaseException:
            await self.close()
            raise

    async def _write(self, value):
        if self.process is None or self.process.returncode is not None:
            raise CodexError("Tiến trình Codex đã dừng.")
        message = json.dumps(value, ensure_ascii=False).encode("utf-8")
        try:
            self.process.stdin.write(message + b"\n")
            await self.process.stdin.drain()
        except (ConnectionError, OSError) as exc:
            raise CodexError("Mất kết nối với Codex.") from exc

    async def request(self, method, params, timeout=20, *, close_on_timeout=True):
        self.request_id += 1
        request_id = self.request_id
        future = asyncio.get_running_loop().create_future()
        self.pending[request_id] = future
        try:
            await self._write({"id": request_id, "method": method, "params": params})
            return await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            if close_on_timeout:
                await self.close()
            raise CodexError("Codex không phản hồi đúng hạn.") from exc
        finally:
            self.pending.pop(request_id, None)

    async def _read(self, process):
        try:
            while line := await process.stdout.readline():
                message = json.loads(line)
                if "method" in message and "id" in message:
                    # Fail closed for server-initiated requests, including approvals.
                    await self._write({"id": message["id"], "error": {
                        "code": -32601, "message": "Request unavailable in ChatBox",
                    }})
                elif "method" in message:
                    self.notify(message["method"], message.get("params") or {})
                elif (future := self.pending.get(message.get("id"))) and not future.done():
                    if "error" in message:
                        future.set_exception(CodexError(
                            str(message["error"].get("message", "Codex trả về lỗi."))[:1000]
                        ))
                    else:
                        future.set_result(message.get("result"))
        finally:
            self.notify("transport/closed", {})
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(CodexError("Tiến trình Codex đã dừng."))
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass

    async def close(self):
        if self.process is not None:
            if self.process.returncode is None:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass
            await self.process.wait()
        if self.reader is not None:
            await asyncio.gather(self.reader, return_exceptions=True)
        self.reader = None
        self.process = None
        self.loaded.clear()

    async def account_ready(self):
        result = await self.request("account/read", {"refreshToken": False})
        return (result.get("account") or {}).get("type") in {"chatgpt", "apiKey"}

    async def list_models(self) -> list[dict]:
        models = []
        params = {"includeHidden": False}
        while True:
            result = await self.request("model/list", params, close_on_timeout=False)
            models.extend({
                "id": model["model"], "name": model["displayName"],
                "is_default": model["isDefault"],
            } for model in result["data"] if not model["hidden"])
            cursor = result["nextCursor"]
            if cursor is None:
                return models
            params["cursor"] = cursor

    async def open_thread(self, thread_id, workspace: Path, *, developer_instructions: str | None = None):
        if thread_id in self.loaded:
            return thread_id
        params = {"cwd": str(workspace), "approvalPolicy": "never"}
        if developer_instructions is not None:
            params["developerInstructions"] = developer_instructions
        method = "thread/start"
        if thread_id is not None:
            method = "thread/resume"
            params.update(threadId=thread_id, excludeTurns=True)
        result = await self.request(method, params)
        profile = result.get("activePermissionProfile") or {}
        if self.expected_profile is not None and profile.get("id") != self.expected_profile:
            raise CodexError("Codex chưa áp dụng quyền sandbox của lượt.")
        opened_id = result["thread"]["id"]
        if thread_id is not None and opened_id != thread_id:
            raise CodexError("Codex trả về sai mã phiên.")
        self.loaded.add(opened_id)
        return opened_id

    async def release_thread(self, thread_id: str):
        if thread_id in self.loaded:
            await self.request("thread/unsubscribe", {"threadId": thread_id})
            self.loaded.discard(thread_id)

    async def delete_thread(self, thread_id: str):
        params = {"threadId": thread_id}
        await self.release_thread(thread_id)
        try:
            await self.request("thread/delete", params)
        except CodexError as exc:
            # A retry can arrive after Codex deleted the rollout but before SQLite was committed.
            if not any(text in str(exc).lower() for text in ("thread not found", "no rollout found")):
                raise
