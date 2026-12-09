import numpy as np

from honest_ruler import build_scene, calibrate, find_reference_sheet
from honest_ruler.calibration import order_corners


def test_order_corners_gives_tl_tr_br_bl():
    shuffled = np.array([[10, 10], [0, 0], [0, 10], [10, 0]], dtype=np.float64)
    out = order_corners(shuffled)
    assert out.tolist() == [[0, 0], [10, 0], [10, 10], [0, 10]]


def test_calibrates_a4_from_synthetic_scene():
    frame, _ = build_scene([], reference="a4")
    cal = calibrate(frame, reference="a4")
    assert cal is not None
    assert cal.reference == "a4"
    assert cal.fit_rms_mm < 1.0


def test_auto_picks_a4_not_letter():
    # A4 has aspect 1.414, Letter 1.294. The 8 % tolerance must separate them.
    frame, _ = build_scene([], reference="a4")
    found = find_reference_sheet(frame, ("a4", "letter", "credit_card"))
    assert found is not None
    assert found[0] == "a4"


def test_no_sheet_returns_none():
    blank = np.full((720, 1280, 3), 25, dtype=np.uint8)
    assert calibrate(blank, reference="auto") is None


def test_calibration_round_trips_through_dict():
    from honest_ruler.calibration import Calibration

    frame, _ = build_scene([], reference="a4")
    cal = calibrate(frame, reference="a4")
    restored = Calibration.from_dict(cal.to_dict())
    pt = np.array([[600.0, 350.0]])
    assert np.allclose(restored.image_to_world(pt), cal.image_to_world(pt))
