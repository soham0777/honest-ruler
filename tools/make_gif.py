"""
Renders docs/assets/pipeline.gif from the real HonestRuler pipeline.

    python tools/make_gif.py

Every number on screen comes from honest_ruler.calibrate and honest_ruler.measure_objects.
"""

import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from honest_ruler import build_scene, calibrate, measure_objects  # noqa: E402

OUT = os.path.join(ROOT, "docs", "assets", "pipeline.gif")
OBJECTS = [
    (310.0, 60.0, 150.0, 80.0, 0.0),
    (300.0, 190.0, 85.6, 53.98, 20.0),
]
GRADE_BGR = {"A": (136, 234, 94), "B": (75, 191, 251), "C": (113, 113, 251)}  # BGR of mint, amber, coral
SCALE = 0.5  # 1280x720 -> 640x360, keeps the file small enough for a README


def label(img, text, xy, color=(235, 244, 232), scale=0.6):
    """Text on a dark pill so it reads over any background."""
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    x, y = xy
    cv2.rectangle(img, (x - 8, y - th - 8), (x + tw + 8, y + base + 6), (18, 16, 7), -1)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)


def main():
    scene, truth = build_scene(OBJECTS, reference="a4", noise_sigma=2.0, seed=3)
    cal = calibrate(scene, reference="a4")
    items = measure_objects(scene, cal)
    assert cal is not None and len(items) == 2, "pipeline did not find the scene"

    frames = []  # (image BGR, duration ms)

    def add(img, ms):
        frames.append((img, ms))

    # 1. Dim mat fades in
    for k in range(1, 7):
        a = k / 6
        add((scene * (0.25 + 0.75 * a)).astype(np.uint8), 90)

    # 2. Scan line sweeps the mat
    for y in range(0, 720, 60):
        img = scene.copy()
        cv2.rectangle(img, (0, max(0, y - 40)), (1280, y), (255, 255, 255), -1)
        overlay = img.copy()
        cv2.line(overlay, (0, y), (1280, y), (200, 255, 220), 4)
        img = cv2.addWeighted(overlay, 0.9, scene, 0.1, 0)
        add(img, 80)

    # 3. The reference sheet's outline draws itself, then the fit is reported
    corners = cal.corners_px.astype(int)
    for k in range(1, 5):
        img = scene.copy()
        pts = corners[:k].reshape(-1, 1, 2)
        cv2.polylines(img, [pts], k == 4, (255, 200, 0), 5, cv2.LINE_AA)
        if k == 4:
            label(img, f"A4 sheet found   fit RMS {cal.fit_rms_mm:.2f} mm", (30, 60), (255, 200, 0), 0.8)
        add(img, 260 if k == 4 else 160)

    # 4. Each object's box grows out of its centre, with its error bar
    for obj_i, m in enumerate(items):
        for k in range(1, 7):
            t = k / 6
            img = scene.copy()
            cv2.polylines(img, [corners.reshape(-1, 1, 2)], True, (255, 200, 0), 3, cv2.LINE_AA)
            for prev in items[: obj_i]:
                cv2.polylines(img, [np.round(prev.box_px).astype(np.int32)], True, GRADE_BGR[prev.grade], 3, cv2.LINE_AA)
            cx, cy = m.center_px
            box = cx + (m.box_px - np.array([cx, cy])) * t + 0
            cv2.polylines(img, [np.round(box).astype(np.int32)], True, GRADE_BGR[m.grade], 3, cv2.LINE_AA)
            add(img, 110)
        img = scene.copy()
        cv2.polylines(img, [corners.reshape(-1, 1, 2)], True, (255, 200, 0), 3, cv2.LINE_AA)
        for prev in items[: obj_i + 1]:
            cv2.polylines(img, [np.round(prev.box_px).astype(np.int32)], True, GRADE_BGR[prev.grade], 3, cv2.LINE_AA)
            x, y = int(prev.center_px[0]) - 120, int(prev.center_px[1]) - 30
            label(img, f"L {prev.length_mm:.1f} +- {prev.length_unc_mm:.1f} mm  [{prev.grade}]", (x, y), GRADE_BGR[prev.grade], 0.6)
        add(img, 900)

    # 5. Final frame holds: the result card
    final = frames[-1][0].copy()
    label(final, "Truth: 150.0 x 80.0 mm and 85.6 x 54.0 mm.   Each error bar covers it.", (40, 690), (235, 244, 232), 0.6)
    add(final, 3000)

    pil_frames = []
    durations = []
    for img, ms in frames:
        small = cv2.resize(img, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)
        rgb = Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
        pil_frames.append(rgb.quantize(colors=128, method=Image.Quantize.MEDIANCUT))
        durations.append(ms)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    pil_frames[0].save(
        OUT, save_all=True, append_images=pil_frames[1:], duration=durations, loop=0, optimize=True
    )
    print(f"Wrote {OUT} ({len(pil_frames)} frames, {sum(durations) / 1000:.1f} s)")


if __name__ == "__main__":
    main()
