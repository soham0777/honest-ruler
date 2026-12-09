"""
Tracks objects across frames by nearest centre, then median-smooths each track.
Stability is the relative spread of the recent lengths and widths.
"""

from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Tuple

import numpy as np

from .measure import Measurement


@dataclass
class Track:
    track_id: int
    center_px: Tuple[float, float]
    lengths: Deque[float]
    widths: Deque[float]
    areas: Deque[float]
    missed: int = 0
    last: Measurement = None

    def smoothed(self) -> dict:
        L = float(np.median(self.lengths))
        W = float(np.median(self.widths))
        A = float(np.median(self.areas))
        spread = max(
            (np.ptp(self.lengths) / L) if L else 1.0,
            (np.ptp(self.widths) / W) if W else 1.0,
        ) * 100.0
        n = len(self.lengths)
        stable = n >= 5 and spread <= 2.0
        return {
            "length_mm": round(L, 2),
            "width_mm": round(W, 2),
            "area_mm2": round(A, 1),
            "samples": n,
            "spread_pct": round(float(spread), 2),
            "state": "STABLE" if stable else ("DETECTING" if n < 5 else "SETTLING"),
        }


class Tracker:
    def __init__(self, window: int = 15, max_dist_px: float = 60.0, max_missed: int = 10):
        self.window = window
        self.max_dist_px = max_dist_px
        self.max_missed = max_missed
        self._tracks: Dict[int, Track] = {}
        self._next_id = 1

    def reset(self) -> None:
        self._tracks.clear()

    def update(self, measurements: List[Measurement]) -> List[Tuple[Track, Measurement]]:
        unmatched = set(self._tracks)
        pairs: List[Tuple[Track, Measurement]] = []

        for m in measurements:
            best_id, best_d = None, self.max_dist_px
            for tid in unmatched:
                t = self._tracks[tid]
                d = float(np.hypot(t.center_px[0] - m.center_px[0], t.center_px[1] - m.center_px[1]))
                if d < best_d:
                    best_id, best_d = tid, d

            if best_id is None:
                t = Track(
                    track_id=self._next_id,
                    center_px=m.center_px,
                    lengths=deque(maxlen=self.window),
                    widths=deque(maxlen=self.window),
                    areas=deque(maxlen=self.window),
                )
                self._tracks[self._next_id] = t
                self._next_id += 1
            else:
                t = self._tracks[best_id]
                unmatched.discard(best_id)

            t.center_px = m.center_px
            t.lengths.append(m.length_mm)
            t.widths.append(m.width_mm)
            t.areas.append(m.area_mm2)
            t.missed = 0
            t.last = m
            pairs.append((t, m))

        for tid in unmatched:
            self._tracks[tid].missed += 1
        for tid in [tid for tid, t in self._tracks.items() if t.missed > self.max_missed]:
            del self._tracks[tid]

        return pairs
