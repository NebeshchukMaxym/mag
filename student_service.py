"""Student-facing read models. Filter strictly by user-linked student ID."""
from collections import defaultdict
from .student_logic import own_analysis_row, normalized_progress
from .models import Assessment, AnalysisRun


def build_student_context(student):
    # Each assessment can be edited by a teacher: show the current stored values,
    # not an invented immutable grading history. Separate assessments form the timeline.
    assessments = list(Assessment.objects.filter(
        student_id=student.pk, student__group__created_by_id=student.group.created_by_id,
        status=Assessment.COMPLETE
    ).select_related("profile").prefetch_related("values__criterion").order_by("created_at", "pk"))
    assessments_display = []
    profile_histories = defaultdict(list)
    for item in assessments:
        lines = []
        for score in sorted(item.values.all(), key=lambda v: (v.criterion.order, v.criterion_id)):
            criterion = score.criterion
            if criterion.profile_id != item.profile_id:
                continue
            actual = float(score.value)
            target = None if criterion.target is None else float(criterion.target)
            reached = None if target is None else (actual >= target if criterion.direction == "benefit" else actual <= target)
            unit = criterion.unit
            lines.append({"criterion": criterion.name, "unit": unit, "value": actual,
                          "target": target, "reached": reached})
            low, high = float(criterion.minimum), float(criterion.maximum)
            if high > low:
                scaled = normalized_progress(actual, low, high, criterion.direction)
                profile_histories[(item.profile_id, criterion.pk, criterion.name)].append({
                    "when": item.created_at.strftime("%d.%m.%Y"),
                    "value": actual, "score": scaled})
        assessments_display.append({"id": item.pk, "date": item.created_at,
                                    "profile": f"{item.profile.name} (версія {item.profile.version})",
                                    "scores": lines})
    # Preserve the original saved analysis snapshot. Never show data for other students.
    runs = AnalysisRun.objects.filter(group_id=student.group_id,
        created_by_id=student.group.created_by_id).select_related("profile").order_by("-created_at", "-pk")
    results = []
    for run in runs:
        own_row = own_analysis_row(run.result_snapshot, student.pk)
        if own_row is None:
            continue  # Don't fall back to name matching; name equality is not identity.
        results.append({
            "pk": run.pk, "date": run.created_at,
            "profile": run.source_snapshot.get("profile_name", run.profile.name),
            "version": run.source_snapshot.get("profile_version", run.profile.version),
            "topsis": own_row.get("topsis"), "vikor_q": own_row.get("vikor_q"),
            "competency_score": own_row.get("competency_score"),
            "topsis_rank": own_row.get("topsis_rank"), "vikor_rank": own_row.get("vikor_rank"),
            "recommendations": own_row.get("recommendations", []),
            "target_summary": own_row.get("target_summary", {}),
        })
    trends = []
    for (_profile_id, _criterion_id, name), points in profile_histories.items():
        if len(points) >= 2:
            trends.append({"name": name, "points": points})
    return {"student": student, "assessment_history": list(reversed(assessments_display)),
            "analysis_history": results, "recent_analysis": results[0] if results else None,
            "trends": trends[:8] }
