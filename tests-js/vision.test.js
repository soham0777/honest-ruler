// Run with: node tests-js/vision.test.js
// Loads docs/vision.js into a sandbox (it has no dependencies) and checks the kernels.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const src = fs.readFileSync(path.join(__dirname, "..", "docs", "vision.js"), "utf8");
const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(src + "\nthis.Vision = Vision;", sandbox);
const V = sandbox.Vision;

let passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok   ${name}`); }
  catch (e) { console.log(`  FAIL ${name}\n       ${e.message}`); process.exitCode = 1; }
}
const close = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg || ""} ${a} != ${b} (tol ${tol})`);

test("homography maps the four source points onto the destination points", () => {
  const src4 = [[0, 0], [100, 0], [100, 50], [0, 50]];
  const dst4 = [[12, 9], [240, 20], [220, 180], [5, 160]];
  const Hm = V.homography(src4, dst4);
  src4.forEach(([x, y], i) => {
    const [X, Y] = V.mapPt(Hm, x, y);
    close(X, dst4[i][0], 1e-6); close(Y, dst4[i][1], 1e-6);
  });
});

test("inverse homography round-trips points", () => {
  const Hm = V.homography([[0, 0], [10, 0], [10, 10], [0, 10]], [[3, 4], [30, 2], [28, 33], [1, 29]]);
  const Hi = V.inv3(Hm);
  const [X, Y] = V.mapPt(Hi, ...V.mapPt(Hm, 6.5, 2.25));
  close(X, 6.5, 1e-9); close(Y, 2.25, 1e-9);
});

test("convex hull of a square with interior points is the four corners", () => {
  const pts = [[0, 0], [10, 0], [10, 10], [0, 10], [5, 5], [3, 7], [0, 5]];
  const hull = V.convexHull(pts);
  assert.strictEqual(hull.length, 4);
  assert.strictEqual(V.polyArea(hull), 100);
});

test("simplifyToN recovers the four corners of a quadrilateral with dense edges", () => {
  const edge = (a, b, n) => Array.from({ length: n }, (_, i) => [a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]);
  const corners = [[0, 0], [200, 4], [204, 140], [-2, 136]];
  const dense = [...edge(corners[0], corners[1], 80), ...edge(corners[1], corners[2], 80), ...edge(corners[2], corners[3], 80), ...edge(corners[3], corners[0], 80)];
  const q = V.simplifyToN(V.convexHull(dense), 4);
  assert.ok(q, "should find exactly four vertices");
  for (const c of corners) {
    const near = q.some((p) => Math.hypot(p[0] - c[0], p[1] - c[1]) < 1.5);
    assert.ok(near, `missing corner ${c}`);
  }
});

test("refineQuad pulls a rough quad onto the true corners", () => {
  const truth = [[50, 40], [250, 46], [256, 180], [44, 172]];
  const edge = (a, b, n) => Array.from({ length: n }, (_, i) => [a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n]);
  const boundary = [];
  for (let i = 0; i < 4; i++) boundary.push(...edge(truth[i], truth[(i + 1) % 4], 120));
  const rough = truth.map(([x, y]) => [x + 4, y - 4]); // off by about 6 px
  const q = V.refineQuad(boundary, rough);
  assert.ok(q, "should refine");
  truth.forEach((t, i) => close(Math.hypot(q[i][0] - t[0], q[i][1] - t[1]), 0, 0.5, `corner ${i}`));
});

test("connected components counts two separate blobs", () => {
  const w = 20, h = 10, bin = new Uint8Array(w * h);
  for (let y = 2; y < 6; y++) for (let x = 2; x < 6; x++) bin[y * w + x] = 1;   // 16 px
  for (let y = 2; y < 4; y++) for (let x = 12; x < 16; x++) bin[y * w + x] = 1; // 8 px
  const comps = V.components(bin, w, h).sort((a, b) => b.count - a.count);
  assert.deepEqual(comps.map((c) => c.count), [16, 8]);
});

test("threshold is strict, like cv.THRESH_BINARY", () => {
  const b = V.threshold(Uint8Array.from([44, 45, 46]), 45);
  assert.deepEqual(Array.from(b), [0, 0, 1]);
});

test("minAreaRect of an axis-aligned 30 x 10 rectangle has the right size", () => {
  const pts = [];
  for (let x = 0; x <= 30; x++) for (let y = 0; y <= 10; y++) pts.push([x, y]);
  const box = V.minAreaRect(pts);
  const e1 = Math.hypot(box[1][0] - box[0][0], box[1][1] - box[0][1]);
  const e2 = Math.hypot(box[2][0] - box[1][0], box[2][1] - box[1][1]);
  close(Math.max(e1, e2), 30, 1e-6); close(Math.min(e1, e2), 10, 1e-6);
});

test("point in polygon and distance to rectangle", () => {
  const sq = [[0, 0], [10, 0], [10, 10], [0, 10]];
  assert.ok(V.pointInPoly([5, 5], sq));
  assert.ok(!V.pointInPoly([15, 5], sq));
  close(V.distToRect(13, 5, 10, 10), 3, 1e-9);
  close(V.distToRect(5, 5, 10, 10), 0, 1e-9);
});

console.log(`\n${passed} passed${process.exitCode ? ", some failed" : ""}`);
