"""JSON reports that carry their own provenance, so a number can always be traced to its calibration."""

import json
import os
from datetime import datetime, timezone
from typing import Iterable, Optional

from . import __version__
from .calibration import Calibration
from .measure import Measurement


def build_report(measurements: Iterable[Measurement], cal: Optional[Calibration], source: str = "") -> dict:
    items = list(measurements)
    return {
        "tool": "HonestRuler",
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": source,
        "calibration": (
            {
                "reference": cal.reference,
                "fit_rms_mm": round(cal.fit_rms_mm, 3),
                "calibrated_at": cal.created_at,
            }
            if cal is not None
            else None
        ),
        "count": len(items),
        "measurements": [m.to_dict() for m in items],
    }


def write_json(path: str, report: dict) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return path
