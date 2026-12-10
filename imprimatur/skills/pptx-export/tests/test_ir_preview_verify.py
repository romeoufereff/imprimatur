"""ir_preview.py --pptx, the PPTX export's one verify command — run from validate_all.sh
(pytest, no browser: every case here fails before a slide is rendered).

  no IR             a deck whose .pptx-ir holds nothing FAILs ("run html2pptx.py first")
                    instead of reporting a worst content-MAE of 0.0 as a pass.
  count             a .pptx with fewer slides than deck-state.json lists FAILs on count,
                    and the last line is FAIL with every reason.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
IR_PREVIEW = os.path.join(os.path.dirname(HERE), "scripts", "ir_preview.py")


def _pptx(path, n):
    from pptx import Presentation
    prs = Presentation()
    for _ in range(n):
        prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(path)
    return path


def _deck(tmp_path, n):
    deck = tmp_path / "deck"
    (deck / ".pptx-ir").mkdir(parents=True)
    json.dump({"slides": [{"n": i, "file": f"{i:02d}-s.html"} for i in range(1, n + 1)]},
              open(deck / "deck-state.json", "w"))
    return deck


def _run(*args):
    return subprocess.run([sys.executable, IR_PREVIEW] + [str(a) for a in args],
                          capture_output=True, text=True, timeout=120)


def test_no_ir_fails(tmp_path):
    deck = _deck(tmp_path, 2)
    p = _run("--deck-dir", deck, "--pptx", _pptx(tmp_path / "d.pptx", 2))
    assert p.returncode == 1
    assert "FAIL" in p.stdout.splitlines()
    assert "no IR with a readable source slide" in p.stdout


def test_slide_count_mismatch_fails(tmp_path):
    deck = _deck(tmp_path, 3)
    p = _run("--deck-dir", deck, "--pptx", _pptx(tmp_path / "d.pptx", 2))
    assert p.returncode == 1
    assert "count: the .pptx has 2 slide(s), the deck 3" in p.stdout
    assert "FAIL" in p.stdout.splitlines()
