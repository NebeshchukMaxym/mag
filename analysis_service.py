"""Read completed assessments; create traceable, reproducible analysis snapshots."""
from __future__ import annotations

from .decision_methods import DecisionError, ahp_priority, topsis, vikor
from .competency_index import competency_indices
from .models import Assessment
from .recommendations import make_recommendations


def load_students(group, profile):
    """Return latest *complete* assessment per student with all required scores."""
    criteria = list(profile.criteria.order_by("order", "pk"))
    ids = {item.pk for item in criteria}
    completed = (
        Assessment.objects.filter(student__group=group, student__is_archived=False, profile=profile,
                                  created_by=group.created_by, status=Assessment.COMPLETE)
        .select_related("student")
        .prefetch_related("values")
        .order_by("student_id", "-updated_at", "-pk")
    )
    seen = set()
    students = []
    for assessment in completed:
        if assessment.student_id in seen:
            continue
        score_map = {item.criterion_id: float(item.value) for item in assessment.values.all()}
        if ids != score_map.keys():
            # A newer incorrectly marked "completed" entry must not hide an older valid one.
            continue
        seen.add(assessment.student_id)
        students.append({"id": assessment.student_id,
                         "name": assessment.student.display_name,
                         "assessment_id": assessment.pk,
                         "scores": [score_map[criterion.pk] for criterion in criteria]})
    students.sort(key=lambda item: (item["name"].casefold(), item["id"]))
    return criteria, students


def calculate_snapshot(group, profile, criteria, students, pairwise_matrix, v):
    """Compute all methods on the same alternatives and store raw input too."""
    if not 2 <= len(criteria) <= 10:
        raise DecisionError("Оберіть профіль із 2–10 критеріями.")
    if len(students) < 2:
        raise DecisionError("Для розрахунку потрібні оцінки щонайменше двох студентів.")
    a = ahp_priority(pairwise_matrix)
    raw = [item["scores"] for item in students]
    directions = [criterion.direction for criterion in criteria]
    t = topsis(raw, a.weights, directions)
    k = vikor(raw, a.weights, directions, float(v))
    indices = competency_indices(
        raw, a.weights, directions, [(float(c.minimum), float(c.maximum)) for c in criteria]
    )
    names = [item["name"] for item in students]
    outcomes = []
    for i, student in enumerate(students):
        recommendation_result = make_recommendations(criteria, student["scores"], a.weights)
        recommendations = recommendation_result["items"]
        outcomes.append({"student_id": student["id"], "name": names[i],
                         "assessment_id": student["assessment_id"],
                         "scores": student["scores"],
                         "competency_score": round(indices[i], 2),
                         "topsis": round(t.scores[i], 8), "topsis_rank": t.ranks[i],
                         "topsis_percent": round(t.scores[i] * 100, 2),
                         "vikor_s": round(k.s[i], 8), "vikor_r": round(k.r[i], 8),
                         "vikor_q": round(k.q[i], 8), "vikor_rank": k.ranks[i],
                         "vikor_percent": round((1 - k.q[i]) * 100, 2),
                         "is_compromise": i in k.compromise_indices,
                         "recommendations": recommendations,
                         "target_summary": recommendation_result["summary"]})
    warnings = list(t.warnings) + list(k.warnings)
    if not a.is_consistent:
        warnings.insert(0, f"AHP: CR = {a.cr:.4f} перевищує 0,10. Перегляньте експертні порівняння; результати попередні.")
    source = {
        "group_id": group.pk, "group_name": str(group),
        "profile_id": profile.pk, "profile_name": profile.name,
        "profile_version": profile.version,
        "criteria": [{"id": c.pk, "name": c.name, "unit": c.unit,
                      "minimum": float(c.minimum), "maximum": float(c.maximum),
                      "direction": c.direction, "target": float(c.target) if c.target is not None else None}
                     for c in criteria],
        "students": students,
        "pairwise_matrix": a.matrix,
        "v": float(v),
        "algorithm_version": "v3.1",
    }
    output = {
        "weights": [{"name": c.name, "value": round(a.weights[j], 8),
                     "percent": round(a.weights[j] * 100, 2)} for j, c in enumerate(criteria)],
        "ahp": {"lambda_max": round(a.lambda_max, 8), "ci": round(a.ci, 8),
                "cr": round(a.cr, 8), "is_consistent": a.is_consistent},
        "vikor": {"v": float(v), "acceptable_advantage": k.acceptable_advantage,
                  "acceptable_stability": k.acceptable_stability,
                  "compromise_names": [names[i] for i in k.compromise_indices]},
        "students": outcomes,
        "warnings": warnings,
    }
    return source, output
