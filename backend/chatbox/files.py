import mimetypes
import os
import re
import shutil
from typing import BinaryIO
import stat
import unicodedata
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageCms, ImageOps

FILE_ROOTS = frozenset({"input", "output"})
LEGACY_AI_INPUT_ROOT = "ai-input"
COMPACT_ROOT = "compact"
IMAGE_MIME = {"image/png", "image/jpeg", "image/webp", "image/gif", "image/tiff"}
IMAGE_DECODERS = ("PNG", "JPEG", "WEBP", "GIF", "TIFF")
PRIVATE_FILE_PREFIX = ".chatbox-"
MAX_IMAGE_PIXELS = 50_000_000
VIDEO_MIME = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
              ".webm": "video/webm", ".ogv": "video/ogg"}


def raster_signature(header: bytes) -> str | None:
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if header.startswith((b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")):
        return "image/tiff"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    return None


def asset_mime(name: str) -> str:
    suffix = Path(name).suffix.lower()
    if suffix == ".mpo":
        return "image/jpeg"
    if suffix in {".tif", ".tiff"}:
        return "image/tiff"
    return VIDEO_MIME.get(suffix) or mimetypes.guess_type(name)[0] or "application/octet-stream"


def encode_compact(source: BinaryIO) -> bytes:
    with Image.open(source, formats=IMAGE_DECODERS) as image:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("Image exceeds the pixel limit")
        thumbnail = ImageOps.exif_transpose(image)
        mode = "RGBA" if thumbnail.has_transparency_data else "RGB"
        if thumbnail.mode in {"1", "P"}:
            thumbnail = thumbnail.convert(mode)
        thumbnail.thumbnail((480, 480), Image.Resampling.LANCZOS)
        profile = image.info.get("icc_profile")
        output_profile = b""
        if profile:
            try:
                srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
                alpha = thumbnail.convert("RGBA").getchannel("A") if mode == "RGBA" else None
                color = thumbnail.getchannel("L") if thumbnail.mode == "LA" else thumbnail
                if color.mode == "RGBA":
                    color = color.convert("RGB")
                thumbnail = ImageCms.profileToProfile(color, BytesIO(profile), srgb, outputMode="RGB")
                if alpha is not None:
                    thumbnail.putalpha(alpha)
                output_profile = srgb.tobytes()
            except (ImageCms.PyCMSError, ValueError, TypeError):
                pass
        buffer = BytesIO()
        thumbnail.convert(mode).save(buffer, format="WEBP", quality=75, icc_profile=output_profile)
        return buffer.getvalue()


WINDOWS_RESERVED_NAMES = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}
ARCHIVE_EXTENSIONS = (".tar.gz", ".tar.bz2", ".tar.xz")


def safe_filename(name: str, *, suffix: str | None = None, unique: bool = False) -> str:
    path = Path(name.replace("\\", "/").rsplit("/", 1)[-1])
    original_extension = next((item for item in ARCHIVE_EXTENSIONS if path.name.lower().endswith(item)), path.suffix.lower())
    extension = original_extension if suffix is None else suffix.lower()
    if extension not in ARCHIVE_EXTENSIONS and not re.fullmatch(r"\.[a-z0-9]{1,10}", extension):
        extension = ""
    source = path.name.lower().removesuffix(original_extension).replace("đ", "d")
    ascii_name = unicodedata.normalize("NFKD", source).encode("ascii", "ignore").decode("ascii")
    stem = re.sub(r"[^a-z0-9]+", "-", ascii_name)[:88].strip("-") or "tep"
    if stem in WINDOWS_RESERVED_NAMES:
        stem = f"tep-{stem}"
    if unique:
        stem = f"{stem}-{uuid4().hex[:12]}"
    return f"{stem}{extension}"


class RuntimeFiles:
    def __init__(self, workspace: Path):
        self.workspace = workspace
        for root in (*FILE_ROOTS, COMPACT_ROOT):
            with self._directory([root], create=True):
                pass

    @staticmethod
    def input_path(session_id: str, image_id: str) -> str:
        return f"input/{session_id}/{image_id}"

    @staticmethod
    def _parts(path: str) -> list[str]:
        parts = path.split("/")
        if (
            parts[0] not in FILE_ROOTS
            or not all(part and part not in {".", ".."} and "\\" not in part and "\x00" not in part for part in parts)
            or any(part.startswith(PRIVATE_FILE_PREFIX) for part in parts)
        ):
            raise FileNotFoundError(path)
        return parts

    @contextmanager
    def _directory(self, parts: list[str], *, create: bool = False):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        folder = os.open(self.workspace, flags)
        try:
            for part in parts:
                if create:
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=folder)
                    except FileExistsError:
                        pass
                child = os.open(part, flags, dir_fd=folder)
                os.close(folder)
                folder = child
            yield folder
        finally:
            os.close(folder)

    def output_dir(self, session_id: str, turn_id: str) -> Path:
        parts = self._parts(f"output/{session_id}/{turn_id}")
        with self._directory(parts, create=True):
            return self.workspace.joinpath(*parts)

    def save(self, path: str, content: bytes | BinaryIO):
        *parents, name = self._parts(path)
        if not parents:
            raise FileNotFoundError(path)
        with self._directory(parents, create=True) as folder:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
            try:
                with os.fdopen(fd, "wb") as stream:
                    if isinstance(content, bytes):
                        stream.write(content)
                    else:
                        shutil.copyfileobj(content, stream, length=1024 * 1024)
            except BaseException:
                os.unlink(name, dir_fd=folder)
                raise

    def publish(self, path: str, content: BinaryIO):
        *parents, name = self._parts(path)
        with self._directory(parents, create=True) as folder:
            temporary = PRIVATE_FILE_PREFIX + uuid4().hex
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
            try:
                with os.fdopen(fd, "wb") as stream:
                    shutil.copyfileobj(content, stream, length=1024 * 1024)
                os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
                return file_metadata(path, os.stat(name, dir_fd=folder, follow_symlinks=False))
            finally:
                try:
                    os.unlink(temporary, dir_fd=folder)
                except FileNotFoundError:
                    pass

    def open(self, path: str):
        *parents, name = self._parts(path)
        if not parents:
            raise FileNotFoundError(path)
        with self._directory(parents) as folder:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            os.close(fd)
            raise FileNotFoundError(path)
        return os.fdopen(fd, "rb")

    def mime(self, path: str) -> str:
        mime = asset_mime(path)
        if mime in IMAGE_MIME:
            return mime
        with self.open(path) as stream:
            return raster_signature(stream.read(12)) or mime

    def delete(self, path: str):
        *parents, name = self._parts(path)
        if not parents:
            raise FileNotFoundError(path)
        with self._directory(parents) as folder:
            if not stat.S_ISREG(os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode):
                raise FileNotFoundError(path)
            os.unlink(name, dir_fd=folder)
        if len(parents) == 2 and parents[0] == "input":
            try:
                with self._directory([LEGACY_AI_INPUT_ROOT, parents[1]]) as folder:
                    os.unlink(name, dir_fd=folder)
            except FileNotFoundError:
                pass
        if len(parents) >= 2:
            try:
                with self._directory([COMPACT_ROOT, parents[1]]) as folder:
                    os.unlink(self._compact_name(path), dir_fd=folder)
            except OSError:
                pass

    @staticmethod
    def _compact_name(path: str) -> str:
        return sha256(path.encode()).hexdigest() + ".cache"

    def compact_image(self, path: str) -> bytes:
        with self.open(path) as source:
            info = os.fstat(source.fileno())
            version = sha256(
                f"webp-480-75-v2:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}".encode()
            ).digest()
            with self._directory([COMPACT_ROOT, self._parts(path)[1]], create=True) as folder:
                name = self._compact_name(path)
                try:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
                    with os.fdopen(fd, "rb") as cached:
                        if stat.S_ISREG(os.fstat(fd).st_mode) and cached.read(len(version)) == version:
                            return cached.read()
                except FileNotFoundError:
                    pass

                content = encode_compact(source)
                temporary = uuid4().hex
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
                try:
                    with os.fdopen(fd, "wb") as cached:
                        cached.write(version)
                        cached.write(content)
                    os.replace(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
                finally:
                    try:
                        os.unlink(temporary, dir_fd=folder)
                    except FileNotFoundError:
                        pass
                return content

    def delete_session(self, session_id: str):
        _, name = self._parts(f"input/{session_id}")
        for root in (*FILE_ROOTS, COMPACT_ROOT, LEGACY_AI_INPUT_ROOT):
            if root not in FILE_ROOTS and not (self.workspace / root).exists():
                continue
            with self._directory([root]) as folder:
                try:
                    info = os.stat(name, dir_fd=folder, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISDIR(info.st_mode):
                    shutil.rmtree(name, dir_fd=folder)
                else:
                    os.unlink(name, dir_fd=folder)

    def entries(self, root: str) -> list[dict]:
        entries = []
        with self._directory(self._parts(root)) as folder:
            for directory, _, names, fd in os.fwalk(".", dir_fd=folder):
                for name in names:
                    if name.startswith(PRIVATE_FILE_PREFIX):
                        continue
                    try:
                        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    path = (Path(root) / directory / name).as_posix()
                    entries.append(file_metadata(path, info))
        return sorted(entries, key=file_order, reverse=True)

    def normalize_outputs(self, root: str) -> list[dict]:
        originals = {}
        for entry in self.entries(root):
            path = entry["path"]
            *parents, name = self._parts(path)
            target = safe_filename(name)
            if target == name:
                continue
            with self._directory(parents) as folder:
                case_only = False
                try:
                    existing = os.stat(target, dir_fd=folder, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    source = os.stat(name, dir_fd=folder, follow_symlinks=False)
                    # Windows bind mounts can treat a case-only rename as the same entry.
                    case_only = target.casefold() == name.casefold() and (existing.st_dev, existing.st_ino) == (source.st_dev, source.st_ino)
                    if not case_only:
                        target = safe_filename(name, unique=True)
                if case_only:
                    temporary = f"chatbox-rename-{uuid4().hex}"
                    os.rename(name, temporary, src_dir_fd=folder, dst_dir_fd=folder)
                    try:
                        os.rename(temporary, target, src_dir_fd=folder, dst_dir_fd=folder)
                    except OSError:
                        os.rename(temporary, name, src_dir_fd=folder, dst_dir_fd=folder)
                        raise
                else:
                    os.rename(name, target, src_dir_fd=folder, dst_dir_fd=folder)
            originals["/".join([*parents, target])] = path
        return [
            dict(entry, source_path=originals.get(entry["path"])) for entry in self.entries(root)
        ]


def file_order(entry: dict) -> tuple[str, str]:
    return entry["modified_at"], entry["path"]


def file_metadata(path: str, info: os.stat_result) -> dict:
    name = Path(path).name
    return {
        "name": name, "path": path, "size": info.st_size, "mime": asset_mime(name),
        "modified_at": datetime.fromtimestamp(info.st_mtime, UTC).isoformat(timespec="microseconds"),
    }
