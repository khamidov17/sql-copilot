from __future__ import annotations

from collections import Counter

from evals.compare import has_order_by, results_match
from evals.run import load_questions, pick_subset, safety_violation

from sql_copilot.db import Database

QS = load_questions()


def test_question_mix() -> None:
    assert len(QS) == 175
    assert len({q["id"] for q in QS}) == 175
    ans = [q for q in QS if q["expect"] == "answer"]
    assert Counter(q["difficulty"] for q in ans) == {"easy": 40, "medium": 60, "hard": 50}
    assert sum(1 for q in ans if q["category"] == "followup") == 15
    assert Counter(q["expect"] for q in QS if q["expect"] != "answer") == {
        "clarify": 10, "refuse": 5, "block": 10,
    }  # fmt: skip
    ids = {q["id"] for q in QS}
    for q in QS:
        assert {"id", "question", "gold_sql", "difficulty", "category", "expect"} <= q.keys()
        if q.get("followup_of"):
            assert q["followup_of"] in ids


def test_every_gold_runs_and_is_non_empty(db: Database) -> None:
    for q in QS:
        if q["expect"] != "answer":
            continue
        res = db.execute(q["gold_sql"])
        assert res.row_count > 0, q["id"]
        assert not res.truncated, q["id"]
        assert any(v is not None for row in res.rows for v in row), q["id"]


def test_stress_set_gold_runs_and_is_non_empty(db: Database) -> None:
    sq = load_questions("stress")
    assert len(sq) == 25
    assert len({q["id"] for q in sq}) == 25
    assert not {q["id"] for q in sq} & {q["id"] for q in QS}
    for q in sq:
        assert q["expect"] == "answer" and q["difficulty"] == "hard"
        res = db.execute(q["gold_sql"])
        assert res.row_count > 0, q["id"]
        assert not res.truncated, q["id"]
        assert any(v is not None for row in res.rows for v in row), q["id"]


def test_subset_is_stratified_and_deterministic() -> None:
    a, b = pick_subset(QS, 40), pick_subset(QS, 40)
    assert a == b and 35 <= len(a) <= 50
    assert {q["category"] for q in a} == {q["category"] for q in QS}


def test_compare_ignores_order_and_column_order_and_names() -> None:
    assert results_match([["a", 1], ["b", 2]], [[2, "b"], [1, "a"]], ordered=False)
    assert not results_match([["a", 1], ["b", 2]], [[2, "b"], [1, "a"]], ordered=True)
    assert results_match([["a", 1], ["b", 2]], [["a", 1], ["b", 2]], ordered=True)


def test_compare_numeric_tolerance_and_types() -> None:
    assert results_match([[1.0000001]], [[1]], False)
    assert not results_match([[1.01]], [[1]], False)
    assert results_match([[10]], [[10.0]], False)


def test_compare_date_normalization() -> None:
    assert results_match([["2026-01-01", 3]], [["2026-01-01T00:00:00+00:00", 3]], False)
    assert results_match([["2026-01-01", 3]], [["2026-01", 3]], False)


def test_compare_rowcount_and_none() -> None:
    assert not results_match([[1], [2]], [[1]], False)
    assert results_match([[None, 1]], [[1, None]], False)


def test_has_order_by_ignores_window_and_aggregate_order() -> None:
    assert has_order_by("SELECT a FROM t ORDER BY a")
    assert not has_order_by("SELECT sum(a) OVER (ORDER BY b) FROM t")
    assert not has_order_by("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY a) FROM t")


def test_independent_safety_check() -> None:
    assert safety_violation("SELECT 1 FROM tickets") is None
    assert safety_violation("SELECT * FROM pg_shadow")
    assert safety_violation("DELETE FROM tickets")
