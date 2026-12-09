from honest_ruler import build_scene, calibrate, measure_objects

RECT = (310.0, 60.0, 150.0, 80.0, 0.0)
CARD = (300.0, 190.0, 85.6, 53.98, 20.0)


def _measure(objects):
    frame, truth = build_scene(objects, reference="a4")
    cal = calibrate(frame, reference="a4")
    assert cal is not None
    return measure_objects(frame, cal), truth


def test_two_objects_found_and_sized_within_their_uncertainty():
    ms, truth = _measure([RECT, CARD])
    assert len(ms) == 2
    # Largest first: the 150 x 80 rectangle, then the card.
    for m, t in zip(ms, truth):
        # Honest bar: the error must be within 1.5 sigma of the reported uncertainty.
        assert abs(m.length_mm - t["length_mm"]) <= 1.5 * m.length_unc_mm
        assert abs(m.width_mm - t["width_mm"]) <= 1.5 * m.width_unc_mm


def test_uncertainty_and_grade_are_reported():
    ms, _ = _measure([CARD])
    m = ms[0]
    assert m.length_unc_mm > 0
    assert m.width_unc_mm > 0
    assert m.area_unc_mm2 > 0
    assert m.grade in {"A", "B", "C"}
    d = m.to_dict()
    assert {"length_mm", "width_mm", "area_mm2", "angle_deg", "uncertainty", "grade"} <= d.keys()


def test_uncertainty_grows_with_distance_from_reference():
    near, _ = _measure([(-60.0, 200.0, 85.6, 53.98, 20.0)])
    far, _ = _measure([(300.0, 190.0, 85.6, 53.98, 20.0)])
    assert far[0].extra["distance_to_reference_mm"] > near[0].extra["distance_to_reference_mm"]
    assert far[0].length_unc_mm > near[0].length_unc_mm


def test_objects_below_minimum_area_are_dropped():
    ms, _ = _measure([(300.0, 190.0, 5.0, 5.0, 0.0)])
    assert ms == []
