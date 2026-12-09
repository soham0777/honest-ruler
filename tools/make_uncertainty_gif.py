"""Animate how HonestRuler's error bar grows as an object moves away from the reference sheet.

Uses the package's own constants and grade thresholds, read from honest_ruler/measure.py. The object (160 x 100 mm, about a paperback),
the scale (0.5 mm per pixel) and the sheet's outline-fit error (0.3 mm) are example values.

Run:  python tools/make_uncertainty_gif.py   -> docs/assets/uncertainty.gif
"""
import os

import numpy as np

import ast
import re

# Read the constants and grade thresholds from honest_ruler/measure.py without importing it (no OpenCV needed)
_SRC = open(os.path.join(os.path.dirname(__file__), "..", "honest_ruler", "measure.py"), encoding="utf-8").read()
_CONST = {n: ast.literal_eval(re.search(rf"^{n} = ([0-9.]+)", _SRC, re.M).group(1)) for n in ("EDGE_PX", "SYSTEMATIC_PX", "EXTRAP_PER_MM")}
EDGE_PX, SYSTEMATIC_PX, EXTRAP_PER_MM = _CONST["EDGE_PX"], _CONST["SYSTEMATIC_PX"], _CONST["EXTRAP_PER_MM"]
_A, _B = (float(x) for x in re.findall(r"if rel <= ([0-9.]+):", _SRC)[:2])


def _grade(rel):
    """Mirror of measure._grade(): thresholds read from the source above."""
    return "A" if rel <= _A else "B" if rel <= _B else "C"

LENGTH, WIDTH = 160.0, 100.0
S_MM_PER_PX = 0.5
FIT_RMS_MM = 0.3
A4 = (210.0, 297.0)


def uncertainty(d_mm):
    """Same formula as measure_one()."""
    u_rand = np.sqrt(FIT_RMS_MM ** 2 + (EDGE_PX * S_MM_PER_PX) ** 2)
    u = np.sqrt(u_rand ** 2 + (SYSTEMATIC_PX * S_MM_PER_PX) ** 2 + (EXTRAP_PER_MM * d_mm) ** 2)
    rel = max(u / LENGTH, u / WIDTH)
    return float(u), _grade(rel)


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter
    from matplotlib.patches import Rectangle

    d_all = np.linspace(0, 300, 200)
    u_all = np.array([uncertainty(d)[0] for d in d_all])
    colors = {"A": "#7bd389", "B": "#ffd166", "C": "#ff6b6b"}

    plt.style.use("dark_background")
    fig = plt.figure(figsize=(9, 4.2), dpi=80)
    ax = fig.add_axes([0.03, 0.12, 0.5, 0.78]); ax.set_xlim(-20, 700); ax.set_ylim(-20, 330); ax.set_aspect("equal"); ax.axis("off")
    ax.add_patch(Rectangle((0, 0), *A4, fc="#f5f5f5", ec="#cfd8dc")); ax.text(A4[0] / 2, A4[1] / 2, "A4\nreference", ha="center", va="center", color="#333333", fontsize=10)
    obj = Rectangle((0, 0), LENGTH, WIDTH, fc="#00d4ff")
    halo = Rectangle((0, 0), LENGTH, WIDTH, fill=False, ec="#ffd166", lw=2, ls="--")
    ax.add_patch(obj); ax.add_patch(halo)
    label = ax.text(0, 0, "", fontsize=10, fontweight="bold")
    ax2 = fig.add_axes([0.62, 0.2, 0.35, 0.65]); ax2.plot(d_all, u_all, color="#888888", lw=1)
    for lim, g in ((0.01 * WIDTH, "A ≤ 1 %"), (0.03 * WIDTH, "B ≤ 3 %")):
        ax2.axhline(lim, color="#555555", ls=":", lw=1); ax2.text(5, lim + 0.08, g, fontsize=7, color="#aaaaaa")
    ax2.set_xlabel("distance from the sheet (mm)", fontsize=8); ax2.set_ylabel("± uncertainty (mm)", fontsize=8); ax2.tick_params(labelsize=7)
    ax2.set_title("error bar = √(fit² + pixel² + bias² + (2 %·d)²)", fontsize=8)
    dot, = ax2.plot([], [], "o", ms=8)
    fig.text(0.01, 0.01, "honest_ruler.measure formula and grades; object size, scale and fit error are example values.", fontsize=7, color="#aaaaaa")

    def frame(i):
        d = d_all[i]
        u, g = uncertainty(d)
        x0 = A4[0] + 10 + d - (10 if d < 10 else 0)
        y0 = 40
        k = 4.0  # draw the ± band enlarged so it is visible at this scale
        obj.set_xy((x0, y0)); obj.set_facecolor(colors[g])
        halo.set_xy((x0 - k * u, y0 - k * u)); halo.set_width(LENGTH + 2 * k * u); halo.set_height(WIDTH + 2 * k * u)
        label.set_position((x0, y0 + WIDTH + 12 + k * u)); label.set_text(f"{LENGTH:.0f} ± {u:.1f} mm   grade {g}"); label.set_color(colors[g])
        dot.set_data([d], [u]); dot.set_color(colors[g])
        return obj, halo, label, dot

    frames = list(range(0, len(d_all), 2)) + [len(d_all) - 1] * 10
    anim = FuncAnimation(fig, frame, frames=frames, blit=False)
    out = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "docs", "assets", "uncertainty.gif"))
    anim.save(out, writer=PillowWriter(fps=15))
    print("wrote", out)


if __name__ == "__main__":
    grades = [uncertainty(d)[1] for d in (0, 300)]
    assert grades[0] < grades[1], grades  # the grade must get worse with distance
    main()
