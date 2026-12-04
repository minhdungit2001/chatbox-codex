import asyncio
import json

from fastapi.responses import StreamingResponse


class Changes:
    def __init__(self):
        self.revision = 0
        self._event = asyncio.Event()

    def notify(self):
        self.revision += 1
        self._event.set()
        self._event = asyncio.Event()

    async def wait(self, revision: int, *, timeout: int = 15) -> bool:
        if self.revision != revision:
            return True
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except TimeoutError:
            return False
        return True

    def stream(self, snapshot, *, authorized=lambda: True, missing_event: str = "deleted"):
        async def events():
            previous = None
            while True:
                revision = self.revision
                if not authorized():
                    yield "event: scope-changed\ndata: {}\n\n"
                    return
                current = snapshot()
                if current is None:
                    yield f"event: {missing_event}\ndata: {{}}\n\n"
                    return
                if current != previous:
                    yield f"data: {json.dumps(current, ensure_ascii=False)}\n\n"
                    previous = current
                while not await self.wait(revision):
                    if not authorized():
                        yield "event: scope-changed\ndata: {}\n\n"
                        return
                    yield ": heartbeat\n\n"

        return StreamingResponse(events(), media_type="text/event-stream", headers={
            "Cache-Control": "no-store, no-transform",
            "X-Accel-Buffering": "no",
        })
