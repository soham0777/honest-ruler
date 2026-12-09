"""
Synthetic scene generator with exact ground truth. Used by the demo, the tests and
anyone without a webcam. The scene is rendered on a known plane through a perspective
camera, so the true sizes are known exactly.
"""

from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from .references import REFERENCES

# Sheet corners in pixels (TL, TR, BR, BL). Edge lengths keep the A4 ratio of about 1.41.
DEFAULT_SHEET_PX = [(450, 90), (850, 100), (880, 660), (420, 650)]


def _rect_corners(cx: float, cy: float, w: float, h: float, angle_deg: float) -> np.ndarray:
    a = np.radians(angle_deg)
    local = np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return local @ rot.T + np.array([cx, cy])


def build_scene(
    objects: Sequence[Tuple[float, float, float, float, float]],
    reference: str = "a4",
    size: Tuple[int, int] = (1280, 720),
    sheet_px: Optional[List[Tuple[int, int]]] = None,
    noise_sigma: float = 0.0,
    seed: int = 0,
) -> Tuple[np.ndarray, List[dict]]:
    """
    objects: (centre_x_mm, centre_y_mm, width_mm, height_mm, angle_deg) on the table plane,
    in the same millimetre frame where the reference sheet's top-left corner is (0, 0).
    Returns (BGR image, ground-truth list).
    """
    ref = REFERENCES[reference]
    W, H = size
    sheet = np.array(sheet_px or DEFAULT_SHEET_PX, dtype=np.float32)
    world_sheet = np.array(
        [[0, 0], [ref.width_mm, 0], [ref.width_mm, ref.height_mm], [0, ref.height_mm]], dtype=np.float32
    )
    pixel_to_mm = cv2.getPerspectiveTransform(sheet, world_sheet)
    mm_to_pixel = np.linalg.inv(pixel_to_mm)

    img = np.full((H, W, 3), 25, dtype=np.uint8)

    def fill(world_pts: np.ndarray, value: int):
        px = cv2.perspectiveTransform(world_pts.astype(np.float64).reshape(-1, 1, 2), mm_to_pixel)
        cv2.fillPoly(img, [np.round(px.reshape(-1, 2)).astype(np.int32)], (value, value, value))

    fill(world_sheet, 245)

    truth = []
    for i, (cx, cy, w, h, ang) in enumerate(objects):
        corners = _rect_corners(cx, cy, w, h, ang)
        fill(corners, 150)
        truth.append({"id": i, "length_mm": max(w, h), "width_mm": min(w, h), "area_mm2": w * h})

    if noise_sigma > 0:
        rng = np.random.default_rng(seed)
        noise = rng.normal(0.0, noise_sigma, img.shape)
        img = np.clip(img.astype(np.float64) + noise, 0, 255).astype(np.uint8)

    return img, truth
