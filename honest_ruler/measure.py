"""
Object segmentation and measurement with a per-measurement uncertainty and a grade.

Uncertainty model (documented in docs/METHOD.md):
  s        = sqrt(area_mm2 / area_px)                       local mm per pixel of this object
  d        = distance (mm) from the object centre to the reference sheet
  u_rand   = sqrt(fit_rms_mm^2 + (EDGE_PX * s)^2)           calibration fit + pixel quantisation
  u_sys    = SYSTEMATIC_PX * s                              edge bias seen on synthetic scenes
  u_extrap = EXTRAP_PER_MM * d                              error grows away from the reference
  u_len = u_wid = sqrt(u_rand^2 + u_sys^2 + u_extrap^2)
  u_area  = perimeter_mm * u_len
Grade: A if the worse relative uncertainty is <= 1%, B if <= 3%, otherwise C.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import cv2
import numpy as np

from .calibration import Calibration
from .roi import crop

Roi = Optional[Tuple[int, int, int, int]]
EDGE_PX = 0.5          # pixel quantisation of the object's edge
SYSTEMATIC_PX = 1.5    # observed edge bias on synthetic scenes; to be re-measured on real hardware
EXTRAP_PER_MM = 0.02   # 2 % per 100 mm of distance from the reference sheet (empirical)


@dataclass
class Measurement:
    length_mm: float
    width_mm: float
    area_mm2: float
    angle_deg: float
    center_mm: Tuple[float, float]
    center_px: Tuple[float, float]
    box_px: np.ndarray
    length_unc_mm: float
    width_unc_mm: float
    area_unc_mm2: float
    grade: str
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "length_mm": round(self.length_mm, 2),
            "width_mm": round(self.width_mm, 2),
            "area_mm2": round(self.area_mm2, 1),
            "angle_deg": round(self.angle_deg, 1),
            "center_mm": [round(self.center_mm[0], 2), round(self.center_mm[1], 2)],
            "center_px": [round(self.center_px[0], 1), round(self.center_px[1], 1)],
            "uncertainty": {
                "length_mm": round(self.length_unc_mm, 2),
                "width_mm": round(self.width_unc_mm, 2),
                "area_mm2": round(self.area_unc_mm2, 1),
            },
            "grade": self.grade,
        }


def _grade(rel: float) -> str:
    if rel <= 0.01:
        return "A"
    if rel <= 0.03:
        return "B"
    return "C"


def _touches_border(cnt: np.ndarray, w: int, h: int, margin: int) -> bool:
    pts = cnt.reshape(-1, 2)
    return bool(
        pts[:, 0].min() <= margin
        or pts[:, 1].min() <= margin
        or pts[:, 0].max() >= w - margin
        or pts[:, 1].max() >= h - margin
    )


def _segment(frame: np.ndarray, roi: Roi, threshold: int, blur: int, morph: int):
    sub, ox, oy = crop(frame, roi)
    gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY) if sub.ndim == 3 else sub
    k = blur if blur % 2 == 1 else blur + 1
    g = cv2.GaussianBlur(gray, (k, k), 0)
    _, mask = cv2.threshold(g, threshold, 255, cv2.THRESH_BINARY)
    if morph > 1:
        ker = cv2.getStructuringElement(cv2.MORPH_RECT, (morph, morph))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, ker)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, ker)
    return mask, ox, oy, gray.shape[1], gray.shape[0]


def measure_one(cnt_px: np.ndarray, cal: Calibration) -> Measurement:
    """Measures one contour given in full-frame pixel coordinates."""
    px_area = max(cv2.contourArea(cnt_px), 1e-9)
    pts_mm = cal.image_to_world(cnt_px.reshape(-1, 2)).astype(np.float32)

    area_mm2 = abs(float(cv2.contourArea(pts_mm.reshape(-1, 1, 2))))
    rect = cv2.minAreaRect(pts_mm)
    box_mm = cv2.boxPoints(rect)
    e1, e2 = box_mm[1] - box_mm[0], box_mm[2] - box_mm[1]
    l1, l2 = float(np.linalg.norm(e1)), float(np.linalg.norm(e2))
    length, width = max(l1, l2), min(l1, l2)
    major = e1 if l1 >= l2 else e2
    angle = float(np.degrees(np.arctan2(major[1], major[0])) % 180.0)
    perimeter_mm = 2.0 * (length + width)

    s = float(np.sqrt(area_mm2 / px_area))
    # Signed distance: positive inside the sheet, negative outside. Only the outside part counts.
    inside = cv2.pointPolygonTest(cal.sheet_mm.astype(np.float32).reshape(-1, 1, 2), rect[0], True)
    d_mm = max(0.0, -float(inside))
    u_rand = float(np.sqrt(cal.fit_rms_mm ** 2 + (EDGE_PX * s) ** 2))
    u_edge = float(np.sqrt(u_rand ** 2 + (SYSTEMATIC_PX * s) ** 2 + (EXTRAP_PER_MM * d_mm) ** 2))
    u_area = perimeter_mm * u_edge

    rel = max(u_edge / max(length, 1e-9), u_edge / max(width, 1e-9))

    M = cv2.moments(cnt_px)
    cx_px = M["m10"] / M["m00"] if M["m00"] else float(cnt_px[:, 0, 0].mean())
    cy_px = M["m01"] / M["m00"] if M["m00"] else float(cnt_px[:, 0, 1].mean())

    return Measurement(
        length_mm=length,
        width_mm=width,
        area_mm2=area_mm2,
        angle_deg=angle,
        center_mm=(float(rect[0][0]), float(rect[0][1])),
        center_px=(float(cx_px), float(cy_px)),
        box_px=cal.world_to_image(box_mm),
        length_unc_mm=u_edge,
        width_unc_mm=u_edge,
        area_unc_mm2=u_area,
        grade=_grade(rel),
        extra={"mm_per_px": s, "distance_to_reference_mm": d_mm},
    )


def measure_objects(
    frame: np.ndarray,
    cal: Calibration,
    roi: Roi = None,
    threshold: int = 45,
    blur: int = 5,
    morph: int = 3,
    min_area_mm2: float = 100.0,
    max_area_ratio: float = 0.90,
    border_px: int = 10,
    max_objects: int = 5,
) -> List[Measurement]:
    """Finds dark-background objects inside the ROI and measures each one."""
    mask, ox, oy, rw, rh = _segment(frame, roi, threshold, blur, morph)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # The reference sheet itself is bright, so it is segmented too. Drop it by location.
    sheet = cal.corners_px.astype(np.float32).reshape(-1, 1, 2)

    results: List[Measurement] = []
    for c in contours:
        px_area = cv2.contourArea(c)
        if px_area < 4 or px_area > max_area_ratio * rw * rh:
            continue
        if _touches_border(c, rw, rh, border_px):
            continue
        cg = c.copy()
        cg[:, :, 0] += ox
        cg[:, :, 1] += oy
        M = cv2.moments(cg)
        if M["m00"] and cv2.pointPolygonTest(sheet, (M["m10"] / M["m00"], M["m01"] / M["m00"]), False) >= 0:
            continue
        m = measure_one(cg, cal)
        if m.area_mm2 < min_area_mm2:
            continue
        results.append(m)

    results.sort(key=lambda m: m.area_mm2, reverse=True)
    return results[:max_objects]
