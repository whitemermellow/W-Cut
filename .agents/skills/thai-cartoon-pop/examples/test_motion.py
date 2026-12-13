from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from b10_cues import build, CUES
import poptext as p
import pytest
import re


@pytest.mark.parametrize("style", [1, 2])
def test_match(style):
    template = p.ASSETS / f"tight{style}.ass"
    a = p.compose(style, "ด้านหลังมี", ["ร่อง", "เก็บ", "สาย"], 0, 3, True)
    assert a.strip() == template.read_text(encoding="utf8").strip()


def test_other_words():
    a = p.compose(2, "จุดสังเกต", ["หัว", "ชาร์จ"], 1, 4, False)
    assert a.index("หัว") < a.index("ชาร์จ")
    assert "ร่อง" not in a
    assert "0:00:01.00" in a and "0:00:04.00" in a


def test_bad():
    with pytest.raises(ValueError):
        p.compose(1, "", ["{bad}"], 0, 2, False)


@pytest.mark.parametrize("style", [1, 2])
def test_themes(style):
    outputs = set()
    for idx, name in enumerate(
        ["Classic", "Sunset", "Ocean", "Matcha", "Berry", "Neon", "Honey"]
    ):
        args = (style, "ด้านหลังมี", ["ร่อง", "เก็บ", "สาย"], 0, 2, True)
        result = p.compose(*args, theme=name)
        assert result == p.compose(*args, theme=f"T{idx}")
        assert "ร่องเก็บสาย" in re.sub(r"\{.*?\}", "", result)
        outputs.add(result)
    assert len(outputs) == 7
    with pytest.raises(ValueError):
        p.compose(*args, theme="oops")


@pytest.mark.parametrize("s", [1, 2])
@pytest.mark.parametrize("theme", list(p.THEMES))
def test_moving(s, theme):
    words = ["ร่อง", "เก็บ", "สาย"]
    a = p.compose(s, "ด้านหลังมี", words, 0, 2.8, False, theme)
    front = 7 if s == 1 else 5
    tracks = {}
    for line in a.splitlines():
        if line.startswith(f"Dialogue: {front},"):
            t = line.split(",")[1]
            if "0:00:00.85" <= t < "0:00:02.60":
                tracks.setdefault(t, []).append(line)
    assert len(tracks) >= 45
    ys = []
    for lines in tracks.values():
        assert [line.split("}")[-1] for line in lines] == words
        ys.append(
            [float(re.search(r"\\pos\([\d.]+,([\d.]+)", line)[1]) for line in lines]
        )
    assert all(max(col) - min(col) > 25 for col in zip(*ys))
    assert len({round(y[0] - y[1]) for y in ys}) > 12
    assert r"\clip(" in a


def test_b10():
    ass = build(CUES)
    assert ass.count("[Events]") == 1
    assert "0:00:13.50" in ass
    with pytest.raises(ValueError):
        build(CUES[::-1])


def test_colors():
    for variants in p.THEMES.values():
        assert len(variants) == 2
        for row in variants:
            assert len(row.split()) == 5
            assert all(re.fullmatch("[a-fA-F0-9]{6}", v) for v in row.split())
