"""The tutor's hybrid search at scale (Task 51, T-11): a question over the demo's 16 materials is answered in under 5 ms
and over 10 000 sections in under 60 ms (the median of several questions, so a busy machine's single pause is not the
measure); the course filter holds at that scale too."""
import statistics
import time
from pathlib import Path

import pytest

from zeka.legacy import engine

pytestmark = pytest.mark.slow

MATERIALS = sorted((Path(__file__).resolve().parents[2] / "content" / "materials").glob("*.md"))
QUESTIONS = ["Om qanunu nədir?", "Paralel birləşmədə ekvivalent müqavimət necə tapılır?", "What is Ohm's law?",
             "Что такое производная сложной функции?", "Kondensatorun tutumu necə hesablanır?", "Futbol çempionatını kim qazandı?",
             "Sürtünmə qüvvəsi nədən asılıdır?", "for dövrü necə işləyir?", "Как найти предел функции?", "Miqyas nədir?"]


def _index(copies: int) -> engine.BM25:
    ix, n = engine.BM25(), 0
    for c in range(copies):
        for course, f in enumerate(MATERIALS):
            for p in engine.chunk_doc(f.read_text(encoding="utf-8")):
                n += 1
                ix.add(n, p["text"], {"course_id": c * 100 + course % 6, "material_id": (c, f.name), "material": f.name,
                                      "heading": p["heading"], "section": p["section"], "text": p["text"]}, p["heading"])
    return ix


def _median_ms(ix, course_id) -> float:
    engine.lexicon()
    times = []
    for _ in range(5):
        for q in QUESTIONS:
            t = time.perf_counter()
            hits = engine.retrieve(ix, q, 4, where=lambda m: m["course_id"] == course_id)
            times.append((time.perf_counter() - t) * 1000)
            assert all(h["course_id"] == course_id for h in hits)
    return statistics.median(times)


def test_the_demo_materials_are_searched_in_under_5_ms():
    ix = _index(1)
    assert len(ix.docs) < 200
    assert _median_ms(ix, 0) < 5


def test_ten_thousand_sections_are_searched_in_under_60_ms():
    ix = _index(107)
    assert len(ix.docs) >= 10_000
    assert _median_ms(ix, 0) < 60
