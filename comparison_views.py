"""Teacher-only saved-run comparison; never recalculates or mutates assessments."""
import csv
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET
from .comparison_service import compare_snapshots
from .models import AnalysisRun
from .permissions import teacher_only


@teacher_only
@require_GET
def comparison_overview(request):
    analyses = (AnalysisRun.objects.filter(created_by=request.user)
                .select_related("group", "profile").order_by("-created_at", "-pk")[:100])
    return render(request, "assessment/comparison_overview.html", {"analyses": analyses})


@teacher_only
@require_GET
def analysis_comparison(request, pk):
    analysis = get_object_or_404(AnalysisRun.objects.select_related("group", "profile"),
                                 pk=pk, created_by=request.user)
    try:
        report = compare_snapshots(analysis.source_snapshot, analysis.result_snapshot)
    except ValueError as exc:
        report = None
        error = str(exc)
    else:
        error = None
    return render(request, "assessment/analysis_comparison.html", {
        "analysis": analysis, "report": report, "error": error,
    })


def _safe_csv(value):
    """Protect spreadsheet readers against CSV formula injection."""
    text = str(value or "")
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + text
    return text


@teacher_only
@require_GET
def comparison_csv(request, pk):
    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    try:
        report = compare_snapshots(analysis.source_snapshot, analysis.result_snapshot)
    except ValueError:
        return HttpResponse("Збережений аналіз не містить даних для експорту.", status=422,
                            content_type="text/plain; charset=utf-8")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="comparison_{analysis.pk}.csv"'
    response["Cache-Control"] = "private, no-store"
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Студент", "Індекс (%)", "Місце індекс", "TOPSIS C", "Місце TOPSIS", "VIKOR Q", "Місце VIKOR"])
    for row in report["rows"]:
        writer.writerow([_safe_csv(row["name"]), *[
            "" if row[field] is None else row[field]
            for field in ("index", "index_rank", "topsis", "topsis_rank", "vikor", "vikor_rank")
        ]])
    writer.writerow([])
    writer.writerow(["Пара методів", "Спільних студентів", "Спірмен rho", "Протилежних пар", "Пар із нічиєю", "Всього пар"])
    for pair in report["pairs"]:
        writer.writerow([_safe_csv(pair["left"] + " — " + pair["right"]), pair["n"],
                         pair["rho"] if pair["rho"] is not None else "",
                         pair["reversals"], pair["ties"], pair["pairs"]])
    return response
