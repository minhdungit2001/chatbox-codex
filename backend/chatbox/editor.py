import json
import os
import stat
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from struct import error as StructError

from PIL import Image

from .files import IMAGE_DECODERS, raster_signature

IMAGE_SUFFIXES = {
    "image/png": ".png", "image/jpeg": ".jpeg", "image/webp": ".webp",
    "image/gif": ".gif", "image/tiff": ".tiff",
}


@dataclass(frozen=True)
class ImageRequest:
    source: str | None
    size: tuple[int, int] | None
    prompt: str


def read_image_request(workspace: Path) -> ImageRequest:
    fd = os.open(workspace / "image-request.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Yêu cầu gửi GPT Image không phải tệp thông thường.")
        data = stream.read(32769)
    if len(data) > 32768:
        raise ValueError("Yêu cầu gửi GPT Image quá lớn.")
    request = json.loads(data)
    if not isinstance(request, dict):
        raise ValueError("Yêu cầu gửi GPT Image không hợp lệ.")
    source, size, prompt = request.get("source"), request.get("size"), request.get("prompt")
    if source is not None and not isinstance(source, str):
        raise ValueError("ID ảnh nguồn không hợp lệ.")
    if size is not None and (
        not isinstance(size, list) or len(size) != 2
        or any(type(value) is not int or value <= 0 for value in size)
    ):
        raise ValueError("Kích thước ảnh yêu cầu không hợp lệ.")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
        raise ValueError("Prompt gửi GPT Image không hợp lệ.")
    return ImageRequest(source, tuple(size) if size is not None else None, prompt)


def display_size(source: Path | BytesIO) -> tuple[int, int] | None:
    try:
        with Image.open(source, formats=IMAGE_DECODERS) as image:
            if image.getexif().get(274) in {5, 6, 7, 8}:
                return image.height, image.width
            return image.size
    except (OSError, ValueError, SyntaxError, StructError, Image.DecompressionBombError):
        return None


def describe_image_result(content: bytes, expected: tuple[int, int] | None) -> tuple[str, str | None]:
    suffix = IMAGE_SUFFIXES.get(raster_signature(content[:12]), ".bin")
    if suffix == ".bin":
        return suffix, "Chưa nhận diện được định dạng ảnh GPT Image trả về. Bạn có thể tải tệp gốc."
    actual = display_size(BytesIO(content))
    if actual is None:
        return suffix, "Chưa đọc được kích thước ảnh GPT Image trả về. Tệp gốc đã được lưu."
    if expected is not None and actual != expected:
        return suffix, f"GPT Image trả ảnh {actual[0]} × {actual[1]} px. Kích thước yêu cầu là {expected[0]} × {expected[1]} px."
    return suffix, None
