# HonestRuler

### A ruler that tells you how wrong it might be.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

![The pipeline on a real scene: sheet found, two objects measured with error bars](docs/assets/pipeline.gif)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/tests-14%20passing-brightgreen.svg)](tests/)

Point any webcam at a dark mat, drop a sheet of A4, Letter or a bank card into the frame,
and HonestRuler reads the length, width, area and angle of the objects around it, in millimetres.
Every number comes with **its own error bar and a grade**, so you know how far to trust it.

![Annotated demo: two objects measured against an A4 sheet](docs/assets/demo_annotated.png)

> Most measuring apps give you a number and stay quiet about how good it is.
> HonestRuler gives you the number, the uncertainty, and a grade (A / B / C).

---

## Try it in your browser

**Live demo:** `https://soham0777.github.io/honest-ruler/` *(enabled after you push, see the setup note below)*

Open the page, press **Run demo**, and watch HonestRuler find an A4 sheet and measure two objects, with
the known answers shown for comparison. Then try **My webcam** or **Upload a photo**.

The browser version has **no dependencies**. Its vision kernels are plain JavaScript in
[`docs/vision.js`](docs/vision.js), so there is nothing to download and nothing to install.
Frames never leave your device.

Run it locally:

```powershell
cd docs
python -m http.server 8000
# then open http://localhost:8000
```

---

## Why this one is different

| | Typical A4 tutorial | Phone "reference object" apps | ArUco-marker projects | **HonestRuler** |
| --- | :---: | :---: | :---: | :---: |
| Works with a webcam | ✅ | ❌ (phone camera) | ✅ | ✅ |
| Reference you probably already own | A4 | coin, card, paper | printed marker | **A4, Letter or bank card, auto-detected** |
| Per-measurement uncertainty (±mm) | ❌ | ❌ | ❌ | **✅** |
| Error grows with distance from reference, shown in the bar | ❌ | ❌ | ❌ | **✅** |
| Several objects tracked over time | ⚠️ | ❌ | ⚠️ | **✅ (nearest-centre tracking)** |
| Machine-readable report with its calibration attached | ❌ | ❌ | ❌ | **✅ (JSON provenance)** |
| Runs offline on a photo, no camera needed | ⚠️ | ❌ | ⚠️ | **✅ (`measure` and `demo`)** |
| Open source | ✅ | ❌ | ✅ | **✅ MIT** |

*Comparison is based on the public descriptions of these projects and apps. I did not run each one.
The point of the table is the uncertainty column, not any single feature.*

---

## Quick start

```powershell
git clone https://github.com/soham0777/honest-ruler.git
cd honest-ruler
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**1. See it work with no hardware:**

```powershell
python -m honest_ruler demo
```

**2. Measure a photo:**

```powershell
python -m honest_ruler measure my_photo.jpg --json report.json --annotate annotated.png
```

**3. Measure live from a webcam:**

```powershell
python -m honest_ruler live --camera 0
```

Keys: `c` calibrate on the visible sheet · `s` save a JSON report · `r` reset · `q` quit.

---

## How to use it (30 seconds)

1. Put a dark, matte mat under the camera. Keep the camera roughly overhead.
2. Lay a sheet of **A4, US Letter, or a bank card** flat on the mat, fully in view.
3. Press `c`. HonestRuler finds the sheet, works out the scale, and tells you the outline fit.
4. Put your objects on the mat, **as close to the sheet as you can**. Read the numbers.

Objects touching the reference sheet can merge with it and get skipped or mis-measured. Leave a small gap.

---

## The idea: honest measurements

A measurement without an error bar is a guess dressed up as a fact. HonestRuler carries three
sources of uncertainty into every number it reports:

- **Calibration fit:** how far the reference sheet's outline sits from a perfect rectangle.
- **Pixel reality:** an edge can only be placed to within about one pixel, and each pixel is
  a fraction of a millimetre (roughly 0.5 mm per pixel at the synthetic test distance).
- **Distance from the reference:** the further an object sits from the sheet, the less the
  homography can be trusted. The bar grows by about 2 % per 100 mm.

The result is a grade:

| Grade | Meaning |
| :---: | --- |
| **A** | Worst relative uncertainty ≤ 1 % |
| **B** | Worst relative uncertainty ≤ 3 % |
| **C** | Worse than 3 %. Treat with caution or re-measure closer to the reference |

Full derivation: [docs/METHOD.md](docs/METHOD.md).

---

## Honest limits

- **Flat objects only.** HonestRuler measures the footprint on the mat plane. Height needs depth sensing.
- **Accuracy is verified on synthetic scenes only.** The synthetic test scene has ground truth,
  so it is the only place where error can be checked exactly. The uncertainty constants
  (`SYSTEMATIC_PX`, `EXTRAP_PER_MM`) are first estimates. They must be re-measured on your camera.
- **The live webcam loop is not yet verified on hardware.** The Python `live` command and the
  browser camera mode have not been tested with a physical camera in this release. See the roadmap.
- **The browser version is simpler than the Python one.** It uses hull-based areas and a line-fit
  corner refinement, and it is validated against the same synthetic scene (see the demo numbers).
- **Bright objects on a bright sheet, or objects touching the sheet, are missed.**

---

## Project layout

```text
honest-ruler/
├── honest_ruler/
│   ├── calibration.py   reference detection, homography, outline fit
│   ├── measure.py       segmentation, measurement, uncertainty and grades
│   ├── tracking.py      nearest-centre tracking and median smoothing
│   ├── references.py    A4, Letter, bank card: known sizes and aspect ratios
│   ├── synthetic.py     exact-ground-truth scene generator
│   ├── render.py        overlay drawing
│   ├── report.py        JSON reports with calibration provenance
│   └── cli.py           demo | measure | live
├── docs/                browser app (index.html, app.js, vision.js, style.css), served by GitHub Pages
├── tests/               14 Python tests: calibration, measurement, tracking, CLI
├── tests-js/            9 JavaScript tests for the browser vision kernels
├── docs/METHOD.md       the maths behind the error bars
├── examples/sample_report.json
└── requirements.txt
```

---

## Roadmap

- [ ] Hardware validation: re-measure `SYSTEMATIC_PX` and `EXTRAP_PER_MM` with a real webcam and real parts
- [ ] Coin reference (circular detection, US quarter 24.26 mm)
- [ ] Edge-bias correction, so the systematic term can be removed rather than just reported
- [x] Browser version: zero-dependency, runs in the page, camera and photo modes
- [ ] CSV export and a PDF measurement sheet

Ideas and results from your own hardware are very welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Testing

```powershell
python -m pytest tests -q          # Python: 14 tests
node tests-js/vision.test.js       # JavaScript: 9 tests for the browser kernels
```

## Publishing the demo (GitHub Pages)

1. Push this repository to GitHub.
2. In the repository, go to **Settings → Pages**.
3. Set **Source** to *Deploy from a branch*, **Branch** to `main`, and **Folder** to `/docs`.
4. The site appears at `https://soham0777.github.io/honest-ruler/` after a minute or two.

## License

MIT. See [LICENSE](LICENSE).
