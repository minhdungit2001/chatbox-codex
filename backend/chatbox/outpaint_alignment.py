from dataclasses import dataclass
from math import ceil

import cv2
import numpy as np
from PIL import Image, ImageOps

LAYOUT_RATIO_TOLERANCE = 0.08
EDGE_COVERAGE_FRACTION = 0.01
MAX_EDGE_COVERAGE_PIXELS = 12


class ExpansionCoverageError(ValueError):
    pass


@dataclass(frozen=True)
class Registration:
    scale: float
    x: float
    y: float


def registration_sample(image: Image.Image) -> tuple[np.ndarray, tuple[float, float], np.ndarray]:
    sample = image.copy()
    sample.thumbnail((900, 900), Image.Resampling.LANCZOS)
    factors = image.width / sample.width, image.height / sample.height
    opaque = np.asarray(sample.getchannel("A").point(lambda value: 255 if value >= 200 else 0))
    return np.asarray(sample.convert("L")), factors, opaque


def register_overlap(original: Image.Image, candidate: Image.Image) -> Registration | None:
    raw, raw_factors, raw_mask = registration_sample(original)
    generated, generated_factors, generated_mask = registration_sample(candidate)
    detector = cv2.SIFT_create(nfeatures=1600, contrastThreshold=0.02)
    raw_points, raw_descriptors = detector.detectAndCompute(raw, raw_mask)
    candidate_points, candidate_descriptors = detector.detectAndCompute(generated, generated_mask)
    if raw_descriptors is None or candidate_descriptors is None:
        return None
    matcher = cv2.BFMatcher(cv2.NORM_L2)

    def matches(first, second):
        return {a.queryIdx: a.trainIdx for a, b in (
            pair for pair in matcher.knnMatch(first, second, k=2) if len(pair) == 2
        ) if a.distance < 0.78 * b.distance}

    forward = matches(candidate_descriptors, raw_descriptors)
    backward = matches(raw_descriptors, candidate_descriptors)
    pairs = [(left, right) for left, right in forward.items() if backward.get(right) == left]
    if len(pairs) < 8:
        return None
    generated_xy = np.array([candidate_points[a].pt for a, _ in pairs]) * generated_factors
    raw_xy = np.array([raw_points[b].pt for _, b in pairs]) * raw_factors
    tolerance = max(raw_factors) * 3
    matrix, inliers = cv2.estimateAffinePartial2D(
        generated_xy, raw_xy, method=cv2.RANSAC, ransacReprojThreshold=tolerance,
    )
    if matrix is None:
        return None
    consistent = inliers.ravel().astype(bool)
    if consistent.sum() < max(8, len(pairs) * 0.35):
        return None
    generated_xy, raw_xy = generated_xy[consistent], raw_xy[consistent]
    if (_point_spread(raw_xy) < np.array(original.size) * 0.15).any():
        return None

    # The original image is the reference grid. Fit one uniform scale and a translation.
    centered = generated_xy - generated_xy.mean(axis=0)
    scale = np.sum(centered * (raw_xy - raw_xy.mean(axis=0))) / np.sum(centered**2)
    x, y = np.median(raw_xy - generated_xy * scale, axis=0)
    residual = np.linalg.norm(generated_xy * scale + (x, y) - raw_xy, axis=1)
    if scale <= 0 or np.percentile(residual, 80) > tolerance:
        return None
    return Registration(float(scale), float(x), float(y))


def _point_spread(points: np.ndarray) -> np.ndarray:
    return np.percentile(points, 90, axis=0) - np.percentile(points, 10, axis=0)


def layout_matches_overlap(original: Image.Image, placed: Image.Image) -> bool:
    raw, _, mask = registration_sample(original)
    generated = np.asarray(placed.convert("L").resize(raw.shape[::-1], Image.Resampling.LANCZOS))
    opaque = cv2.erode(mask, np.ones((7, 7), dtype=np.uint8)) > 0
    if not opaque.any():
        return False
    raw_detail = cv2.Laplacian(cv2.GaussianBlur(raw, (5, 5), 0), cv2.CV_32F)[opaque]
    generated_detail = cv2.Laplacian(cv2.GaussianBlur(generated, (5, 5), 0), cv2.CV_32F)[opaque]
    if np.std(raw_detail) < 1.5:
        return np.std(generated_detail) < 2.5
    if np.std(generated_detail) < 1.5:
        return False
    return bool(np.corrcoef(raw_detail, generated_detail)[0, 1] >= 0.65)


def align_expansion_candidate(original: Image.Image, candidate: Image.Image,
                              size: tuple[int, int], box: tuple[int, int, int, int], *,
                              preview: bool = False, reserve: tuple[int, int] = (0, 0)) -> Image.Image:
    registration = register_overlap(original, candidate)
    if registration is not None:
        scale = registration.scale
        origin = (registration.x + box[0], registration.y + box[1])
        crop = (
            -origin[0] / scale, -origin[1] / scale,
            (size[0] - origin[0]) / scale, (size[1] - origin[1]) / scale,
        )
        left, top, right, bottom = (
            max(0.0, amount) for amount in (-crop[0], -crop[1], crop[2] - candidate.width, crop[3] - candidate.height)
        )
        tolerance = [
            min(MAX_EDGE_COVERAGE_PIXELS, max(2, extent * EDGE_COVERAGE_FRACTION)) for extent in size
        ]
        if max(left, right) * scale > tolerance[0] or max(top, bottom) * scale > tolerance[1]:
            if preview:
                return candidate.transform(
                    size, Image.Transform.AFFINE, (1 / scale, 0, crop[0], 0, 1 / scale, crop[1]),
                    resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0),
                )
            raise ExpansionCoverageError("Ảnh AI đã căn được theo ảnh gốc nhưng chưa phủ đủ khung mở rộng.")
        if any((left, top, right, bottom)):
            padding = tuple(ceil(value) for value in (top, bottom, left, right))
            candidate = Image.fromarray(cv2.copyMakeBorder(np.asarray(candidate), *padding, cv2.BORDER_REPLICATE))
            padded_left, padded_top = padding[2], padding[0]
            crop = (crop[0] + padded_left, crop[1] + padded_top,
                    crop[2] + padded_left, crop[3] + padded_top)
        return candidate.resize(size, Image.Resampling.LANCZOS, box=crop)

    width, height = size
    ratio_error = abs(candidate.width * height / (candidate.height * width) - 1)
    if ratio_error <= LAYOUT_RATIO_TOLERANCE:
        pad_x, pad_y = reserve
        if pad_x or pad_y:
            crop_width, crop_height = width + 2 * pad_x, height + 2 * pad_y
            scale = min(candidate.width / crop_width, candidate.height / crop_height)
            x, y = (candidate.width - width * scale) / 2, (candidate.height - height * scale) / 2
            padded = candidate.resize(
                size, Image.Resampling.LANCZOS,
                box=(x, y, x + width * scale, y + height * scale),
            )
            if layout_matches_overlap(original, padded.crop(box)):
                return padded
        placed = ImageOps.fit(candidate, size, Image.Resampling.LANCZOS)
        if preview or layout_matches_overlap(original, placed.crop(box)):
            return placed
    if preview:
        return ImageOps.fit(candidate, size, Image.Resampling.LANCZOS)
    raise ValueError(
        f"Chưa căn được phần chồng lấn của ảnh AI {candidate.width} × {candidate.height} px "
        f"với khung {width} × {height} px. Hãy giữ đúng vị trí và tỷ lệ của cảnh gốc."
    )
