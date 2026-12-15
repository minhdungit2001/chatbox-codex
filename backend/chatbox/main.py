import asyncio
import codecs
import json
import mimetypes
import os
import re
import time
from base64 import b64decode, b64encode
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_urlsafe
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .codex import CodexError
from .editor import MAX_EDITOR_MASK_BYTES, prepare_editor_guide, read_expansion, read_region_mask
from .events import Changes
from .files import (
    IMAGE_DECODERS, IMAGE_MIME, MAX_IMAGE_PIXELS, VIDEO_MIME, RuntimeFiles,
    asset_mime, file_metadata, file_order, raster_signature, safe_filename,
)
from .service import ChatService
from .store import Store

MAX_ATTACHMENTS = 4
MAX_ATTACHMENT_BYTES = 1024 ** 3
MAX_BODY_BYTES = MAX_ATTACHMENTS * MAX_ATTACHMENT_BYTES + (MAX_ATTACHMENTS + 1) * MAX_EDITOR_MASK_BYTES + 256 * 1024
AGENT_SKILLS = {"interview", "editor", "teacher"}
FILE_RENDER_POLICY = (
    "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
)
IMAGE_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "MPO": "image/jpeg", "WEBP": "image/webp",
               "GIF": "image/gif", "TIFF": "image/tiff"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".mpo", ".webp", ".gif", ".tif", ".tiff", ".heic", ".heif"}
IMAGE_UPLOAD_MIMES = {*IMAGE_TYPES.values(), "image/jpg", "image/pjpeg", "image/heic", "image/heif"}
MODELS = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
PUBLIC_PATH = "/chat"
PUBLIC_HOSTS = {
    host.strip().lower() for host in os.getenv("CHATBOX_PUBLIC_HOST", "").split(",") if host.strip()
}
SHARED_HISTORY = os.getenv("CHATBOX_SHARED_HISTORY") == "1"
VISITOR_COOKIE = "__Host-chatbox-visitor"
LINKED_COOKIE = "__Host-chatbox-linked"
TOKEN_PATTERN = r"[A-Za-z0-9_-]{43}"
LINK_EXPIRY = 300
BROWSER_LINK_DURATION = 60 * 60 * 24 * 365


@asynccontextmanager
async def lifespan(app):
    data_dir = Path(os.getenv("CHATBOX_DATA", "/state/chat"))
    workspace = Path(os.getenv("CHATBOX_WORKSPACE", "/runtime-data"))
    changes = Changes()
    store = Store(data_dir, on_change=changes.notify)
    try:
        files = RuntimeFiles(workspace)
        for session_id, attachment in store.attachments():
            image_id = attachment["id"]
            old_path = store.uploads / image_id
            if old_path.is_file():
                target = files.input_path(session_id, image_id)
                content = old_path.read_bytes()
                try:
                    files.save(target, content)
                except FileExistsError:
                    with files.open(target) as existing:
                        if existing.read() != content:
                            continue
                old_path.unlink()

        service = ChatService(store, workspace, data_dir, files)
        app.state.store, app.state.service, app.state.files = store, service, files
        app.state.compact_slots = asyncio.Semaphore(2)
        app.state.changes = changes
        app.state.pending_browser_links = {}
        monitor = asyncio.create_task(service.monitor_connection())
        try:
            yield
        finally:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
            await service.close()
    finally:
        store.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
api = APIRouter(prefix="/api")
allowed_hosts = ["localhost", "127.0.0.1", *sorted(PUBLIC_HOSTS)]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts, www_redirect=False)


@app.middleware("http")
async def local_requests(request: Request, call_next):
    path = request.url.path
    hostname = request.url.hostname
    is_public_request = hostname in PUBLIC_HOSTS
    request.state.public = is_public_request
    request.state.visitor_id = None
    request.state.linked_token = None
    new_visitor_id = None
    if is_public_request:
        no_cache = {"Cache-Control": "private, no-store"}
        if path not in {"/", PUBLIC_PATH} and not path.startswith(f"{PUBLIC_PATH}/"):
            return JSONResponse({"detail": "Không tìm thấy tài nguyên."}, 404, headers=no_cache)
        if request.headers.get("x-forwarded-proto") != "https":
            https_url = request.url.replace(scheme="https", netloc=hostname)
            return RedirectResponse(str(https_url), status_code=308, headers=no_cache)
        if path == "/" and request.method in {"GET", "HEAD"}:
            return RedirectResponse(f"{PUBLIC_PATH}/", headers=no_cache)
        if path == "/":
            return JSONResponse({"detail": "Không tìm thấy tài nguyên."}, 404, headers=no_cache)
        if not SHARED_HISTORY:
            visitor = request.cookies.get(VISITOR_COOKIE, "")
            if not re.fullmatch(TOKEN_PATTERN, visitor):
                new_visitor_id = visitor = token_urlsafe(32)
            linked = request.cookies.get(LINKED_COOKIE, "")
            if re.fullmatch(TOKEN_PATTERN, linked) and app.state.store.browser_linked(linked):
                request.state.linked_token = linked
            else:
                request.state.visitor_id = visitor
    if PUBLIC_HOSTS and request.url.hostname in allowed_hosts and path == PUBLIC_PATH:
        return RedirectResponse(f"{PUBLIC_PATH}/")
    if PUBLIC_HOSTS and path.startswith(f"{PUBLIC_PATH}/"):
        path = path.removeprefix(PUBLIC_PATH)
    is_api_request = path.startswith("/api/")
    if is_api_request:
        origin = request.headers.get("origin")
        expected_origin = f"{request.url.scheme}://{request.url.netloc}"
        if is_public_request:
            expected_origin = f"https://{request.url.hostname}"
        if (
            request.headers.get("sec-fetch-site") == "cross-site"
            or (origin is not None and origin != expected_origin)
        ):
            return JSONResponse({"detail": "Yêu cầu phải đến từ trang ChatBox."}, 403)
        if path.endswith("/turns") and request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isascii() or not length.isdigit() or len(length) > 10:
                return JSONResponse({"detail": "Yêu cầu thiếu kích thước hợp lệ."}, 411)
            if int(length) > MAX_BODY_BYTES:
                return JSONResponse({"detail": "Tin nhắn vượt quá dung lượng cho phép."}, 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers.setdefault("Content-Security-Policy", (
        "default-src 'self'; img-src 'self' blob:; object-src 'none'; frame-ancestors 'none'"
    ))
    if is_public_request:
        response.headers["Cache-Control"] = "private, no-store, no-transform"
        if not SHARED_HISTORY:
            response.headers.add_vary_header("Cookie")
        if new_visitor_id:
            response.set_cookie(
                VISITOR_COOKIE, new_visitor_id, max_age=60 * 60 * 24 * 365,
                secure=True, httponly=True, samesite="lax",
            )
    elif is_api_request:
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def status_snapshot(request: Request) -> dict:
    service = app.state.service
    visitor = request.state.visitor_id
    active = service.active
    owned = active and app.state.store.owned_session(active.session_id, visitor)
    return {
        "codex": service.readiness(guest=request.state.public),
        "active_session_id": active.session_id if owned else None,
        "busy": active is not None,
    }


def browser_authorized(request: Request) -> bool:
    return not request.state.linked_token or app.state.store.browser_linked(request.state.linked_token)


@api.get("/status")
async def status(request: Request):
    await app.state.service.prepare(guest=request.state.public)
    return status_snapshot(request)


@api.get("/events")
async def dashboard_events(request: Request, session_id: str | None = Query(default=None, max_length=64)):
    service = app.state.service
    if service.readiness(guest=request.state.public) == "checking":
        await service.prepare(guest=request.state.public)
    visitor = request.state.visitor_id
    store = app.state.store

    def snapshot():
        owned = session_id and store.owned_session(session_id, visitor)
        return {
            "sessions": store.sessions(visitor),
            "snapshot": store.snapshot(session_id) if owned else None,
            "status": status_snapshot(request),
            "browser": {
                "can_link": bool(PUBLIC_HOSTS) and not request.state.public and not SHARED_HISTORY,
                "linked": request.state.linked_token is not None,
            },
        }

    return app.state.changes.stream(snapshot, authorized=lambda: browser_authorized(request))


@api.post("/browser-links", status_code=201)
async def create_browser_link(request: Request):
    if request.state.public or not PUBLIC_HOSTS or SHARED_HISTORY:
        raise HTTPException(404, "Không tìm thấy tài nguyên.")
    if request.headers.get("origin") != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "Mở ChatBox local để tạo liên kết.")
    pending = app.state.pending_browser_links
    now = time.monotonic()
    for key in [key for key, expires in pending.items() if expires <= now]:
        pending.pop(key)
    code = token_urlsafe(32)
    pending[code] = now + LINK_EXPIRY
    return {"url": f"https://{sorted(PUBLIC_HOSTS)[0]}{PUBLIC_PATH}/#link={code}"}


@api.post("/browser-links/redeem")
async def redeem_browser_link(request: Request, code: str = Body(embed=True, pattern=f"^{TOKEN_PATTERN}$")):
    if not request.state.public or SHARED_HISTORY:
        raise HTTPException(404, "Không tìm thấy tài nguyên.")
    expires = app.state.pending_browser_links.pop(code, 0)
    if expires <= time.monotonic():
        raise HTTPException(410, "Liên kết đã hết hạn hoặc đã được dùng.")
    token = token_urlsafe(32)
    app.state.store.link_browser(token, BROWSER_LINK_DURATION)
    if request.state.linked_token:
        app.state.store.unlink_browser(request.state.linked_token)
    response = JSONResponse({"linked": True})
    response.set_cookie(LINKED_COOKIE, token, max_age=BROWSER_LINK_DURATION, secure=True, httponly=True, samesite="lax")
    return response


@api.delete("/browser-links/current")
async def unlink_browser(request: Request):
    if not request.state.public or SHARED_HISTORY:
        raise HTTPException(404, "Không tìm thấy tài nguyên.")
    if request.state.linked_token:
        app.state.store.unlink_browser(request.state.linked_token)
    response = JSONResponse({"linked": False})
    response.delete_cookie(LINKED_COOKIE, secure=True, httponly=True, samesite="lax")
    return response


@api.get("/models")
async def models():
    return [{"id": model["value"], "name": model["label"], "is_default": index == 0}
            for index, model in enumerate(MODELS)]


@api.get("/sessions")
async def sessions(
    request: Request, limit: int = Query(default=20, ge=1, le=100),
    before_time: str = Query(default="", max_length=64), before_id: str = Query(default="", max_length=64),
):
    return app.state.store.sessions(request.state.visitor_id, limit, before_time, before_id)


@api.post("/sessions", status_code=201)
async def create_session(request: Request):
    return app.state.store.create_session(request.state.visitor_id)


def get_snapshot(session_id: str, visitor_id: str | None, limit: int = 20, before: int | None = None):
    owned = app.state.store.owned_session(session_id, visitor_id)
    snapshot = app.state.store.snapshot(session_id, limit, before) if owned else None
    if snapshot is None:
        raise HTTPException(404, "Không tìm thấy phiên chat.")
    return snapshot


@api.get("/sessions/{session_id}")
async def session(
    session_id: str, request: Request, limit: int = Query(default=20, ge=1, le=100),
    before: int | None = Query(default=None, ge=1, le=2**63 - 1),
):
    return get_snapshot(session_id, request.state.visitor_id, limit, before)


@api.delete("/sessions/{session_id}")
async def delete_session(session_id: str, request: Request):
    service, store = app.state.service, app.state.store
    session = store.owned_session(session_id, request.state.visitor_id)
    if session is None:
        return {"deleted": True}
    if service.active is not None or service.deleting:
        raise HTTPException(409, "Đợi tác vụ hiện tại hoàn tất rồi xóa phiên.")
    try:
        await service.delete_session(session_id, session["thread_id"], session["editor_thread_id"])
    except (CodexError, OSError) as exc:
        raise HTTPException(503, "Chưa xóa xong phiên. Hãy bấm Xóa lại trong Lịch sử.") from exc
    return {"deleted": True}


@api.get("/sessions/{session_id}/events")
async def events(session_id: str, request: Request):
    get_snapshot(session_id, request.state.visitor_id)
    return app.state.changes.stream(
        lambda: app.state.store.snapshot(session_id), authorized=lambda: browser_authorized(request),
    )


async def collect_attachments(uploads: list[UploadFile]):
    attachments = []
    for upload in uploads:
        if upload.size is None or upload.size > MAX_ATTACHMENT_BYTES:
            raise HTTPException(413, "Mỗi tệp tối đa 1 GB.")
        content = await upload.read(12)
        await upload.seek(0)
        name = (upload.filename or "Tệp đính kèm").replace("\\", "/").split("/")[-1][:180]
        suffix = Path(name).suffix.lower()
        mime = "application/octet-stream"
        multiframe = False
        heif_brands = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}
        if content[4:8] == b"ftyp" and content[8:12] in heif_brands:
            raise HTTPException(422, f"«{name}» có nội dung HEIC/HEIF. Hãy xuất ảnh sang JPEG rồi gửi lại.")
        if raster_signature(content) or suffix in IMAGE_SUFFIXES or upload.content_type in IMAGE_UPLOAD_MIMES:
            try:
                with Image.open(upload.file, formats=IMAGE_DECODERS) as image:
                    if image.width * image.height > MAX_IMAGE_PIXELS:
                        raise HTTPException(422, f"«{name}» có kích thước {image.width} × {image.height}, vượt giới hạn 50 megapixel.")
                    multiframe = getattr(image, "n_frames", 1) > 1
                    mime = IMAGE_TYPES[image.format]
                    suffix = f".{image.format.lower()}"
                    image.verify()
                await upload.seek(0)
                with Image.open(upload.file, formats=IMAGE_DECODERS) as image:
                    await run_in_threadpool(image.load)
            except Image.DecompressionBombError as exc:
                raise HTTPException(422, f"«{name}» vượt giới hạn 50 megapixel.") from exc
            except (OSError, ValueError) as exc:
                raise HTTPException(422, f"Không đọc được «{name}». Hãy kiểm tra tệp hoặc xuất lại dưới dạng JPEG, PNG, WebP, GIF hoặc TIFF.") from exc
        storage_name = safe_filename(name, suffix=suffix if mime in IMAGE_TYPES.values() else None, unique=True)
        await upload.seek(0)
        attachments.append((
            {"id": storage_name, "name": name, "mime": mime, "multiframe": multiframe},
            upload.file,
        ))
    return attachments


@api.post("/sessions/{session_id}/turns", status_code=202)
async def create_turn(
    session_id: str,
    request: Request,
    text: str = Form(default="", max_length=30000),
    files: list[UploadFile] = File(default=[]),
    model: str | None = Form(default=None, max_length=256),
    agent: str = Form(default="default", max_length=32),
    reference_path: str | None = Form(default=None, max_length=4096),
    editor_mask: UploadFile | None = File(default=None),
    mask_attachment: int | None = Form(default=None, ge=0, lt=MAX_ATTACHMENTS),
    expand_canvas: str | None = Form(default=None, max_length=96),
    donor_attachment: Annotated[list[int], Form()] = [],
    donor_mask: Annotated[list[UploadFile], File()] = [],
):
    if agent != "default" and agent not in AGENT_SKILLS:
        raise HTTPException(422, "Agent không khả dụng.")
    store, service = app.state.store, app.state.service
    visitor = request.state.visitor_id
    session = store.owned_session(session_id, visitor)
    if session is None or session["deleting"]:
        raise HTTPException(404, "Không tìm thấy phiên chat.")
    expanding = expand_canvas is not None
    prompt = text.strip() or ("Mở rộng khung ảnh và tiếp nối cảnh ở các cạnh đã chọn." if expanding else "")
    if not prompt and not files:
        raise HTTPException(422, "Hãy nhập tin nhắn hoặc đính kèm tệp.")
    if len(files) > MAX_ATTACHMENTS:
        raise HTTPException(422, "Mỗi tin nhắn tối đa 4 tệp.")
    has_base = bool(reference_path) or mask_attachment is not None
    if ((reference_path and mask_attachment is not None)
        or (mask_attachment is not None and (agent != "editor" or mask_attachment >= len(files)))
        or ((editor_mask is not None or expanding) and (
            agent != "editor" or not prompt or not has_base or (editor_mask is not None and expanding)
        ))
    ):
        raise HTTPException(422, "Hãy chọn một ảnh nguồn và một chế độ chỉnh ảnh trong Editor.")
    if (len(donor_attachment) != len(donor_mask) or len(donor_attachment) > MAX_ATTACHMENTS
        or len(set(donor_attachment)) != len(donor_attachment)
        or any(index < 0 or index >= len(files) or index == mask_attachment for index in donor_attachment)
        or (donor_attachment and (agent != "editor" or not has_base or not text.strip()))
    ):
        raise HTTPException(422, "Hãy chọn ảnh nền, các vùng cần lấy từ ảnh khác và mô tả cách ghép.")
    if await service.prepare(guest=request.state.public) != "ready":
        raise HTTPException(503, "Codex chưa sẵn sàng.")
    if service.active is not None or service.deleting:
        raise HTTPException(409, "Codex đang xử lý một yêu cầu khác.")
    uploads = await collect_attachments(files)
    runtime = app.state.files
    selection = None
    expansion = None
    guide = None
    payload = None
    async def read_mask_file(upload: UploadFile) -> bytes:
        content = await upload.read(MAX_EDITOR_MASK_BYTES + 1)
        if len(content) > MAX_EDITOR_MASK_BYTES:
            raise HTTPException(413, "Tệp vùng chỉnh vượt quá giới hạn 16 MB.")
        return content

    if editor_mask is not None:
        payload = await read_mask_file(editor_mask)
    retry_mask = b64encode(payload).decode("ascii") if payload is not None else None
    if reference_path:
        if agent != "editor":
            raise HTTPException(422, "Chọn Editor để chỉnh tiếp ảnh.")
        parts = reference_path.split("/")
        if len(parts) < 3 or parts[1] != session_id:
            raise HTTPException(404, "Không tìm thấy ảnh nguồn trong phiên này.")
        try:
            with runtime.open(reference_path) as stream:
                mime = raster_signature(stream.read(12)) or asset_mime(reference_path)
                if payload is not None:
                    stream.seek(0)
                    selection = await run_in_threadpool(read_region_mask, payload, stream)
                elif expanding:
                    stream.seek(0)
                    expansion = await run_in_threadpool(read_expansion, expand_canvas, stream)
                if selection is not None or expansion is not None:
                    guide = await run_in_threadpool(prepare_editor_guide, stream, selection, expansion)
        except OSError as exc:
            raise HTTPException(404, "Không tìm thấy ảnh nguồn trong phiên này.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if mime not in IMAGE_MIME:
            raise HTTPException(422, "Định dạng ảnh nguồn chưa được Editor hỗ trợ.")
    elif mask_attachment is not None:
        attachment, raw = uploads[mask_attachment]
        try:
            if expanding:
                expansion = await run_in_threadpool(read_expansion, expand_canvas, raw)
            elif payload is not None:
                selection = await run_in_threadpool(read_region_mask, payload, raw)
            else:
                mime = raster_signature(raw.read(12)) or attachment["mime"]
                raw.seek(0)
                if mime not in IMAGE_MIME:
                    raise ValueError("Định dạng ảnh nguồn chưa được Editor hỗ trợ.")
            if selection is not None or expansion is not None:
                guide = await run_in_threadpool(prepare_editor_guide, raw, selection, expansion)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        reference_path = runtime.input_path(session_id, attachment["id"])
    donor_guides = {}
    retry_donors = {}
    for index, mask in zip(donor_attachment, donor_mask, strict=True):
        attachment, raw = uploads[index]
        payload = await read_mask_file(mask)
        try:
            donor_selection = await run_in_threadpool(read_region_mask, payload, raw)
            path = runtime.input_path(session_id, attachment["id"])
            donor_guides[path] = await run_in_threadpool(
                prepare_editor_guide, raw, donor_selection, None,
            )
            retry_donors[path] = b64encode(payload).decode("ascii")
        except ValueError as exc:
            raise HTTPException(422, f"{attachment['name']}: {exc}") from exc
    session = store.owned_session(session_id, visitor)
    if session is None or session["deleting"]:
        raise HTTPException(404, "Không tìm thấy phiên chat.")
    if service.active is not None or service.deleting:
        raise HTTPException(409, "Codex đang xử lý một yêu cầu khác.")
    saved = []
    accepted = False
    try:
        for attachment, raw in uploads:
            image_id = attachment["id"]
            path = runtime.input_path(session_id, image_id)
            runtime.save(path, raw)
            saved.append(path)
        service.start_turn(
            session_id, prompt, [attachment for attachment, _ in uploads], model,
            guest=request.state.public, skill_name=None if agent == "default" else agent,
            reference_path=reference_path or None, selection=selection, expansion=expansion, guide=guide,
            donor_guides=donor_guides,
            edit_retry=json.dumps({"expansion": expand_canvas, "mask": retry_mask, "donors": retry_donors})
            if guide or donor_guides else None,
        )
        accepted = True
    finally:
        if not accepted:
            for path in saved:
                runtime.delete(path)
    return get_snapshot(session_id, visitor)


@api.post("/sessions/{session_id}/turns/{turn_id}/retry-edit", status_code=202)
async def retry_edit(session_id: str, turn_id: str, request: Request):
    store, service, runtime = app.state.store, app.state.service, app.state.files
    visitor = request.state.visitor_id
    session = store.owned_session(session_id, visitor)
    if session is None or session["deleting"]:
        raise HTTPException(404, "Không tìm thấy phiên chat.")
    previous = store.retry_edit(session_id, turn_id)
    if previous is None:
        raise HTTPException(404, "Không tìm thấy thiết lập chỉnh ảnh để thử lại.")
    if await service.prepare(guest=request.state.public) != "ready":
        raise HTTPException(503, "Codex chưa sẵn sàng.")
    if service.active is not None or service.deleting:
        raise HTTPException(409, "Codex đang xử lý một yêu cầu khác.")

    settings = json.loads(previous["edit_retry"])
    selection = expansion = guide = None
    donors = {}
    try:
        with runtime.open(previous["reference_path"]) as raw:
            if settings["expansion"] is not None:
                expansion = await run_in_threadpool(read_expansion, settings["expansion"], raw)
            elif settings["mask"] is not None:
                selection = await run_in_threadpool(read_region_mask, b64decode(settings["mask"]), raw)
            if selection is not None or expansion is not None:
                guide = await run_in_threadpool(prepare_editor_guide, raw, selection, expansion)
        for path, mask in settings["donors"].items():
            with runtime.open(path) as raw:
                donor_selection = await run_in_threadpool(read_region_mask, b64decode(mask), raw)
                donors[path] = await run_in_threadpool(prepare_editor_guide, raw, donor_selection, None)
    except (OSError, ValueError) as exc:
        raise HTTPException(422, "Ảnh nguồn hoặc vùng sửa của lượt này không còn dùng được.") from exc
    session = store.owned_session(session_id, visitor)
    if session is None or session["deleting"] or store.retry_edit(session_id, turn_id) is None:
        raise HTTPException(404, "Không còn thiết lập chỉnh ảnh để thử lại.")
    if service.active is not None or service.deleting:
        raise HTTPException(409, "Codex đang xử lý một yêu cầu khác.")
    service.start_turn(
        session_id, previous["prompt"], json.loads(previous["images"]),
        guest=request.state.public, skill_name="editor", reference_path=previous["reference_path"],
        selection=selection, expansion=expansion, guide=guide, donor_guides=donors, edit_retry=previous["edit_retry"],
    )
    return get_snapshot(session_id, visitor)


@api.get("/sessions/{session_id}/turns/{turn_id}/edit-preview")
async def edit_preview(session_id: str, turn_id: str, request: Request):
    store = app.state.store
    session = store.owned_session(session_id, request.state.visitor_id)
    if session is not None and not session["deleting"]:
        preview = store.edit_preview(session_id, turn_id)
        if preview is not None:
            return Response(preview, media_type="image/webp", headers={"Cache-Control": "no-store"})
    raise HTTPException(404, "Không tìm thấy bản xem trước chỉnh ảnh.")


@api.post("/sessions/{session_id}/interrupt", status_code=202)
async def interrupt(session_id: str, request: Request):
    if app.state.store.owned_session(session_id, request.state.visitor_id) is None:
        raise HTTPException(404, "Không tìm thấy phiên chat.")
    try:
        if not await app.state.service.stop(session_id):
            raise HTTPException(409, "Phiên này hiện không chạy.")
    except CodexError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"stopping": True}


@api.get("/sessions/{session_id}/images/{image_id}")
async def attachment(session_id: str, image_id: str, request: Request, download: bool = False):
    store = app.state.store
    owned = store.owned_session(session_id, request.state.visitor_id)
    if owned is not None and not owned["deleting"]:
        image = store.attachment(session_id, image_id)
        if image:
            path = RuntimeFiles.input_path(session_id, image_id)
            mime = file_mime(path)
            if mime.startswith("image/"):
                return await compact_response(path, mime)
            return file_response(path, image["name"] if download else image_id, image["mime"], download=download)
    raise HTTPException(404, "Không tìm thấy tệp.")


def file_response(path: str, name: str, mime: str, *, download: bool, render: bool = False, byte_range: str = ""):
    try:
        stream = app.state.files.open(path)
    except OSError as exc:
        raise HTTPException(404, "Không tìm thấy tệp.") from exc

    video = mime in VIDEO_MIME.values()
    inline = render or (not download and (mime.startswith("image/") or video))
    disposition = "inline" if inline else "attachment"
    headers = {"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name, safe='')}"}
    if render:
        headers["Content-Security-Policy"] = FILE_RENDER_POLICY
    size = os.fstat(stream.fileno()).st_size
    start, end = 0, size - 1
    status = 200
    if video and inline:
        headers["Accept-Ranges"] = "bytes"
        if byte_range:
            match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", byte_range)
            if match and any(match.groups()) and size:
                first, last = match.groups()
                start = int(first) if first else max(0, size - int(last))
                end = min(end, int(last)) if first and last else end
            if not match or not any(match.groups()) or start > end:
                stream.close()
                return StreamingResponse(iter(()), status_code=416, headers={"Content-Range": f"bytes */{size}"})
            status = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    length = end - start + 1
    headers["Content-Length"] = str(length)

    def chunks():
        with stream:
            stream.seek(start)
            remaining = length
            while remaining and (chunk := stream.read(min(remaining, 64 * 1024))):
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(
        chunks(), status_code=status, media_type=mime if inline else "application/octet-stream",
        headers=headers,
        background=BackgroundTask(stream.close),
    )


def attachment_names():
    return {
        RuntimeFiles.input_path(session_id, entry["id"]): entry["name"]
        for session_id, entry in app.state.store.attachments()
    }


def file_visible(path: str, visitor: str | None, owners: dict[str, str | None]) -> bool:
    parts = path.split("/")
    session_id = parts[1] if len(parts) >= 3 else ""
    return owners.get(session_id) == visitor


def require_file_scope(path: str, request: Request):
    if not file_visible(path, request.state.visitor_id, app.state.store.session_owners()):
        raise HTTPException(404, "Không tìm thấy tệp.")


def file_mime(path: str) -> str:
    try:
        return app.state.files.mime(path)
    except OSError as exc:
        raise HTTPException(404, "Không tìm thấy tệp.") from exc


@api.get("/files")
async def list_files(
    request: Request,
    root: Literal["input", "output"] = "input",
    limit: int = Query(default=20, ge=1, le=100),
    before_time: str = Query(default="", max_length=64),
    before_path: str = Query(default="", max_length=4096),
):
    visitor = request.state.visitor_id
    owners = app.state.store.session_owners()
    entries = await run_in_threadpool(app.state.files.entries, root)
    visible = [entry for entry in entries if file_visible(entry["path"], visitor, owners)]
    cursor = (before_time, before_path)
    page = [entry for entry in visible if not before_time or file_order(entry) < cursor][:limit + 1]
    items = page[:limit]
    names = attachment_names() if root == "input" and items else {}
    for entry in items:
        entry["name"] = names.get(entry["path"], entry["name"])
    next_cursor = None
    if len(page) > limit:
        next_cursor = {"before_time": items[-1]["modified_at"], "before_path": items[-1]["path"]}
    return {"items": items, "total": len(visible), "next": next_cursor}


@api.get("/files/detail")
async def file_detail(request: Request, path: str = Query(max_length=4096)):
    require_file_scope(path, request)
    try:
        with app.state.files.open(path) as stream:
            entry = file_metadata(path, os.fstat(stream.fileno()))
            entry["mime"] = raster_signature(stream.read(12)) or entry["mime"]
    except OSError as exc:
        raise HTTPException(404, "Không tìm thấy tệp.") from exc
    if path.startswith("input/"):
        entry["name"] = attachment_names().get(path, entry["name"])
    return entry


@api.get("/files/compact")
async def compact_file(request: Request, path: str = Query(max_length=4096)):
    require_file_scope(path, request)
    return await compact_response(path, file_mime(path))


async def compact_response(path: str, mime: str):
    if mime not in IMAGE_MIME:
        raise HTTPException(415, "Không có ảnh thu nhỏ cho tệp này.")
    try:
        async with app.state.compact_slots:
            content = await run_in_threadpool(app.state.files.compact_image, path)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Không tìm thấy tệp.") from exc
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(415, "Không tạo được ảnh thu nhỏ.") from exc
    return Response(content, media_type="image/webp", headers={"Cache-Control": "no-store"})


@api.get("/files/content")
async def file_content(request: Request, path: str = Query(max_length=4096), download: bool = False):
    require_file_scope(path, request)
    name = Path(path).name
    mime = file_mime(path)
    if mime.startswith("image/"):
        return await compact_response(path, mime)
    return file_response(path, name, mime, download=download,
                         byte_range=request.headers.get("range", ""))


@api.get("/files/detail/content")
async def detail_content(request: Request, path: str = Query(max_length=4096), download: bool = False):
    require_file_scope(path, request)
    mime = file_mime(path)
    if not mime.startswith("image/"):
        raise HTTPException(415, "Tệp này không phải ảnh.")
    name = attachment_names().get(path, Path(path).name) if path.startswith("input/") else Path(path).name
    return file_response(path, name, mime, download=download, render=mime == "image/svg+xml" and not download)


@api.get("/files/preview")
async def preview_file(request: Request, path: str = Query(max_length=4096)):
    require_file_scope(path, request)
    if file_mime(path).startswith("image/"):
        raise HTTPException(415, "Dùng trang chi tiết để xem ảnh gốc.")
    try:
        with app.state.files.open(path) as stream:
            content = stream.read(32769)
    except OSError as exc:
        raise HTTPException(404, "Không tìm thấy tệp.") from exc
    if b"\x00" not in content:
        try:
            truncated = len(content) > 32768
            decoder = codecs.getincrementaldecoder("utf-8-sig")()
            return {"text": decoder.decode(content[:32768], final=not truncated), "truncated": truncated}
        except UnicodeError:
            pass
    raise HTTPException(415, "Không có bản xem trước cho tệp này.")


@api.get("/files/render")
async def render_file(request: Request, path: str = Query(max_length=4096)):
    require_file_scope(path, request)
    name = Path(path).name
    mime = mimetypes.guess_type(name)[0]
    if mime != "text/html" or file_mime(path) != "text/html":
        raise HTTPException(415, "Không có bản xem trước HTML cho tệp này.")
    return file_response(path, name, mime, download=False, render=True)


@api.delete("/files")
async def delete_file(request: Request, path: str = Query(max_length=4096)):
    require_file_scope(path, request)
    if app.state.service.active is not None:
        raise HTTPException(409, "Đợi Codex hoàn tất trước khi xóa tệp.")
    try:
        app.state.files.delete(path)
    except OSError as exc:
        raise HTTPException(404, "Không tìm thấy tệp hoặc không thể xóa.") from exc
    parts = path.split("/")
    if len(parts) == 3 and parts[0] == "input":
        app.state.store.forget_attachment(parts[1], parts[2])
    app.state.store.forget_edit_previews(path)
    return {"deleted": True}


@api.get("/{path:path}", include_in_schema=False)
async def unknown_api(path: str):
    raise HTTPException(404, "Không tìm thấy tài nguyên.")


app.include_router(api)
if PUBLIC_HOSTS:
    app.include_router(api, prefix=PUBLIC_PATH)

static = Path(os.getenv("CHATBOX_STATIC", "/app/web"))
if static.is_dir():
    async def files_page():
        return FileResponse(static / "index.html")

    app.add_api_route("/files", files_page, include_in_schema=False)
    if PUBLIC_HOSTS:
        app.add_api_route(f"{PUBLIC_PATH}/files", files_page, include_in_schema=False)
        app.mount(PUBLIC_PATH, StaticFiles(directory=static, html=True), name="public-web")
    app.mount("/", StaticFiles(directory=static, html=True), name="web")
