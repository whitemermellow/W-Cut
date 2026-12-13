"""Apply the four approved cues to a prepared 13.5-second B10 edit."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import poptext as pop

# start, end, style, theme, lead, word groups
CUES = [
    (3.50, 5.13, 1, "Ocean", "พาวเวอร์แบงก์", ["hoco.", " B10"]),
    (5.20, 7.75, 2, "Berry", "ด้านหลังมี", ["ร่อง", "เก็บ", "สาย"]),
    (7.85, 10.65, 1, "Matcha", "ไฟบอกระดับแบต", ["ทีละ", " 25%"]),
    (10.73, 13.50, 2, "Honey", "ความจุรุ่น B10", ["20,000", " mAh"]),
]


def build(cues):
    sections = []
    last_end = 0
    for start, end, style, theme, lead, words in cues:
        if start < last_end:
            raise ValueError("Sort cues by start time and remove overlaps")
        block = pop.compose(style, lead, words, start, end, False, theme)
        if not sections:
            sections.append(block.split("Dialogue:", 1)[0].rstrip())
        sections.extend(
            line for line in block.splitlines() if line.startswith("Dialogue:")
        )
        last_end = end
    if not sections:
        raise ValueError("Provide at least one cue")
    return "\n".join(sections) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 3 or Path(sys.argv[2]).suffix.lower() != ".mp4":
        raise SystemExit("Usage: python b10_cues.py input.mp4 output.mp4")
    pop.render(sys.argv[1], sys.argv[2], build(CUES))
