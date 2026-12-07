"""Stage 5: reproducible sensitivity experiments on immutable analysis snapshots.

Does not import Django or write to the database.  All simulations use the same
stored assessments and criterion directions as the original saved analysis.
"""
from __future__ import annotations

import math
from .decision_methods import DecisionError, topsis, vikor


def _finite(value, label):
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise DecisionError(f"{label}: введіть число.") from exc
    if not math.isfinite(number):
        raise DecisionError(f"{label}: число має бути скінченним.")
    return number


def prepare_snapshot(source, result):
    """Obtain only frozen values; ensure the saved source and result refer to same rows."""
    criteria = source.get("criteria", [])
    students = source.get("students", [])
    originals = result.get("students", [])
    weights = [w.get("value") for w in result.get("weights", [])]
    n = len(criteria)
    if not 2 <= n <= 10 or len(students) < 2 or len(originals) != len(students):
        raise DecisionError("У збереженому аналізі недостатньо студентів або критеріїв.")
    if len(weights) != n:
        raise DecisionError("У знімку аналізу відсутні ваги для частини критеріїв.")
    scores = [row.get("scores", []) for row in students]
    directions = [criterion.get("direction") for criterion in criteria]
    # This check also validates rows, directions and weights.
    topsis(scores, weights, directions)
    for i, (student, original) in enumerate(zip(students, originals)):
        if student.get("name") != original.get("name"):
            raise DecisionError(f"Невідповідність порядку студентів у знімку, рядок {i+1}.")
    normalized = normalize_weights(weights, n)
    original_v = _finite(source.get("v", result.get("vikor", {}).get("v", 0.5)), "v")
    if not 0 <= original_v <= 1:
        raise DecisionError("Некоректний параметр VIKOR у знімку.")
    return {
        "criteria": criteria,
        "students": students,
        "originals": originals,
        "scores": scores,
        "directions": directions,
        "weights": normalized,
        "v": original_v,
    }


def normalize_weights(weights, n):
    if len(weights) != n:
        raise DecisionError("Кількість ваг не відповідає кількості критеріїв.")
    weights = [_finite(value, f"Вага {i+1}") for i, value in enumerate(weights)]
    if any(value < 0 for value in weights):
        raise DecisionError("Ваги не можуть бути від’ємними.")
    total = sum(weights)
    if total <= 0:
        raise DecisionError("Сума ваг має бути більшою за нуль.")
    return [v / total for v in weights]


def scenario(prepared, weights, v):
    """Return actual method outputs and rank deltas versus the saved AHP baseline."""
    weights = normalize_weights(weights, len(prepared["criteria"]))
    v = _finite(v, "v")
    if not 0 <= v <= 1:
        raise DecisionError("VIKOR v повинен бути в межах 0–1.")
    top = topsis(prepared["scores"], weights, prepared["directions"])
    vik = vikor(prepared["scores"], weights, prepared["directions"], v=v)
    rows = []
    for i, student in enumerate(prepared["students"]):
        original = prepared["originals"][i]
        saved_top_rank = int(original["topsis_rank"])
        saved_vik_rank = int(original["vikor_rank"])
        rows.append({
            "name": str(student["name"]),
            "topsis": round(top.scores[i], 8),
            "topsis_rank": top.ranks[i],
            "saved_topsis_rank": saved_top_rank,
            "topsis_delta": top.ranks[i] - saved_top_rank,
            "vikor_q": round(vik.q[i], 8),
            "vikor_s": round(vik.s[i], 8),
            "vikor_r": round(vik.r[i], 8),
            "vikor_rank": vik.ranks[i],
            "saved_vikor_rank": saved_vik_rank,
            "vikor_delta": vik.ranks[i] - saved_vik_rank,
        })
    return {
        "weights": weights,
        "v": v,
        "rows": rows,
        "top_leaders": [row["name"] for row in rows if row["topsis_rank"] == 1],
        "vikor_leaders": [row["name"] for row in rows if row["vikor_rank"] == 1],
        "compromise": [rows[i]["name"] for i in vik.compromise_indices],
        "advantage": vik.acceptable_advantage,
        "stability": vik.acceptable_stability,
        "changed_topsis": sum(row["topsis_delta"] != 0 for row in rows),
        "changed_vikor": sum(row["vikor_delta"] != 0 for row in rows),
        "methods_agree": sum(row["topsis_rank"] == row["vikor_rank"] for row in rows),
        "warnings": top.warnings + vik.warnings,
    }


def reweight_one(weights, criterion_index, target_share):
    """Vary selected weight while preserving proportions of all others."""
    n = len(weights)
    if not 0 <= criterion_index < n:
        raise DecisionError("Оберіть наявний критерій.")
    target_share = _finite(target_share, "Частка критерію")
    if not 0 <= target_share <= 1:
        raise DecisionError("Частка критерію має бути від 0 до 1.")
    weights = normalize_weights(weights, n)
    others = sum(weights[i] for i in range(n) if i != criterion_index)
    result = [0.0] * n
    result[criterion_index] = target_share
    for i in range(n):
        if i != criterion_index:
            result[i] = (1 - target_share) * (weights[i] / others if others > 0 else 1 / (n - 1))
    return result


def sweep(prepared, base_weights, criterion_index=0, v=0.5):
    """21 grid points at 5%-intervals; transitions are grid approximations, not exact boundaries."""
    base_weights = normalize_weights(base_weights, len(prepared["criteria"]))
    if not 0 <= criterion_index < len(base_weights):
        raise DecisionError("Невідомий критерій для аналізу чутливості.")
    original_top = {row["name"] for row in prepared["originals"] if row["topsis_rank"] == 1}
    original_vik = {row["name"] for row in prepared["originals"] if row["vikor_rank"] == 1}
    points = []
    for percentage in range(0, 101, 5):
        w = reweight_one(base_weights, criterion_index, percentage / 100)
        simulated = scenario(prepared, w, v)
        points.append({
            "percent": percentage,
            "weights": [round(x, 8) for x in w],
            "topsis_ranks": [row["topsis_rank"] for row in simulated["rows"]],
            "vikor_ranks": [row["vikor_rank"] for row in simulated["rows"]],
            "top_leaders": simulated["top_leaders"],
            "vikor_leaders": simulated["vikor_leaders"],
            "top_changed": set(simulated["top_leaders"]) != original_top,
            "vik_changed": set(simulated["vikor_leaders"]) != original_vik,
            "agreement": simulated["methods_agree"],
        })
    def transition_points(field):
        changes = []
        for a, b in zip(points, points[1:]):
            if set(a[field]) != set(b[field]):
                changes.append(f"між {a['percent']}% і {b['percent']}%")
        return changes
    return {
        "criterion_index": criterion_index,
        "criterion_name": prepared["criteria"][criterion_index]["name"],
        "points": points,
        "top_changed_count": sum(row["top_changed"] for row in points),
        "vik_changed_count": sum(row["vik_changed"] for row in points),
        "topsis_transitions": transition_points("top_leaders"),
        "vikor_transitions": transition_points("vikor_leaders"),
        "samples": [p for p in points if p["percent"] in (0, 25, 50, 75, 100)],
        "names": [str(s["name"]) for s in prepared["students"]],
        "total": len(points),
    }


def read_scenario_input(values, baseline, *, expect_scenario=True):
    """Safely parse a QueryDict-like mapping, percentages, criterion index, v."""
    n = len(baseline["criteria"])
    index_value = values.get("criterion", "0")
    try:
        idx = int(index_value)
    except (TypeError, ValueError) as exc:
        raise DecisionError("Оберіть критерій зі списку.") from exc
    if not 0 <= idx < n:
        raise DecisionError("Оберіть критерій зі списку.")
    v = _finite(str(values.get("v", baseline["v"])).replace(",", "."), "v")
    if not 0 <= v <= 1:
        raise DecisionError("Параметр VIKOR v має бути від 0 до 1.")
    if expect_scenario:
        percent_values = [
            _finite(str(values.get(f"w_{i}", "")).replace(",", "."), f"Вага {i+1}")
            for i in range(n)
        ]
        if any(not 0 <= w <= 100 for w in percent_values):
            raise DecisionError("Кожна вага повинна бути від 0% до 100%.")
        if abs(sum(percent_values) - 100.0) > 0.015:
            raise DecisionError("Сума ваг повинна дорівнювати 100% (допуск 0,015%).")
        weights = normalize_weights(percent_values, n)
    else:
        weights = baseline["weights"]
    return weights, v, idx
