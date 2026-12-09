# Contributing to HonestRuler

Thanks for being here. The most useful contributions right now are **real-hardware measurements**.

## Ways to help

1. **Measure something real.** Run `python -m honest_ruler measure` on a photo of known objects,
   and open an issue with the photo, the true size, and the JSON report. This is how the
   uncertainty constants get checked.
2. **Break it.** Odd lighting, glossy mats, curved paper, phones as cameras. Attach the photo.
3. **Add a reference.** Add an entry to `honest_ruler/references.py` with its true size and
   a test in `tests/test_calibration.py`.

## Development

```powershell
pip install -r requirements.txt
python -m pytest tests -q
```

Before opening a pull request:

- All tests pass.
- New logic has a test. A branch, a loop, or a formula is "new logic".
- Any change to a constant in `measure.py` is explained in `docs/METHOD.md`, with evidence.
- Keep changes small. Prefer deleting code to adding it.

## Style

- Type hints on public functions.
- Paths are relative to the project, not hard-coded.
- Labels drawn with OpenCV must be ASCII (`+-`, not `±`).
