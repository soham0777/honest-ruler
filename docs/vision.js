/* HonestRuler vision kernels: zero dependencies, plain typed arrays.
   Mirrors the Python pipeline: 5x5 blur, binary threshold, morphology, connected components,
   convex hull, quadrilateral fit, DLT homography, and minimum-area rectangle. */
const Vision = (() => {
  "use strict";

  function toGray(rgba, w, h) {
    const g = new Uint8Array(w * h);
    for (let i = 0, j = 0; i < g.length; i++, j += 4) {
      g[i] = (rgba[j] * 77 + rgba[j + 1] * 150 + rgba[j + 2] * 29) >> 8;
    }
    return g;
  }

  /* separable [1 4 6 4 1] / 16 kernel, edge-clamped */
  function blur5(src, w, h) {
    const tmp = new Float32Array(w * h), out = new Uint8Array(w * h);
    const k = [1, 4, 6, 4, 1];
    for (let y = 0; y < h; y++) {
      const row = y * w;
      for (let x = 0; x < w; x++) {
        let s = 0;
        for (let t = -2; t <= 2; t++) {
          const xx = x + t < 0 ? 0 : x + t >= w ? w - 1 : x + t;
          s += k[t + 2] * src[row + xx];
        }
        tmp[row + x] = s / 16;
      }
    }
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        let s = 0;
        for (let t = -2; t <= 2; t++) {
          const yy = y + t < 0 ? 0 : y + t >= h ? h - 1 : y + t;
          s += k[t + 2] * tmp[yy * w + x];
        }
        out[y * w + x] = Math.round(s / 16);
      }
    }
    return out;
  }

  /* value > t becomes 1, same as cv.THRESH_BINARY */
  function threshold(gray, t) {
    const b = new Uint8Array(gray.length);
    for (let i = 0; i < gray.length; i++) b[i] = gray[i] > t ? 1 : 0;
    return b;
  }

  /* (2r+1)x(2r+1) erode or dilate, separable */
  function morph(bin, w, h, r, dilate) {
    const tmp = new Uint8Array(w * h), out = new Uint8Array(w * h);
    const pick = dilate ? 1 : 0;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        let v = pick ? 0 : 1;
        for (let t = -r; t <= r; t++) {
          const xx = x + t; if (xx < 0 || xx >= w) { if (!pick) { v = 0; } continue; }
          const p = bin[y * w + xx];
          v = pick ? (v | p) : (v & p);
        }
        tmp[y * w + x] = v;
      }
    }
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        let v = pick ? 0 : 1;
        for (let t = -r; t <= r; t++) {
          const yy = y + t; if (yy < 0 || yy >= h) { if (!pick) { v = 0; } continue; }
          const p = tmp[yy * w + x];
          v = pick ? (v | p) : (v & p);
        }
        out[y * w + x] = v;
      }
    }
    return out;
  }
  const open = (b, w, h, r) => morph(morph(b, w, h, r, false), w, h, r, true);
  const close = (b, w, h, r) => morph(morph(b, w, h, r, true), w, h, r, false);

  /* 4-connected components. Returns pixel count, centroid, bounds and boundary pixels. */
  function components(bin, w, h) {
    const seen = new Uint8Array(w * h);
    const stack = new Int32Array(w * h);
    const comps = [];
    for (let start = 0; start < bin.length; start++) {
      if (!bin[start] || seen[start]) continue;
      let sp = 0, count = 0, sx = 0, sy = 0;
      let minx = w, maxx = -1, miny = h, maxy = -1;
      const boundary = [];
      stack[sp++] = start; seen[start] = 1;
      while (sp > 0) {
        const i = stack[--sp];
        const x = i % w, y = (i - x) / w;
        count++; sx += x; sy += y;
        if (x < minx) minx = x; if (x > maxx) maxx = x;
        if (y < miny) miny = y; if (y > maxy) maxy = y;
        let edge = x === 0 || y === 0 || x === w - 1 || y === h - 1;
        const nb = [i - 1, i + 1, i - w, i + w];
        for (let k = 0; k < 4; k++) {
          const j = nb[k];
          if (k === 0 && x === 0) continue;
          if (k === 1 && x === w - 1) continue;
          if (k === 2 && y === 0) continue;
          if (k === 3 && y === h - 1) continue;
          if (!bin[j]) { edge = true; continue; }
          if (!seen[j]) { seen[j] = 1; stack[sp++] = j; }
        }
        if (edge) boundary.push([x, y]);
      }
      comps.push({ count, cx: sx / count, cy: sy / count, minx, maxx, miny, maxy, boundary });
    }
    return comps;
  }

  function convexHull(points) {
    const p = points.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    if (p.length < 3) return p;
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const lower = [], upper = [];
    for (const q of p) { while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0) lower.pop(); lower.push(q); }
    for (let i = p.length - 1; i >= 0; i--) { const q = p[i]; while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0) upper.pop(); upper.push(q); }
    upper.pop(); lower.pop();
    return lower.concat(upper);
  }

  function polyArea(pts) {
    let a = 0;
    for (let i = 0; i < pts.length; i++) {
      const [x1, y1] = pts[i], [x2, y2] = pts[(i + 1) % pts.length];
      a += x1 * y2 - x2 * y1;
    }
    return Math.abs(a) / 2;
  }

  /* Douglas-Peucker on an open chain: keeps the points that deviate most from the chord. */
  function dpChain(pts, eps) {
    const keep = new Uint8Array(pts.length);
    keep[0] = 1; keep[pts.length - 1] = 1;
    const stack = [[0, pts.length - 1]];
    while (stack.length) {
      const [a, b] = stack.pop();
      if (b <= a + 1) continue;
      const [ax, ay] = pts[a], [bx, by] = pts[b];
      const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1e-9;
      let maxD = -1, idx = -1;
      for (let i = a + 1; i < b; i++) {
        const d = Math.abs((pts[i][0] - ax) * dy - (pts[i][1] - ay) * dx) / len;
        if (d > maxD) { maxD = d; idx = i; }
      }
      if (maxD > eps) { keep[idx] = 1; stack.push([a, idx], [idx, b]); }
    }
    const out = [];
    for (let i = 0; i < pts.length; i++) if (keep[i]) out.push(pts[i]);
    return out;
  }

  /* Closed-polygon Douglas-Peucker, anchored at the vertex farthest from the first one. */
  function dpClosed(poly, eps) {
    let far = 0, fd = -1;
    for (let i = 0; i < poly.length; i++) {
      const d = Math.hypot(poly[i][0] - poly[0][0], poly[i][1] - poly[0][1]);
      if (d > fd) { fd = d; far = i; }
    }
    const a = dpChain(poly.slice(0, far + 1), eps);
    const b = dpChain(poly.slice(far).concat([poly[0]]), eps);
    return a.concat(b.slice(1, -1));
  }

  /* Bisect the tolerance until the closed polygon has exactly n vertices. Returns null if it cannot. */
  function simplifyToN(poly, n) {
    let per = 0;
    for (let i = 0; i < poly.length; i++) {
      const [x1, y1] = poly[i], [x2, y2] = poly[(i + 1) % poly.length];
      per += Math.hypot(x2 - x1, y2 - y1);
    }
    let lo = 0, hi = per * 0.1, best = null;
    for (let it = 0; it < 40; it++) {
      const mid = (lo + hi) / 2;
      const s = dpClosed(poly, mid);
      if (s.length > n) lo = mid;
      else { hi = mid; if (s.length === n) best = s; }
    }
    return best;
  }

  function mapPt(M, x, y) {
    const w = M[6] * x + M[7] * y + M[8];
    return [(M[0] * x + M[1] * y + M[2]) / w, (M[3] * x + M[4] * y + M[5]) / w];
  }

  function inv3(m) {
    const [a, b, c, d, e, f, g, h, i] = m;
    const C11 = e * i - f * h, C12 = -(d * i - f * g), C13 = d * h - e * g;
    const C21 = -(b * i - c * h), C22 = a * i - c * g, C23 = -(a * h - b * g);
    const C31 = b * f - c * e, C32 = -(a * f - c * d), C33 = a * e - b * d;
    const det = a * C11 + b * C12 + c * C13;
    return [C11, C21, C31, C12, C22, C32, C13, C23, C33].map((v) => v / det);
  }

  /* Solve A x = b with partial pivoting. */
  function solve(A, b) {
    const n = b.length;
    const M = A.map((row, i) => row.concat([b[i]]));
    for (let c = 0; c < n; c++) {
      let piv = c;
      for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[piv][c])) piv = r;
      [M[c], M[piv]] = [M[piv], M[c]];
      for (let r = 0; r < n; r++) {
        if (r === c) continue;
        const f = M[r][c] / M[c][c];
        for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k];
      }
    }
    return M.map((row, i) => row[n] / row[i]);
  }

  /* Direct linear transform from four point pairs. Returns a row-major 3x3 with h33 = 1. */
  function homography(src4, dst4) {
    const A = [], b = [];
    for (let i = 0; i < 4; i++) {
      const [x, y] = src4[i], [X, Y] = dst4[i];
      A.push([x, y, 1, 0, 0, 0, -X * x, -X * y]); b.push(X);
      A.push([0, 0, 0, x, y, 1, -Y * x, -Y * y]); b.push(Y);
    }
    return solve(A, b).concat([1]);
  }

  /* Sub-pixel corners. For each side of a rough quad, fit a total-least-squares line to the boundary
     pixels near it: a wide band first, then a narrow band around the first fit. Neighbouring lines
     are intersected to give the corners. Returns null if a side has too few pixels. */
  function refineQuad(boundary, quad) {
    const cross = (ax, ay, bx, by) => ax * by - ay * bx;
    const fit = (point, dir, band, trim) => {
      // pixels within `band` of the line through `point` with direction `dir`, and inside the side
      const [px, py] = point, [ux, uy] = dir;
      let n = 0, mx = 0, my = 0;
      const pts = [];
      for (const p of boundary) {
        const along = (p[0] - px) * ux + (p[1] - py) * uy;
        const across = -(p[0] - px) * uy + (p[1] - py) * ux;
        if (Math.abs(across) > band || along < trim[0] || along > trim[1]) continue;
        pts.push(p); n++; mx += p[0]; my += p[1];
      }
      if (n < 10) return null;
      mx /= n; my /= n;
      let sxx = 0, sxy = 0, syy = 0;
      for (const [x, y] of pts) { const a = x - mx, b = y - my; sxx += a * a; sxy += a * b; syy += b * b; }
      const th = 0.5 * Math.atan2(2 * sxy, sxx - syy);
      let vx = Math.cos(th), vy = Math.sin(th);
      if (vx * dir[0] + vy * dir[1] < 0) { vx = -vx; vy = -vy; } // keep the side's own direction
      return { m: [mx, my], u: [vx, vy] };
    };
    const lines = [];
    for (let i = 0; i < 4; i++) {
      const a = quad[i], b = quad[(i + 1) % 4];
      const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const dir = [(b[0] - a[0]) / L, (b[1] - a[1]) / L];
      let line = fit(a, dir, 12, [0.15 * L, 0.85 * L]);
      if (!line) return null;
      // second pass: re-measure along the refined line, now with a narrow band
      const t0 = (a[0] - line.m[0]) * line.u[0] + (a[1] - line.m[1]) * line.u[1];
      const start = [line.m[0] + t0 * line.u[0], line.m[1] + t0 * line.u[1]]; // rough corner, projected onto the line
      const refined = fit(start, line.u, 2.5, [0.1 * L, 0.9 * L]);
      if (!refined) return null;
      lines.push(refined);
    }
    const out = [];
    for (let i = 0; i < 4; i++) {
      const L1 = lines[(i + 3) % 4], L2 = lines[i];
      const den = cross(L1.u[0], L1.u[1], L2.u[0], L2.u[1]);
      if (Math.abs(den) < 1e-9) return null;
      const t = cross(L2.m[0] - L1.m[0], L2.m[1] - L1.m[1], L2.u[0], L2.u[1]) / den;
      out.push([L1.m[0] + t * L1.u[0], L1.m[1] + t * L1.u[1]]);
    }
    return out;
  }

  /* Minimum-area rectangle via rotating calipers over hull edges. */
  function minAreaRect(points) {
    const hull = convexHull(points);
    let best = null;
    for (let i = 0; i < hull.length; i++) {
      const a = hull[i], b = hull[(i + 1) % hull.length];
      const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
      const c = Math.cos(ang), s = Math.sin(ang);
      let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
      for (const [x, y] of hull) {
        const rx = x * c + y * s, ry = -x * s + y * c;
        if (rx < x0) x0 = rx; if (rx > x1) x1 = rx;
        if (ry < y0) y0 = ry; if (ry > y1) y1 = ry;
      }
      const area = (x1 - x0) * (y1 - y0);
      if (!best || area < best.area) best = { area, c, s, x0, x1, y0, y1 };
    }
    const { c, s, x0, x1, y0, y1 } = best;
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map(([rx, ry]) => [rx * c - ry * s, rx * s + ry * c]);
  }

  function pointInPoly(pt, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < ((xj - xi) * (pt[1] - yi)) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }

  function distToRectOutline(p, w, h) {
    const segs = [[[0, 0], [w, 0]], [[w, 0], [w, h]], [[w, h], [0, h]], [[0, h], [0, 0]]];
    let best = Infinity;
    for (const [a, b] of segs) {
      const abx = b[0] - a[0], aby = b[1] - a[1];
      const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / (abx * abx + aby * aby)));
      best = Math.min(best, Math.hypot(p[0] - (a[0] + t * abx), p[1] - (a[1] + t * aby)));
    }
    return best;
  }

  function distToRect(x, y, w, h) {
    const dx = x < 0 ? -x : x > w ? x - w : 0;
    const dy = y < 0 ? -y : y > h ? y - h : 0;
    return Math.hypot(dx, dy);
  }

  return {
    toGray, blur5, threshold, open, close, components, convexHull, polyArea, simplifyToN, refineQuad,
    mapPt, inv3, homography, minAreaRect, pointInPoly, distToRectOutline, distToRect,
  };
})();
