"""Command line interface: demo, measure a photo, or measure live from a webcam."""

import argparse
import json
import os
import sys
import time
from dataclasses import replace
from typing import Optional, Tuple

import cv2

from . import __version__
from .calibration import Calibration, calibrate
from .measure import measure_objects
from .render import draw
from .report import build_report, write_json
from .synthetic import build_scene
from .tracking import Tracker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))



def display_tracks(pairs):
    """What the live overlay shows: each track's median over its window (as the browser app does), not one noisy frame."""
    shown, labels = [], []
    for track, m in pairs:
        s = track.smoothed()
        shown.append(replace(m, length_mm=s["length_mm"], width_mm=s["width_mm"], area_mm2=s["area_mm2"]))
        labels.append(f"{track.track_id} {s['state']}")
    return shown, labels

def _parse_roi(text: Optional[str]) -> Optional[Tuple[int, int, int, int]]:
    if not text:
        return None
    parts = [int(v) for v in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("ROI must be x,y,w,h")
    return tuple(parts)  # type: ignore[return-value]


def _print_table(measurements) -> None:
    print(f"{'#':>2}  {'length mm':>18}  {'width mm':>18}  {'area mm2':>10}  grade")
    for i, m in enumerate(measurements, 1):
        print(
            f"{i:>2}  {m.length_mm:8.2f} +- {m.length_unc_mm:5.2f}  "
            f"{m.width_mm:8.2f} +- {m.width_unc_mm:5.2f}  {m.area_mm2:10.1f}  {m.grade}"
        )


def cmd_demo(args) -> int:
    out_dir = args.out or os.path.join(ROOT, "demo_output")
    objects = [
        (310.0, 60.0, 150.0, 80.0, 0.0),   # 150 x 80 mm test rectangle
        (300.0, 190.0, 85.6, 53.98, 20.0),  # card-sized object, rotated 20 degrees
    ]
    frame, truth = build_scene(objects, reference="a4", noise_sigma=2.0)
    cal = calibrate(frame, reference="a4")
    if cal is None:
        print("[ERROR] Demo calibration failed.")
        return 1
    measurements = measure_objects(frame, cal)
    print(f"Calibrated against {cal.reference}, outline fit RMS {cal.fit_rms_mm:.3f} mm\n")
    _print_table(measurements)
    print("\nGround truth:")
    for t in truth:
        print(f"  object {t['id']}: {t['length_mm']:.2f} x {t['width_mm']:.2f} mm")

    os.makedirs(out_dir, exist_ok=True)
    cv2.imwrite(os.path.join(out_dir, "demo_annotated.png"), draw(frame, measurements, cal))
    write_json(os.path.join(out_dir, "demo_report.json"), build_report(measurements, cal, source="synthetic demo"))
    print(f"\nWrote {out_dir}")
    return 0


def cmd_measure(args) -> int:
    frame = cv2.imread(args.image)
    if frame is None:
        print(f"[ERROR] Cannot read image: {args.image}")
        return 1
    refs = ["a4", "letter", "credit_card"] if args.reference == "auto" else [args.reference]
    cal = calibrate(frame, reference=args.reference, roi=args.roi, references=refs)
    if cal is None:
        print("[ERROR] No reference sheet found. Put an A4, Letter or credit card in view with good contrast.")
        return 1
    measurements = measure_objects(frame, cal, roi=args.roi)
    print(f"Calibrated against {cal.reference}, outline fit RMS {cal.fit_rms_mm:.3f} mm\n")
    _print_table(measurements)
    if args.json:
        write_json(args.json, build_report(measurements, cal, source=args.image))
        print(f"\nReport: {args.json}")
    if args.annotate:
        cv2.imwrite(args.annotate, draw(frame, measurements, cal, roi=args.roi))
        print(f"Annotated image: {args.annotate}")
    return 0


def cmd_live(args) -> int:
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"[ERROR] Cannot open camera {args.camera}")
        return 1
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    tracker = Tracker(window=args.window)
    cal: Optional[Calibration] = None
    win = "HonestRuler"
    print("[c] calibrate  [s] save report  [r] reset  [q] quit")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            if cal is None:
                cal = calibrate(frame, reference=args.reference, roi=args.roi,
                                references=["a4", "letter", "credit_card"] if args.reference == "auto" else [args.reference])
            pairs = []
            measurements = []
            if cal is not None:
                measurements = measure_objects(frame, cal, roi=args.roi)
                pairs = tracker.update(measurements)

            shown, labels = display_tracks(pairs)
            canvas = draw(frame, shown, cal, roi=args.roi, labels=labels)
            status = "calibrated" if cal else "place reference sheet and press [c]"
            cv2.putText(canvas, f"HonestRuler {__version__} | {status}", (10, 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.imshow(win, canvas)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q") or key == 27:
                break
            if key == ord("c"):
                cal = calibrate(frame, reference=args.reference, roi=args.roi,
                                references=["a4", "letter", "credit_card"] if args.reference == "auto" else [args.reference]) or cal
                tracker.reset()
            if key == ord("r"):
                cal = None
                tracker.reset()
            if key == ord("s") and pairs:
                path = os.path.join(ROOT, "demo_output", f"live_{int(time.time())}.json")
                write_json(path, build_report([m for _, m in pairs], cal, source="live"))
                print(f"[saved] {path}")
    finally:
        cap.release()
        cv2.destroyAllWindows()
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="honest_ruler", description="A ruler that tells you how wrong it might be.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("demo", help="Render a synthetic scene with known ground truth and measure it")
    d.add_argument("--out", help="Output folder")
    d.set_defaults(func=cmd_demo)

    m = sub.add_parser("measure", help="Measure objects in a photo")
    m.add_argument("image")
    m.add_argument("--reference", default="auto", choices=["auto", "a4", "letter", "credit_card"])
    m.add_argument("--roi", type=_parse_roi, help="Optional x,y,w,h measurement zone")
    m.add_argument("--json", help="Write a JSON report here")
    m.add_argument("--annotate", help="Write an annotated image here")
    m.set_defaults(func=cmd_measure)

    lv = sub.add_parser("live", help="Measure live from a webcam")
    lv.add_argument("--camera", type=int, default=0)
    lv.add_argument("--reference", default="auto", choices=["auto", "a4", "letter", "credit_card"])
    lv.add_argument("--roi", type=_parse_roi)
    lv.add_argument("--window", type=int, default=15, help="Median window in frames")
    lv.set_defaults(func=cmd_live)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
