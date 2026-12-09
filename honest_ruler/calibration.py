"""
Reference-based calibration.

Finds a bright sheet or card with a known size, fits a pixel-to-millimetre homography
from its four corners, and measures how well the sheet's outline matches a perfect rectangle.
That outline residual becomes the calibration's uncertainty term.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Tuple

import cv2
import numpy as np

from .references import ASPECT_TOLERANCE, REFERENCES, Reference
from .roi import crop

Roi = Optional[Tuple[int, int, int, int]]


@dataclass
class Calibration:
    reference: str
    H: np.ndarray            # pixel -> mm (3x3)
    H_inv: np.ndarray        # mm -> pixel (3x3)
    fit_rms_mm: float        # RMS distance of the sheet outline from a perfect rectangle
    corners_px: np.ndarray   # 4x2, ordered TL, TR, BR, BL
    sheet_mm: np.ndarray     # 4x2, the sheet's outline in millimetres (same order)
    created_at: str

    def image_to_world(self, pts: np.ndarray) -> np.ndarray:
        p = np.asarray(pts, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(p, self.H).reshape(-1, 2)

    def world_to_image(self, pts: np.ndarray) -> np.ndarray:
        p = np.asarray(pts, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(p, self.H_inv).reshape(-1, 2)

    def to_dict(self) -> dict:
        return {
            "reference": self.reference,
            "H": self.H.tolist(),
            "fit_rms_mm": self.fit_rms_mm,
            "corners_px": self.corners_px.tolist(),
            "sheet_mm": self.sheet_mm.tolist(),
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Calibration":
        H = np.array(d["H"], dtype=np.float64)
        return cls(
            reference=d["reference"],
            H=H,
            H_inv=np.linalg.inv(H),
            fit_rms_mm=float(d["fit_rms_mm"]),
            corners_px=np.array(d["corners_px"], dtype=np.float64),
            sheet_mm=np.array(d["sheet_mm"], dtype=np.float64),
            created_at=d["created_at"],
        )


def order_corners(pts: np.ndarray) -> np.ndarray:
    """Orders four points as top-left, top-right, bottom-right, bottom-left."""
    p = np.asarray(pts, dtype=np.float64).reshape(4, 2)
    s = p.sum(axis=1)
    d = p[:, 1] - p[:, 0]
    out = np.zeros((4, 2))
    out[0] = p[np.argmin(s)]
    out[2] = p[np.argmax(s)]
    out[1] = p[np.argmin(d)]
    out[3] = p[np.argmax(d)]
    return out


def _distance_to_rectangle_outline(pts_mm: np.ndarray, w: float, h: float) -> np.ndarray:
    segments = [((0, 0), (w, 0)), ((w, 0), (w, h)), ((w, h), (0, h)), ((0, h), (0, 0))]
    best = np.full(len(pts_mm), np.inf)
    for a, b in segments:
        a = np.array(a, dtype=np.float64)
        ab = np.array(b, dtype=np.float64) - a
        t = np.clip(((pts_mm - a) @ ab) / (ab @ ab), 0.0, 1.0)
        proj = a + t[:, None] * ab
        best = np.minimum(best, np.linalg.norm(pts_mm - proj, axis=1))
    return best


def find_reference_sheet(
    frame: np.ndarray,
    references: Iterable[str] = ("a4", "letter", "credit_card"),
    roi: Roi = None,
    threshold: int = 200,
    min_area_frac: float = 0.02,
    max_area_frac: float = 0.90,
) -> Optional[Tuple[str, np.ndarray, np.ndarray]]:
    """
    Looks for a bright quadrilateral whose aspect ratio matches one of the named references.
    Returns (reference_name, corners_px_4x2_global, contour_global) or None.
    """
    sub, ox, oy = crop(frame, roi)
    gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY) if sub.ndim == 3 else sub
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, mask = cv2.threshold(blurred, threshold, 255, cv2.THRESH_BINARY)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    crop_area = gray.shape[0] * gray.shape[1]
    refs = [REFERENCES[n] for n in references]

    best: Optional[Tuple[float, str, np.ndarray, np.ndarray]] = None
    for cnt in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(cnt)
        if not (min_area_frac * crop_area <= area <= max_area_frac * crop_area):
            continue
        approx = cv2.approxPolyDP(cnt, 0.02 * cv2.arcLength(cnt, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue

        corners = order_corners(approx)
        top = np.linalg.norm(corners[1] - corners[0])
        left = np.linalg.norm(corners[3] - corners[0])
        if min(top, left) == 0:
            continue
        aspect = max(top, left) / min(top, left)

        for ref in refs:
            miss = abs(aspect - ref.aspect) / ref.aspect
            if miss <= ASPECT_TOLERANCE and (best is None or miss < best[0]):
                cnt_g = cnt.copy()
                cnt_g[:, :, 0] += ox
                cnt_g[:, :, 1] += oy
                corners_g = corners.copy()
                corners_g[:, 0] += ox
                corners_g[:, 1] += oy
                best = (miss, ref.name, corners_g, cnt_g)

    if best is None:
        return None
    return best[1], best[2], best[3]


def calibrate(
    frame: np.ndarray,
    reference: str = "a4",
    roi: Roi = None,
    references: Iterable[str] = ("a4", "letter", "credit_card"),
) -> Optional[Calibration]:
    """
    Calibrates from a visible reference sheet. Pass a reference name to force one type,
    or "auto" to let the detector pick the best match from `references`.
    """
    names = [reference] if reference != "auto" else list(references)
    found = find_reference_sheet(frame, names, roi=roi)
    if found is None:
        return None
    ref_name, corners, contour = found
    ref: Reference = REFERENCES[ref_name]

    # The longer pixel edge must map to the longer reference side, or the scale is wrong.
    top = np.linalg.norm(corners[1] - corners[0])
    left = np.linalg.norm(corners[3] - corners[0])
    long_mm, short_mm = max(ref.width_mm, ref.height_mm), min(ref.width_mm, ref.height_mm)
    w_mm, h_mm = (long_mm, short_mm) if top >= left else (short_mm, long_mm)
    world = np.array([[0, 0], [w_mm, 0], [w_mm, h_mm], [0, h_mm]], dtype=np.float32)

    H = cv2.getPerspectiveTransform(corners.astype(np.float32), world)
    H_inv = np.linalg.inv(H)

    cal = Calibration(
        reference=ref_name,
        H=H,
        H_inv=H_inv,
        fit_rms_mm=0.0,
        corners_px=corners,
        sheet_mm=world.astype(np.float64),
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    outline_mm = cal.image_to_world(contour.reshape(-1, 2))
    d = _distance_to_rectangle_outline(outline_mm, w_mm, h_mm)
    cal.fit_rms_mm = float(np.sqrt(np.mean(d ** 2)))
    return cal
