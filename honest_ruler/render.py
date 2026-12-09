"""Draws measurements on the frame. ASCII-only labels, because OpenCV's Hershey fonts cannot draw '±'."""

from typing import Iterable, Optional, Tuple

import cv2
import numpy as np

from .calibration import Calibration
from .measure import Measurement

GRADE_COLORS = {"A": (80, 220, 80), "B": (0, 200, 255), "C": (60, 60, 255)}


def draw(
    frame: np.ndarray,
    measurements: Iterable[Measurement],
    cal: Optional[Calibration] = None,
    roi: Optional[Tuple[int, int, int, int]] = None,
    labels: Optional[list] = None,
) -> np.ndarray:
    out = frame.copy()
    if roi is not None:
        x, y, w, h = roi
        cv2.rectangle(out, (x, y), (x + w, y + h), (0, 255, 128), 2)
    if cal is not None:
        cv2.polylines(out, [cal.corners_px.astype(np.int32)], True, (255, 200, 0), 2)

    for i, m in enumerate(measurements):
        color = GRADE_COLORS.get(m.grade, (255, 255, 255))
        cv2.polylines(out, [np.round(m.box_px).astype(np.int32)], True, color, 2)
        cx, cy = int(m.center_px[0]), int(m.center_px[1])
        text = f"L {m.length_mm:.1f}+-{m.length_unc_mm:.1f}  W {m.width_mm:.1f}+-{m.width_unc_mm:.1f} mm  [{m.grade}]"
        if labels and i < len(labels) and labels[i]:
            text = f"#{labels[i]}  " + text
        cv2.putText(out, text, (max(cx - 150, 5), max(cy - 10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    return out
