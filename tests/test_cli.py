import json

from honest_ruler.cli import main


def test_demo_writes_annotated_image_and_report(tmp_path):
    assert main(["demo", "--out", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "demo_report.json").read_text(encoding="utf-8"))
    assert report["tool"] == "HonestRuler"
    assert report["calibration"]["reference"] == "a4"
    assert report["count"] == 2
    assert (tmp_path / "demo_annotated.png").exists()


def test_measure_photo_from_file(tmp_path):
    import cv2

    from honest_ruler import build_scene

    frame, _ = build_scene([(300.0, 190.0, 85.6, 53.98, 20.0)], reference="a4")
    photo = tmp_path / "photo.png"
    cv2.imwrite(str(photo), frame)
    report_path = tmp_path / "report.json"
    assert main(["measure", str(photo), "--json", str(report_path)]) == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["count"] == 1


def test_measure_missing_file_fails_cleanly(tmp_path):
    assert main(["measure", str(tmp_path / "nope.png")]) == 1
