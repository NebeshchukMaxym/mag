"""Stage 14: transparent, rule-based learning plans from stored analysis snapshots.

Never infer a diagnosis, identity or aptitude from a student's relative rank.
Recommendations are driven only by explicit configured thresholds and AHP weights.
"""
from types import SimpleNamespace
from .recommendations import make_recommendations


def learning_plans(source, result):
    if not isinstance(source, dict) or not isinstance(result, dict):
        raise ValueError("Некоректні дані аналізу.")
    criteria = source.get("criteria") or []
    students = source.get("students") or []
    outcomes = result.get("students") or []
    weights = result.get("weights") or []
    if not criteria or not isinstance(criteria, list) or len(weights) != len(criteria):
        raise ValueError("Не вистачає критеріїв або ваг у збереженому аналізі.")
    if not isinstance(students, list) or not isinstance(outcomes, list):
        raise ValueError("Не вистачає оцінок студентів.")
    try:
        criteria_obj = [SimpleNamespace(**{k: c[k] for k in
                        ("name", "unit", "target", "direction", "minimum", "maximum")})
                        for c in criteria]
        weights_raw = [float(w["value"]) for w in weights]
        if any(w < 0 for w in weights_raw) or sum(weights_raw) <= 0:
            raise ValueError("Некоректні ваги.")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Некоректні критерії або ваги у збереженому аналізі.") from exc
    output_map = {r.get("student_id"): r for r in outcomes if isinstance(r, dict)}
    result_rows = []
    for row in students:
        if not isinstance(row, dict):
            continue
        student_id = row.get("id")
        if student_id not in output_map:
            continue
        try:
            scores = row["scores"]
            recommendations = make_recommendations(criteria_obj, scores, weights_raw)
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise ValueError("Некоректні результати одного зі студентів.") from exc
        items = recommendations["items"]
        result_rows.append({
            "student_id": student_id,
            "name": str(row.get("name") or "Студент"),
            "summary": recommendations["summary"],
            "priority_items": items,
            "top_priority": items[0]["criterion"] if items else None,
            "index": output_map[student_id].get("competency_score"),
        })
    return result_rows
