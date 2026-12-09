# How HonestRuler works

This note is the maths and the decisions behind the code. Read it before changing
an uncertainty constant.

## 1. Reference detection

1. Threshold the ROI at 200 (bright sheet against a dark mat), then close small gaps.
2. Keep contours whose area is between 2 % and 90 % of the ROI.
3. Simplify each contour to four corners with `approxPolyDP`, and require convexity.
4. Compare the corners' aspect ratio with each known reference (A4 1.414, Letter 1.294,
   bank card 1.586). Accept a match within 8 %.

The 8 % tolerance is what separates A4 from Letter (a 9 % gap). The unit test
`test_auto_picks_a4_not_letter` guards that choice.

## 2. Homography

Four ordered corners in pixels map to the reference's millimetre rectangle with
`cv2.getPerspectiveTransform`. The longer pixel edge is matched to the longer
reference side. Matching the wrong way scales the whole plane wrong, which was a real
bug found during the build.

## 3. Outline fit

Every contour point of the sheet is mapped to millimetres and measured against the
perfect rectangle. The RMS of those distances is `fit_rms_mm`. It is a direct check on
the calibration, and it feeds the uncertainty budget below.

## 4. Measurement

For each object contour:

- Map its points to millimetres with the homography.
- Take the minimum-area rectangle in millimetres. Length is the longer side, width the shorter.
- Area is the shoelace area of the mapped contour.

## 5. Uncertainty budget

Let `s = sqrt(area_mm2 / area_px)` be the local millimetres per pixel of the object.
Let `d` be the distance in millimetres from the object's centre to the reference sheet.

| Term | Formula | Source |
| --- | --- | --- |
| Calibration fit | `fit_rms_mm` | Outline residual |
| Pixel quantisation | `0.5 · s` | Half a pixel per edge |
| Systematic edge bias | `1.5 · s` | Observed on synthetic scenes, to be re-measured |
| Extrapolation | `0.02 · d` | Empirical: 2 % per 100 mm from the reference |

Combined, per length and width:

```
u_rand = sqrt(fit_rms² + (0.5·s)²)
u      = sqrt(u_rand² + (1.5·s)² + (0.02·d)²)
```

Area uncertainty is `perimeter · u`. The grade uses the worse relative uncertainty:
A if ≤ 1 %, B if ≤ 3 %, otherwise C.

## 6. What was measured, and what was assumed

On the synthetic scene (noise-free and σ = 2 grey levels), the errors were:

| Object | Distance from sheet | Error (length) | Reported ±(length) | Covered? |
| --- | ---: | ---: | ---: | :---: |
| 85.6 × 54 card, near | 17 mm | +1.6 mm | ±1.46 | ✅ |
| 150 × 80 rect, far | ~100 mm | +2.6 mm | ±2.21 | ⚠️ 1.2 σ |
| 85.6 × 54 card, far | ~100 mm | +1.7 mm | ±2.00 | ✅ |

The far rectangle is outside one sigma. The unit test allows up to 1.5 σ and says so.
The systematic term is the first thing to re-measure on a real camera.

## 7. Browser version

The page in `docs/` uses the same uncertainty budget, with two differences in the vision code:

- The sheet's corners come from Douglas-Peucker simplification of the convex hull, then a
  two-pass line fit to the sheet's edge pixels, intersected for sub-pixel corners
  (`Vision.refineQuad`). This brought the synthetic outline RMS down from 2.3 mm to 0.15 mm.
- Object area is the hull area in millimetres, not the contour area.

Both versions are checked against the same synthetic scene. Results in the browser demo
: rectangle 150 × 80 mm measured as 152.2 mm long, card 85.6 mm measured as 87.2 mm.

## 8. Known limits

- The synthetic scene has perfect optics. Real lenses add distortion that the outline
  fit only partly captures.
- Objects touching the reference can merge with it and be skipped or mis-measured.
- A shadow darker than the threshold splits an object in two.
- Height is not measured. These are footprints on the mat plane.
