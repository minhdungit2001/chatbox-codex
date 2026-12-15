import ast
import json
import os
import stat
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from struct import error as StructError
from typing import BinaryIO

import numpy as np
import cv2
from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFilter, ImageOps

from .files import IMAGE_DECODERS, MAX_IMAGE_PIXELS, encode_compact, raster_signature
from .outpaint_alignment import ExpansionCoverageError, align_expansion_candidate

MAX_EDITOR_MASK_BYTES = 16 * 1024 * 1024
REGION_PREVIEW_EDGE = 1280
REGION_FORMATS = ("PNG", "JPEG", "WEBP")

IMAGE_SUFFIXES = {
    "image/png": ".png", "image/jpeg": ".jpeg", "image/webp": ".webp",
    "image/gif": ".gif", "image/tiff": ".tiff",
}
EDITOR_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "approved": {"type": "boolean"},
        "reason": {"type": "string"},
        "repair_prompt": {"type": "string"},
    },
    "required": ["approved", "reason", "repair_prompt"],
    "additionalProperties": False,
}
EDITOR_BOUNDARY_REVIEW_SCHEMA = {
    **EDITOR_REVIEW_SCHEMA,
    "properties": {
        **EDITOR_REVIEW_SCHEMA["properties"],
        "script": {"type": "string"},
    },
    "required": [*EDITOR_REVIEW_SCHEMA["required"], "script"],
}
EDGE_TRANSFORMS = {
    "extend_top": (None, None),
    "extend_bottom": (Image.Transpose.FLIP_TOP_BOTTOM, Image.Transpose.FLIP_TOP_BOTTOM),
    "extend_left": (Image.Transpose.TRANSPOSE, Image.Transpose.TRANSPOSE),
    "extend_right": (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270),
}


def editor_max_retries() -> int:
    value = os.getenv("CHATBOX_EDITOR_MAX_RETRIES", "1")
    if value not in {"0", "1", "2", "3"}:
        raise ValueError("CHATBOX_EDITOR_MAX_RETRIES phải là 0 hoặc 1.")
    return min(int(value), 1)


@dataclass(frozen=True)
class ImageRequest:
    source: str | None
    size: tuple[int, int] | None
    prompt: str


@dataclass(frozen=True)
class CanvasExpansion:
    left: int
    top: int
    right: int
    bottom: int

    def size(self, source: tuple[int, int]) -> tuple[int, int]:
        return source[0] + self.left + self.right, source[1] + self.top + self.bottom

    def source_box(self, source: tuple[int, int]) -> tuple[int, int, int, int]:
        return self.left, self.top, self.left + source[0], self.top + source[1]

    def editable_band(self, source: tuple[int, int]) -> int:
        shortest = min(source)
        return min(96, (shortest - 1) // 3, max(2, (shortest + 12) // 25))

    def protected_box(self, source: tuple[int, int]) -> tuple[int, int, int, int]:
        left, top, right, bottom = self.source_box(source)
        band = self.editable_band(source)
        return (
            left + (band if self.left else 0), top + (band if self.top else 0),
            right - (band if self.right else 0), bottom - (band if self.bottom else 0),
        )


@dataclass(frozen=True)
class EditorGuide:
    png: bytes
    thumbnail: bytes
    expansion_size: tuple[int, int] | None
    reserve: tuple[int, int] = (0, 0)


@dataclass(frozen=True)
class BoundaryAdjustment:
    kind: str
    box: tuple[int, int, int, int]


@dataclass(frozen=True)
class ImageReview:
    approved: bool
    reason: str
    repair_prompt: str
    adjustments: tuple[BoundaryAdjustment, ...] = ()
    script: str = ""


def read_boundary_script(script: str) -> tuple[BoundaryAdjustment, ...]:
    if not isinstance(script, str) or len(script) > 1600:
        raise ValueError("Script chỉnh pixel không hợp lệ.")
    statements = ast.parse(script.strip()).body
    if len(statements) > 8:
        raise ValueError("Script chỉnh pixel có quá nhiều thao tác.")
    adjustments = []
    for statement in statements:
        if (not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call)
                or not isinstance(statement.value.func, ast.Name)):
            raise ValueError("Script chỉ được dùng thao tác pixel đã hỗ trợ.")
        call = statement.value
        if (call.func.id not in {"tone", "feather", *EDGE_TRANSFORMS} or call.keywords or len(call.args) != 4
                or any(not isinstance(arg, ast.Constant) or type(arg.value) is not int
                       or not 0 <= arg.value <= 1000 for arg in call.args)):
            raise ValueError("Thao tác hoặc tọa độ trong script không hợp lệ.")
        left, top, right, bottom = (arg.value for arg in call.args)
        if left >= right or top >= bottom:
            raise ValueError("Vùng chỉnh pixel không hợp lệ.")
        adjustments.append(BoundaryAdjustment(call.func.id, (left, top, right, bottom)))
    return tuple(adjustments)


def read_image_review(text: str) -> ImageReview:
    result = json.loads(text)
    fields = {"approved", "reason", "repair_prompt"}
    if not isinstance(result, dict) or set(result) not in (fields, fields | {"script"}):
        raise ValueError("Phản hồi kiểm tra ảnh thiếu trường bắt buộc.")
    approved, reason, repair = result["approved"], result["reason"], result["repair_prompt"]
    if (type(approved) is not bool or not isinstance(reason, str) or not isinstance(repair, str)
            or len(reason) > 1000 or len(repair) > 6500
            or (approved and repair.strip()) or (not approved and (not reason.strip() or not repair.strip()))):
        raise ValueError("Phản hồi kiểm tra ảnh không hợp lệ.")
    script = result.get("script", "")
    edits = read_boundary_script(script)
    if approved and edits:
        raise ValueError("Ảnh đạt không cần script chỉnh pixel.")
    return ImageReview(approved, reason.strip(), repair.strip(), edits, script.strip())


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
        return suffix, "Chưa nhận diện được định dạng ảnh GPT Image trả về."
    actual = display_size(BytesIO(content))
    if actual is None:
        return suffix, "Chưa đọc được kích thước ảnh GPT Image trả về."
    if expected is not None and actual != expected:
        return suffix, f"GPT Image trả ảnh {actual[0]} × {actual[1]} px. Kích thước yêu cầu là {expected[0]} × {expected[1]} px."
    return suffix, None


def region_preview_size(size: tuple[int, int]) -> tuple[int, int]:
    width, height = size
    longest = max(size)
    if longest <= REGION_PREVIEW_EDGE:
        return size
    return (
        max(1, (width * REGION_PREVIEW_EDGE + longest // 2) // longest),
        max(1, (height * REGION_PREVIEW_EDGE + longest // 2) // longest),
    )


def edit_source_size(source: BinaryIO) -> tuple[int, int]:
    try:
        header = source.read(25)
        source.seek(0)
        with Image.open(source, formats=REGION_FORMATS) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValueError("Ảnh nguồn vượt giới hạn 50 megapixel.")
            if getattr(image, "n_frames", 1) != 1 and image.format not in {"JPEG", "MPO"}:
                raise ValueError("Ảnh PNG hoặc WebP phải có một khung hình để chỉnh sửa.")
            if image.mode not in {"1", "L", "LA", "P", "RGB", "RGBA", "CMYK", "YCbCr"}:
                raise ValueError(f"Chưa hỗ trợ chế độ màu {image.mode} của ảnh nguồn.")
            if image.format == "PNG" and header[24] == 16:
                raise ValueError("Ảnh PNG 16-bit chưa được hỗ trợ. Hãy xuất ảnh PNG 8-bit.")
            profile = image.info.get("icc_profile")
            if profile and ImageCms.getOpenProfile(BytesIO(profile)).profile.xcolor_space.strip() != (
                "CMYK" if image.mode == "CMYK" else "RGB"
            ):
                raise ValueError("Ảnh nguồn có profile màu phải dùng profile RGB.")
            if image.getexif().get(274) in {5, 6, 7, 8}:
                return image.height, image.width
            return image.size
    except (OSError, SyntaxError, IndexError, StructError, Image.DecompressionBombError, ImageCms.PyCMSError) as exc:
        raise ValueError("Chưa đọc được ảnh nguồn.") from exc
    finally:
        source.seek(0)


def read_expansion(raw: str, source: BinaryIO) -> CanvasExpansion:
    try:
        request = json.loads(raw)
    except ValueError as exc:
        raise ValueError("Kích thước phần mở rộng không hợp lệ.") from exc
    if isinstance(request, dict):
        if set(request) != {"margins", "blend_edge"} or type(request["blend_edge"]) is not bool:
            raise ValueError("Thiết lập dải ghép ảnh không hợp lệ.")
        request = request["margins"]
    margins = request
    if (not isinstance(margins, list) or len(margins) != 4
            or any(type(value) is not int or not 0 <= value <= MAX_IMAGE_PIXELS for value in margins)
            or not any(margins)):
        raise ValueError("Nhập số pixel mở rộng cho ít nhất một cạnh.")
    expansion = CanvasExpansion(*margins)
    width, height = expansion.size(edit_source_size(source))
    if width * height > MAX_IMAGE_PIXELS:
        raise ValueError("Ảnh mở rộng vượt giới hạn 50 megapixel.")
    if max(width, height) > 3 * min(width, height):
        raise ValueError("Tỷ lệ khung mở rộng cần nằm trong khoảng 1:3 đến 3:1.")
    return expansion


def read_region_mask(payload: bytes, source: BinaryIO) -> Image.Image:
    size = edit_source_size(source)
    try:
        with Image.open(BytesIO(payload), formats=["PNG"]) as mask:
            if (mask.size not in (size, region_preview_size(size)) or mask.mode != "RGBA"
                    or getattr(mask, "n_frames", 1) != 1):
                raise ValueError("Vùng tô không khớp kích thước ảnh nguồn. Hãy chọn lại vùng chỉnh.")
            selection = mask.getchannel("A").point(lambda value: 255 if value >= 128 else 0)
    except (OSError, SyntaxError, StructError, Image.DecompressionBombError) as exc:
        raise ValueError("Chưa đọc được vùng chỉnh.") from exc
    if not selection.getbbox():
        raise ValueError("Hãy tô vùng bạn muốn chỉnh.")
    return selection


def source_rgba(image: Image.Image) -> tuple[Image.Image, bytes | None]:
    oriented = ImageOps.exif_transpose(image)
    profile = image.info.get("icc_profile")
    if oriented.mode == "CMYK" and profile:
        srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
        converted = ImageCms.profileToProfile(oriented, BytesIO(profile), srgb, outputMode="RGB")
        return converted.convert("RGBA"), srgb.tobytes()
    return oriented.convert("RGBA"), profile


def save_region_guide(source: Path | BinaryIO, selection: Image.Image, target: Path | BinaryIO) -> None:
    with Image.open(source, formats=REGION_FORMATS) as image:
        preview, profile = source_rgba(image)
        if profile:
            preview = ImageCms.profileToProfile(preview, BytesIO(profile), ImageCms.createProfile("sRGB"))
        preview = preview.convert("RGB")
        if selection.size != preview.size:
            selection = selection.resize(preview.size, Image.Resampling.NEAREST)
    overlay = Image.new("RGB", preview.size, "#ff2876")
    tinted = Image.blend(preview, overlay, 0.45)
    Image.composite(tinted, preview, selection).save(target, format="PNG")


def save_expansion_guide(
    source: Path | BinaryIO, expansion: CanvasExpansion, target: Path | BinaryIO,
) -> tuple[int, int]:
    base = expansion_guide_source(source)
    size = expansion.size(base.size)
    expansion_guide_image(base, expansion, size).save(target, format="PNG")
    return size


def expansion_guide_source(source: Path | BinaryIO) -> Image.Image:
    with Image.open(source, formats=REGION_FORMATS) as image:
        base, profile = source_rgba(image)
    if profile:
        base = ImageCms.profileToProfile(base, BytesIO(profile), ImageCms.createProfile("sRGB"), outputMode="RGBA")
    return base


def expansion_guide_image(base: Image.Image, expansion: CanvasExpansion, size: tuple[int, int],
                          reserve: tuple[int, int] = (0, 0), *, full_resolution: bool = False) -> Image.Image:
    pad_x, pad_y = reserve
    full_width, full_height = size[0] + 2 * pad_x, size[1] + 2 * pad_y
    preview_size = (full_width, full_height) if full_resolution else region_preview_size((full_width, full_height))
    left, top, right, bottom = expansion.source_box(base.size)
    scale_x, scale_y = preview_size[0] / full_width, preview_size[1] / full_height
    x = min(preview_size[0] - 1, round((left + pad_x) * scale_x))
    y = min(preview_size[1] - 1, round((top + pad_y) * scale_y))
    width = max(1, round((right + pad_x) * scale_x) - x)
    height = max(1, round((bottom + pad_y) * scale_y) - y)
    scaled = base if base.size == (width, height) else base.resize((width, height), Image.Resampling.LANCZOS)
    guide = Image.new("RGBA", preview_size, "#ff2876")
    guide.paste(scaled, (x, y))
    if expansion.editable_band(base.size):
        box = expansion.protected_box(base.size)
        left, top, _, _ = expansion.source_box(base.size)
        protected = (
            max(0, round((box[0] - left) * width / base.width)),
            max(0, round((box[1] - top) * height / base.height)),
            min(width, round((box[2] - left) * width / base.width)),
            min(height, round((box[3] - top) * height / base.height)),
        )
        eligible = Image.new("L", scaled.size, 255)
        eligible.paste(0, protected)
        tinted = Image.blend(scaled, Image.new("RGBA", scaled.size, "#ff2876"), 0.35)
        guide.paste(Image.composite(tinted, scaled, eligible), (x, y))
    if pad_x or pad_y:
        ImageDraw.Draw(guide).rectangle(
            (round(pad_x * scale_x), round(pad_y * scale_y),
             min(preview_size[0] - 1, round((pad_x + size[0]) * scale_x)),
             min(preview_size[1] - 1, round((pad_y + size[1]) * scale_y))),
            outline="#40eaff",
        )
    return guide


def prepare_editor_guide(source: BinaryIO, selection: Image.Image | None,
                         expansion: CanvasExpansion | None) -> EditorGuide:
    canvas = BytesIO()
    size = None
    try:
        if expansion is not None:
            base = expansion_guide_source(source)
            size = expansion.size(base.size)
            expansion_guide_image(base, expansion, size).save(canvas, format="PNG")
            thumbnail = encode_compact(canvas)
            reserve = (round(size[0] * 0.05), round(size[1] * 0.05))
            generation_guide = BytesIO()
            expansion_guide_image(base, expansion, size, reserve, full_resolution=True).save(generation_guide, format="PNG")
            return EditorGuide(generation_guide.getvalue(), thumbnail, size, reserve)
        elif selection is not None:
            save_region_guide(source, selection, canvas)
        else:
            raise ValueError("Chưa có thiết lập chỉnh ảnh.")
        canvas.seek(0)
        return EditorGuide(canvas.getvalue(), encode_compact(canvas), size)
    except (OSError, SyntaxError, StructError, Image.DecompressionBombError, ImageCms.PyCMSError) as exc:
        raise ValueError("Chưa tạo được bản xem trước vùng chỉnh ảnh.") from exc
    finally:
        source.seek(0)


def editor_guide_preview(guides: list[EditorGuide]) -> bytes:
    if len(guides) == 1:
        return guides[0].thumbnail
    tile, gap = 240, 4
    rows = (len(guides) + 1) // 2
    preview = Image.new("RGB", (2 * tile + gap, rows * tile + (rows - 1) * gap), "#171717")
    for index, guide in enumerate(guides):
        with Image.open(BytesIO(guide.thumbnail)) as image:
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            x = index % 2 * (tile + gap) + (tile - image.width) // 2
            y = index // 2 * (tile + gap) + (tile - image.height) // 2
            image = image.convert("RGBA")
            preview.paste(image, (x, y), image)
    buffer = BytesIO()
    preview.save(buffer, format="WEBP", quality=82)
    return buffer.getvalue()


def match_boundary_color(base: Image.Image, candidate: Image.Image, selection: Image.Image,
                         bounds: tuple[int, int, int, int], radius: int, *,
                         expansion: CanvasExpansion | None = None) -> Image.Image:
    patch = candidate.crop(bounds)
    left, top, right, bottom = bounds
    margin = 12 * radius
    context = (
        max(0, left - margin), max(0, top - margin),
        min(base.width, right + margin), min(base.height, bottom + margin),
    )
    area = selection.crop(context)
    area.thumbnail((384, 384), Image.Resampling.NEAREST)
    sampler = Image.Resampling.BOX
    original = base.crop(context).resize(area.size, sampler)
    generated = candidate.crop(context).resize(area.size, sampler)
    ring = ImageChops.subtract(area.filter(ImageFilter.MaxFilter(11)), area)
    for image in (original, generated):
        opaque = image.getchannel("A").point(lambda value: 255 if value == 255 else 0)
        ring = ImageChops.darker(ring, opaque)
    offsets = boundary_color_offsets(original, generated, ring)
    if not offsets or not any(offsets):
        return patch
    corrected = patch.point([max(0, min(255, value + offset)) for offset in [*offsets, 0] for value in range(256)])
    if expansion is None:
        return corrected
    width = patch.width - expansion.left - expansion.right
    height = patch.height - expansion.top - expansion.bottom
    distance = max(16, expansion.editable_band((width, height)) * 4)
    ramp = [round(255 * (1 - index / distance) ** 2) for index in range(distance)]
    horizontal = Image.new("L", (patch.width, 1))
    horizontal.putdata([0] * max(0, expansion.left - distance) + list(reversed(ramp[:expansion.left]))
                       + [255] * width + ramp[:expansion.right] + [0] * max(0, expansion.right - distance))
    vertical = Image.new("L", (1, patch.height))
    vertical.putdata([0] * max(0, expansion.top - distance) + list(reversed(ramp[:expansion.top]))
                     + [255] * height + ramp[:expansion.bottom] + [0] * max(0, expansion.bottom - distance))
    weights = ImageChops.darker(horizontal.resize(patch.size, Image.Resampling.NEAREST),
                              vertical.resize(patch.size, Image.Resampling.NEAREST))
    return Image.composite(corrected, patch, weights)


def boundary_color_offsets(original: Image.Image, generated: Image.Image,
                           sample: Image.Image, limit: int = 32) -> list[int] | None:
    count = sample.histogram()[255]
    if count < 40:
        return None
    offsets = []
    for channel in "RGB":
        delta = ImageChops.subtract(original.getchannel(channel), generated.getchannel(channel), offset=128)
        histogram = delta.histogram(mask=sample)
        total = 0
        for median, frequency in enumerate(histogram):
            total += frequency
            if total * 2 >= count:
                break
        if abs(median - 128) > limit or sum(histogram[median - 6:median + 7]) * 10 < count * 8:
            return None
        offsets.append(median - 128)
    return offsets


def read_candidate(content: bytes, base_profile: bytes | None) -> Image.Image:
    with Image.open(BytesIO(content), formats=REGION_FORMATS) as image:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("Ảnh ứng viên vượt quá giới hạn kích thước để ghép.")
        candidate = ImageOps.exif_transpose(image).convert("RGBA")
        candidate_profile = image.info.get("icc_profile")
    if candidate_profile != base_profile:
        try:
            srgb = ImageCms.createProfile("sRGB")
            candidate = ImageCms.profileToProfile(
                candidate, BytesIO(candidate_profile) if candidate_profile else srgb,
                BytesIO(base_profile) if base_profile else srgb, outputMode="RGBA",
            )
        except (OSError, ImageCms.PyCMSError) as exc:
            raise ValueError("Chưa căn được profile màu của ảnh ứng viên với ảnh nguồn.") from exc
    return candidate


def aligned_candidate(content: bytes, size: tuple[int, int], base_profile: bytes | None) -> Image.Image:
    candidate = read_candidate(content, base_profile)
    width, height = size
    actual_width, actual_height = candidate.size
    if abs(actual_width * height / (actual_height * width) - 1) > 0.02:
        raise ValueError(
            f"Ảnh ứng viên {actual_width} × {actual_height} px có tỷ lệ khác khung đích "
            f"{width} × {height} px. Hãy giữ tỷ lệ và vị trí các chi tiết."
        )
    return candidate if candidate.size == size else ImageOps.fit(candidate, size, Image.Resampling.LANCZOS)


def encode_composite(result: Image.Image, profile: bytes | None) -> BytesIO:
    result.info.clear()
    buffer = BytesIO()
    result.save(buffer, format="PNG", icc_profile=profile)
    return buffer


def restore_expansion_original(result: Image.Image, base: Image.Image, expansion: CanvasExpansion) -> None:
    box = expansion.source_box(base.size)
    band = expansion.editable_band(base.size)
    if not band:
        result.paste(base, box)
        return
    width, height = base.size
    fade = [round(255 * t * t * (3 - 2 * t)) for t in (index / band for index in range(band))]
    left, top, right, bottom = (band if amount else 0 for amount in (
        expansion.left, expansion.top, expansion.right, expansion.bottom,
    ))
    horizontal = Image.new("L", (width, 1))
    horizontal.putdata([*fade[:left], *([255] * (width - left - right)), *reversed(fade[:right])])
    vertical = Image.new("L", (1, height))
    vertical.putdata([*fade[:top], *([255] * (height - top - bottom)), *reversed(fade[:bottom])])
    alpha = ImageChops.darker(
        horizontal.resize(base.size, Image.Resampling.NEAREST),
        vertical.resize(base.size, Image.Resampling.NEAREST),
    )
    result.paste(Image.composite(base, result.crop(box), alpha), box)


def composite_expansion(source: Path, content: bytes, expansion: CanvasExpansion, *, preview: bool = False,
                        reserve: tuple[int, int] = (0, 0)) -> bytes:
    with Image.open(source, formats=REGION_FORMATS) as image:
        base, profile = source_rgba(image)
    size = expansion.size(base.size)
    box = expansion.source_box(base.size)
    protected = expansion.protected_box(base.size)
    candidate = align_expansion_candidate(base, read_candidate(content, profile), size, box,
                                          preview=preview, reserve=reserve)
    if not preview:
        outside = Image.new("L", size, 255)
        outside.paste(0, box)
        opacity = candidate.getchannel("A")
        if not ImageChops.multiply(opacity, outside).getbbox():
            raise ExpansionCoverageError("GPT Image chưa tạo nội dung ở phần mở rộng.")
        if base.getchannel("A").getextrema()[0] == 255 and ImageChops.multiply(
            opacity.point(lambda value: 255 if value < 240 else 0), outside,
        ).getbbox():
            raise ExpansionCoverageError("Ảnh AI còn vùng trống trong phần cần mở rộng.")
        del outside, opacity
    background = Image.new("RGBA", size)
    background.paste(base, box)
    allowed = Image.new("L", size, 255)
    allowed.paste(0, protected)
    radius = max(1, min(12, round(max(size) / 600)))
    result = match_boundary_color(background, candidate, allowed, (0, 0, *size), radius, expansion=expansion)
    del background, candidate
    if preview:
        overlap = result.crop(box)
        missing = overlap.getchannel("A").point(lambda value: 255 if value == 0 else 0)
        result.paste(Image.composite(base, overlap, missing), box)
    restore_expansion_original(result, base, expansion)
    buffer = encode_composite(result, profile)
    with Image.open(buffer, formats=["PNG"]) as published:
        original_pixels = base.crop(tuple(value - box[index % 2] for index, value in enumerate(protected)))
        if ImageChops.difference(original_pixels, published.crop(protected)).getbbox(alpha_only=False):
            raise ValueError("Ảnh mở rộng đã thay đổi điểm ảnh trong vùng được bảo vệ.")
    return buffer.getvalue()


def save_expansion_seams(candidate: Path, expansion: CanvasExpansion) -> list[Path]:
    seams = []
    with Image.open(candidate, formats=["PNG"]) as image:
        source_size = (
            image.width - expansion.left - expansion.right,
            image.height - expansion.top - expansion.bottom,
        )
        left, top, right, bottom = expansion.source_box(source_size)
        span = max(96, expansion.editable_band(source_size) + 48)
        for side, margin, box in (
            ("left", expansion.left, (left - span, top - span, left + span, bottom + span)),
            ("top", expansion.top, (left - span, top - span, right + span, top + span)),
            ("right", expansion.right, (right - span, top - span, right + span, bottom + span)),
            ("bottom", expansion.bottom, (left - span, bottom - span, right + span, bottom + span)),
        ):
            if margin:
                x1, y1, x2, y2 = box
                seam = image.crop((max(0, x1), max(0, y1), min(image.width, x2), min(image.height, y2)))
                seam.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
                path = candidate.with_name(f"{candidate.stem}-seam-{side}.png")
                seam.save(path, format="PNG", icc_profile=image.info.get("icc_profile"))
                seams.append(path)
    return seams


@dataclass(frozen=True)
class DetailRegion:
    bounds: tuple[int, int, int, int]
    component: int


def region_detail_boxes(selection: Image.Image, size: tuple[int, int], limit: int = 12) -> list[DetailRegion]:
    width, height = size
    mask = np.asarray(selection.convert("L"))
    contours, _ = cv2.findContours(mask.copy(), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)
    scale_x, scale_y = width / selection.width, height / selection.height
    candidates = []
    for component, contour in enumerate(contours):
        perimeter = cv2.arcLength(contour, True) * max(scale_x, scale_y)
        samples = min(8, max(1, int(np.ceil(perimeter / 576))))
        points = contour[:, 0, :]
        for index in range(samples):
            x, y = points[index * len(points) // samples]
            x, y = round(int(x) * scale_x), round(int(y) * scale_y)
            bounds = (max(0, x - 384), max(0, y - 384), min(width, x + 384), min(height, y + 384))
            candidates.append((index, component, bounds))
    candidates.sort(key=lambda item: (item[0], item[1]))
    regions = []
    for _, component, bounds in candidates:
        center = ((bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2)
        if any(region.component == component and
               abs((region.bounds[0] + region.bounds[2]) / 2 - center[0]) < 192 and
               abs((region.bounds[1] + region.bounds[3]) / 2 - center[1]) < 192 for region in regions):
            continue
        regions.append(DetailRegion(bounds, component))
        if len(regions) >= limit:
            break
    return regions


def save_original_detail_crops(candidate: Path, selection: Image.Image | None,
                               expansion: CanvasExpansion | None) -> list[Path]:
    with Image.open(candidate, formats=["PNG"]) as image:
        width, height = image.size
        if expansion is not None:
            source_size = (width - expansion.left - expansion.right, height - expansion.top - expansion.bottom)
            left, top, right, bottom = expansion.source_box(source_size)
        elif selection is not None:
            regions = region_detail_boxes(selection, (width, height))
        else:
            return []
        if expansion is not None:
            points = [(left, (top + bottom) // 2), (right, (top + bottom) // 2),
                      ((left + right) // 2, top), ((left + right) // 2, bottom)]
            regions = [DetailRegion((max(0, x - 384), max(0, y - 384),
                                     min(width, x + 384), min(height, y + 384)), 0) for x, y in points]
        paths = []
        metadata = []
        for index, region in enumerate(regions):
            box = region.bounds
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            path = candidate.with_name(f"{candidate.stem}-detail-{index}.png")
            image.crop(box).save(path, format="PNG", icc_profile=image.info.get("icc_profile"))
            paths.append(path)
            metadata.append({"path": str(path), "source_box": box, "component": region.component,
                             "source_size": [width, height], "crop_size": [box[2] - box[0], box[3] - box[1]]})
        geometry = {"canvas_size": [width, height], "crops": metadata}
        if selection is not None and expansion is None:
            geometry["mask_size"] = list(selection.size)
            geometry["mask_to_canvas_scale"] = [width / selection.width, height / selection.height]
        if expansion is not None:
            geometry["source_box"] = list(expansion.source_box(source_size))
            geometry["protected_box"] = list(expansion.protected_box(source_size))
        candidate.with_name(f"{candidate.stem}-detail-map.json").write_text(
            json.dumps(geometry, ensure_ascii=False), encoding="utf-8",
        )
        return paths


def extend_existing_edge(composite: Image.Image, kind: str, patch_box: tuple[int, int, int, int],
                         source_box: tuple[int, int, int, int]) -> bool:
    left, top, right, bottom = patch_box
    width, height = composite.size
    axis = height if kind in ("extend_top", "extend_bottom") else width
    limit = min(192, max(2, round(axis * 0.035)))
    depth = min(axis, limit + 20)
    area = {
        "extend_top": (left, 0, right, depth), "extend_bottom": (left, height - depth, right, height),
        "extend_left": (0, top, depth, bottom), "extend_right": (width - depth, top, width, bottom),
    }[kind]
    x, y, x2, y2 = area
    enabled = Image.new("L", (x2 - x, y2 - y))
    enabled.paste(255, (left - x, top - y, right - x, bottom - y))
    enabled.paste(0, tuple(value - (x, y)[index % 2] for index, value in enumerate(source_box)))
    patch = composite.crop(area)
    forward, reverse = EDGE_TRANSFORMS[kind]
    if forward is not None:
        patch, enabled = patch.transpose(forward), enabled.transpose(forward)
    pixels = np.array(patch)
    opaque = pixels[:, :, 3] >= 240
    first = opaque.argmax(axis=0)
    columns = np.arange(patch.width)
    rows = np.arange(patch.height)[:, None]
    fill = ((rows < first) & (first <= limit) & (np.asarray(enabled) != 0))
    if not fill.any():
        return False
    from_edge = pixels[first, columns, :3].astype(np.float32)
    inward = np.minimum(first + 12, patch.height - 1)
    sample = pixels[inward, columns, :3].astype(np.float32)
    slope = np.clip((from_edge - sample) / np.maximum(1, inward - first)[:, None], -0.2, 0.2)
    slope[~opaque[inward, columns]] = 0
    # Avoid amplifying column-level noise as the color is extrapolated away from the edge.
    kernel = np.ones(13, dtype=np.float32) / 13
    padded = np.pad(slope, ((6, 6), (0, 0)), mode="edge")
    slope = np.stack([np.convolve(channel, kernel, mode="valid") for channel in padded.T], axis=1)
    residual = np.clip((first - rows)[:, :, None] * slope, -16, 16)
    colors = np.clip(np.round(from_edge + residual), 0, 255).astype(np.uint8)
    pixels[fill, :3] = colors[fill]
    pixels[fill, 3] = 255
    result = Image.fromarray(pixels)
    if reverse is not None:
        result = result.transpose(reverse)
    composite.paste(result, (x, y))
    return True


def has_expansion_gap(content: bytes, source_box: tuple[int, int, int, int]) -> bool:
    with Image.open(BytesIO(content), formats=["PNG"]) as image:
        missing = image.getchannel("A").point(lambda value: 255 if value < 240 else 0)
    missing.paste(0, source_box)
    return bool(missing.getbbox())


def validate_sol_repair(source: Path, previous: bytes, repaired: bytes, selection: Image.Image | None,
                        expansion: CanvasExpansion | None) -> bytes:
    with Image.open(BytesIO(previous), formats=["PNG"]) as image:
        before = image.convert("RGBA")
        profile = image.info.get("icc_profile")
    with Image.open(BytesIO(repaired), formats=["PNG"]) as image:
        if image.size != before.size or getattr(image, "n_frames", 1) != 1:
            raise ValueError("Ảnh SOL sửa không giữ kích thước khung.")
        after = image.convert("RGBA")
    allowed = Image.new("L", before.size, 255)
    if expansion is not None:
        with Image.open(source, formats=REGION_FORMATS) as image:
            original_size = ImageOps.exif_transpose(image).size
        allowed.paste(0, expansion.protected_box(original_size))
    elif selection is not None:
        allowed = selection.resize(before.size, Image.Resampling.NEAREST)
    else:
        raise ValueError("Không tìm thấy vùng được phép sửa.")
    difference = ImageChops.difference(before, after)
    if not difference.getbbox(alpha_only=False):
        raise ValueError("SOL chưa thay đổi pixel nào.")
    difference.paste(0, (0, 0, *before.size), allowed)
    if difference.getbbox(alpha_only=False):
        raise ValueError("SOL đã thay đổi pixel ngoài vùng được phép.")
    return encode_composite(after, profile).getvalue()


def adjust_composite_boundary(source: Path, content: bytes, adjustments: tuple[BoundaryAdjustment, ...],
                              selection: Image.Image | None, expansion: CanvasExpansion | None, *,
                              fill_missing: bool = False) -> bytes | None:
    with Image.open(source, formats=REGION_FORMATS) as image:
        original, profile = source_rgba(image)
    with Image.open(BytesIO(content), formats=["PNG"]) as image:
        composite = image.convert("RGBA")
    width, height = composite.size
    if expansion is not None and expansion.size(original.size) == composite.size:
        source_box = expansion.source_box(original.size)
        protected = expansion.protected_box(original.size)
        band = expansion.editable_band(original.size)
        radius = max(2, min(24, band // 2))
        outer = radius * 4
        edges = Image.new("L", composite.size)
        left, top, right, bottom = source_box
        for margin, rect in (
            (expansion.left, (left - outer, top - outer, left + band, bottom + outer)),
            (expansion.top, (left - outer, top - outer, right + outer, top + band)),
            (expansion.right, (right - band, top - outer, right + outer, bottom + outer)),
            (expansion.bottom, (left - outer, bottom - band, right + outer, bottom + outer)),
        ):
            if margin:
                edges.paste(255, rect)
        edges = ImageChops.darker(edges, edges.filter(ImageFilter.GaussianBlur(radius)))
        edges.paste(0, protected)
    elif expansion is None and selection is not None and original.size == composite.size:
        source_box = (0, 0, width, height)
        radius = max(2, min(24, round(max(composite.size) / 180)))
        allowed = selection.resize(composite.size, Image.Resampling.NEAREST)
        edges = ImageChops.multiply(allowed, ImageChops.invert(allowed.filter(ImageFilter.GaussianBlur(radius))))
    else:
        return None

    allow_edge = fill_missing and expansion is not None and original.getchannel("A").getextrema()[0] == 255
    changed = False
    for adjustment in adjustments:
        a, b, c, d = adjustment.box
        patch_box = (a * width // 1000, b * height // 1000,
                     (c * width + 999) // 1000, (d * height + 999) // 1000)
        left, top, right, bottom = patch_box
        if adjustment.kind in EDGE_TRANSFORMS:
            if allow_edge:
                changed |= extend_existing_edge(composite, adjustment.kind, patch_box, source_box)
            continue
        strength = edges.crop(patch_box)
        if not strength.getbbox():
            continue
        padding = radius * 3
        context = (max(0, left - padding), max(0, top - padding),
                   min(width, right + padding), min(height, bottom + padding))
        source_x, source_y, _, _ = source_box
        reference = original.crop((context[0] - source_x, context[1] - source_y,
                                   context[2] - source_x, context[3] - source_y))
        existing = composite.crop(context)
        sample = edges.crop(context).point(lambda value: 255 if value >= 12 else 0)
        for image in (reference, existing):
            eligible = image.getchannel("A").point(lambda value: 255 if value >= 240 else 0)
            sample = ImageChops.darker(sample, eligible)
        offsets = boundary_color_offsets(reference, existing, sample, limit=24)
        if offsets is None:
            continue

        patch = composite.crop(patch_box)
        patch_width, patch_height = patch.size
        inset = min(radius, patch_width // 4, patch_height // 4)
        window = Image.new("L", patch.size)
        window.paste(255, (inset, inset, patch_width - inset, patch_height - inset))
        strength = ImageChops.multiply(strength, window.filter(ImageFilter.GaussianBlur(inset / 2)))
        visible = patch.getchannel("A").point(lambda value: 255 if value >= 240 else 0)
        strength = ImageChops.multiply(strength, visible)
        source_patch = reference.crop((left - context[0], top - context[1], right - context[0], bottom - context[1]))
        if adjustment.kind == "tone":
            if not any(offsets):
                continue
            if expansion is not None:
                outside = Image.new("L", patch.size, 255)
                outside.paste(0, tuple(value - (left, top)[index % 2] for index, value in enumerate(source_box)))
                strength = ImageChops.multiply(strength, outside)
            replacement = patch.point([max(0, min(255, x + offset))
                                       for offset in [*offsets, 0] for x in range(256)])
        else:
            opaque = source_patch.getchannel("A").point(lambda value: 128 if value >= 240 else 0)
            strength = ImageChops.multiply(strength, opaque)
            replacement = source_patch
            replacement.putalpha(patch.getchannel("A"))
        adjusted = Image.composite(replacement, patch, strength)
        if ImageChops.difference(adjusted, patch).getbbox(alpha_only=False):
            composite.paste(adjusted, patch_box)
            changed = True
    return encode_composite(composite, profile).getvalue() if changed else None


def composite_region(source: Path, content: bytes, selection: Image.Image) -> bytes:
    with Image.open(source, formats=REGION_FORMATS) as image:
        base, base_profile = source_rgba(image)
    width, height = base.size
    candidate = aligned_candidate(content, base.size, base_profile)
    allowed = selection.resize(base.size, Image.Resampling.NEAREST)
    bounds = allowed.getbbox()
    if bounds is None:
        raise ValueError("Vùng chỉnh không chứa điểm ảnh trên ảnh nguồn.")
    radius = max(1, min(12, round(max(base.size) / 600)))
    alpha = ImageChops.darker(allowed, allowed.filter(ImageFilter.GaussianBlur(radius))).crop(bounds)
    result = base.copy()
    patch = match_boundary_color(base, candidate, allowed, bounds, radius)
    result.paste(patch, bounds, alpha)
    buffer = encode_composite(result, base_profile)
    with Image.open(buffer, formats=["PNG"]) as published:
        changed = False
        for top in range(0, height, 256):
            band = (0, top, width, min(top + 256, height))
            diff = ImageChops.difference(base.crop(band), published.crop(band))
            changed |= bool(diff.getbbox(alpha_only=False))
            diff.paste(0, (0, 0, *diff.size), allowed.crop(band))
            if diff.getbbox(alpha_only=False):
                raise ValueError("Ảnh đã ghép thay đổi điểm ảnh ngoài vùng cho phép.")
        if not changed:
            raise ValueError("Ảnh ứng viên chưa tạo thay đổi nào trong vùng đã chọn.")
    return buffer.getvalue()
