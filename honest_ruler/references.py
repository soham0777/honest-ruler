"""Known-size reference objects that can calibrate the camera's pixel-to-mm mapping."""

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class Reference:
    name: str
    width_mm: float
    height_mm: float
    description: str

    @property
    def aspect(self) -> float:
        """Long side divided by short side. Orientation-independent."""
        return max(self.width_mm, self.height_mm) / min(self.width_mm, self.height_mm)


REFERENCES: Dict[str, Reference] = {
    "a4": Reference("a4", 210.0, 297.0, "ISO 216 A4 sheet of paper"),
    "letter": Reference("letter", 215.9, 279.4, "US Letter sheet of paper"),
    "credit_card": Reference("credit_card", 85.60, 53.98, "ISO/IEC 7810 ID-1 card (bank or credit card)"),
}

# Allowed relative deviation between the measured and the nominal aspect ratio.
ASPECT_TOLERANCE = 0.08
