"""Presentation-only analytics on immutable AnalysisRun snapshots.

No database writes or algorithm recalculation: historical reports use exactly the
values stored when the teacher first created the analysis.
"""
from __future__ import annotations

from math import isfinite


def _number(value, default=0.0):
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return default
    return result if isfinite(result) else default


def criterion_percent(value, criterion):
    """Comparable presentation score, 0..100; reverse cost direction.

    This is NOT a decision score: all endpoints are taken from saved criterion
    bounds; the original TOPSIS/VIKOR results are not changed.
    """
    lower = _number(criterion.get("minimum", 0))
    upper = _number(criterion.get("maximum", 100), 100)
    if upper <= lower:
        return 0.0
    ratio = (_number(value) - lower) / (upper - lower)
    if criterion.get("direction") == "cost":
        ratio = 1 - ratio
    return round(max(0.0, min(100.0, ratio * 100)), 2)


def analytics_context(source, result):
    """Generate labels, datasets and rank deltas for the HTML charts and PDF."""
    criteria = list(source.get("criteria", []))
    students = list(result.get("students", []))
    labels = [c.get("name", f"Критерій {i + 1}") for i, c in enumerate(criteria)]
    colors = ["#2256b5", "#0f9d87", "#b16b30", "#8257bc", "#c34c74", "#3d7a90",
              "#b0a23b", "#5f6b7a"]
    radar = []
    comparison = []
    for index, student in enumerate(students):
        scores = student.get("scores", [])
        values = [criterion_percent(scores[i] if i < len(scores) else None, criterion)
                  for i, criterion in enumerate(criteria)]
        radar.append({
            "name": str(student.get("name", f"Студент {index + 1}")),
            "values": values,
            "color": colors[index % len(colors)],
            "visible": index < 3,
        })
        top = _number(student.get("topsis"))
        q = _number(student.get("vikor_q"))
        top_rank = int(student.get("topsis_rank", 0))
        v_rank = int(student.get("vikor_rank", 0))
        comparison.append({
            "name": str(student.get("name", "")),
            "index": index,
            "topsis": round(top, 6),
            "vikor_q": round(q, 6),
            "topsis_percent": round(max(0, min(100, top * 100)), 2),
            "vikor_score_percent": round(max(0, min(100, (1 - q) * 100)), 2),
            "topsis_rank": top_rank,
            "vikor_rank": v_rank,
            "rank_gap": v_rank - top_rank,
        })
    ordering = sorted(comparison, key=lambda row: (row["topsis_rank"], -row["topsis"], row["name"]))
    top_student = ordering[0]["name"] if ordering else "—"
    agreement = sum(item["rank_gap"] == 0 for item in comparison)
    return {
        "labels": labels,
        "radar": radar,
        "comparison": comparison,
        "ordered": ordering,
        "top_student": top_student,
        "same_rank_count": agreement,
        "agreement_total": len(comparison),
        "has_radar": len(criteria) >= 3,
        "criterion_count": len(criteria),
        "student_count": len(students),
        "warning": "Нормовані значення на радарі показують положення у заданих межах шкали, а не рейтингові бали TOPSIS/VIKOR.",
    }
