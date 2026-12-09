"""Small helpers for working inside a rectangular region of interest."""

from typing import Optional, Tuple

import numpy as np


def crop(frame: np.ndarray, roi: Optional[Tuple[int, int, int, int]]) -> Tuple[np.ndarray, int, int]:
    """Returns (sub_image, offset_x, offset_y). The ROI is clamped to the frame."""
    if roi is None:
        return frame, 0, 0
    h, w = frame.shape[:2]
    x, y, rw, rh = roi
    x = max(0, min(int(x), w - 1))
    y = max(0, min(int(y), h - 1))
    rw = max(1, min(int(rw), w - x))
    rh = max(1, min(int(rh), h - y))
    return frame[y : y + rh, x : x + rw], x, y
