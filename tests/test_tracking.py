from honest_ruler import build_scene, calibrate, measure_objects
from honest_ruler.tracking import Tracker

CARD = (300.0, 190.0, 85.6, 53.98, 20.0)


def _measurements(objects):
    frame, _ = build_scene(objects, reference="a4")
    cal = calibrate(frame, reference="a4")
    return measure_objects(frame, cal)


def test_same_object_keeps_its_id_and_becomes_stable():
    tracker = Tracker(window=15)
    state = None
    for _ in range(6):
        pairs = tracker.update(_measurements([CARD]))
        assert len(pairs) == 1
        state = pairs[0][0].smoothed()
    assert pairs[0][0].track_id == 1
    assert state["samples"] == 6
    assert state["state"] == "STABLE"


def test_new_object_gets_new_id_and_old_one_expires():
    tracker = Tracker(window=15, max_missed=2)
    tracker.update(_measurements([CARD]))
    pairs = tracker.update(_measurements([(-60.0, 200.0, 85.6, 53.98, 0.0)]))
    assert pairs[0][0].track_id == 2
    tracker.update([])
    tracker.update([])
    assert list(tracker._tracks) == [2]  # still within the 2-frame grace period
    tracker.update([])
    assert tracker._tracks == {}  # third missed frame drops it


def test_live_overlay_shows_the_track_median_not_the_latest_frame():
    from dataclasses import replace

    from honest_ruler.cli import display_tracks

    tracker = Tracker(window=15)
    base = _measurements([CARD])[0]
    for length in (85.0, 86.0, 85.5, 85.6, 99.0):          # one wild frame at the end
        pairs = tracker.update([replace(base, length_mm=length)])
    shown, labels = display_tracks(pairs)
    assert shown[0].length_mm == 85.6                       # the median, not 99.0
    assert labels[0].startswith("1 ")
