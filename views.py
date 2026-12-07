"""Teacher-facing views. Every object lookup enforces ownership on the server."""
from django.contrib import messages
from .permissions import teacher_only
from .audit_service import log_event
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Max
from math import isfinite
from django.views.decorators.http import require_POST
from django.views.decorators.http import require_http_methods
from .forms import (AssessmentScoresForm, AssessmentStartForm, CriterionForm,
                    ProfileForm, StudentForm, StudentGroupForm)
from .models import Assessment, AssessmentValue, CompetencyProfile, Criterion, Student, StudentGroup, AnalysisRun


def _dashboard_chart_rows(snapshot):
    """Small, presentation-safe summary of the latest stored analysis snapshot.

    Snapshots are already scoped to the teacher by the dashboard query; older
    analyses may omit the absolute competency index.
    """
    if not isinstance(snapshot, dict):
        return []
    results = snapshot.get("students", [])
    if not isinstance(results, list):
        return []
    chart_rows = []
    for item in results[:20]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "Студент")[:100]
        def number(key, *, scale=1):
            try:
                raw = item.get(key)
                if raw is None:
                    return None
                n = float(raw) * scale
                return round(n, 2) if isfinite(n) else None
            except (ValueError, TypeError):
                return None
        index = number("competency_score")
        topsis = number("topsis", scale=100)
        vikor_q = number("vikor_q", scale=100)
        chart_rows.append({
            "name": name,
            "index": min(100.0, max(0.0, index)) if index is not None else None,
            "topsis": min(100.0, max(0.0, topsis)) if topsis is not None else None,
            "vikor": min(100.0, max(0.0, 100 - vikor_q)) if vikor_q is not None else None,
            "vikor_q": vikor_q / 100 if vikor_q is not None else None,
        })
    return chart_rows


@teacher_only
@require_http_methods(["GET"])
def dashboard(request):
    groups = StudentGroup.objects.filter(created_by=request.user, is_archived=False).prefetch_related("students")
    archived_groups = StudentGroup.objects.filter(created_by=request.user, is_archived=True)
    profiles = CompetencyProfile.objects.filter(created_by=request.user).prefetch_related("criteria")
    owned_assessments = Assessment.objects.filter(created_by=request.user)
    assessments = owned_assessments.select_related("student", "profile")[:8]
    analyses = list(AnalysisRun.objects.filter(created_by=request.user).select_related("group", "profile")[:5])
    complete_count = owned_assessments.filter(status=Assessment.COMPLETE).count()
    draft_count = owned_assessments.filter(status=Assessment.DRAFT).count()
    latest_analysis = analyses[0] if analyses else None
    chart_rows = _dashboard_chart_rows(latest_analysis.result_snapshot) if latest_analysis else []
    return render(request, "assessment/dashboard.html", {
        "groups": groups, "archived_groups": archived_groups, "profiles": profiles,
        "assessments": assessments, "analyses": analyses,
        "complete_count": complete_count, "draft_count": draft_count,
        "latest_analysis": latest_analysis, "chart_rows": chart_rows,
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def group_create(request):
    form = StudentGroupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if StudentGroup.objects.filter(created_by=request.user, code=form.cleaned_data["code"]).exists():
            form.add_error("code", "У вас уже є група з таким кодом.")
        else:
            group = form.save(commit=False)
            group.created_by = request.user
            group.save()
            messages.success(request, "Навчальну групу створено.")
            return redirect("group_detail", pk=group.pk)
    return render(request, "assessment/form_page.html", {
        "form": form, "title": "Нова навчальна група", "back_url": "dashboard",
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def group_detail(request, pk):
    group = get_object_or_404(StudentGroup, pk=pk, created_by=request.user)
    form = StudentForm(request.POST or None)
    if request.method == "POST" and group.is_archived:
        messages.error(request, "Ця група в архіві: додавання студентів заборонено.")
        return redirect("group_detail", pk=pk)
    if request.method == "POST" and form.is_valid():
        if group.students.filter(code=form.cleaned_data["code"]).exists():
            form.add_error("code", "У цій групі вже є студент із таким кодом.")
        else:
            student = form.save(commit=False)
            student.group = group
            student.save()
            messages.success(request, "Студента додано.")
            return redirect("group_detail", pk=group.pk)
    return render(request, "assessment/group_detail.html", {"group": group, "form": form})


@teacher_only
@require_http_methods(["GET", "POST"])
def profile_create(request):
    form = ProfileForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        profile = form.save(commit=False)
        profile.created_by = request.user
        profile.save()
        messages.success(request, "Профіль створено. Додайте критерії.")
        return redirect("profile_detail", pk=profile.pk)
    return render(request, "assessment/form_page.html", {
        "form": form, "title": "Новий профіль компетенцій", "back_url": "dashboard",
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def profile_detail(request, pk):
    profile = get_object_or_404(CompetencyProfile, pk=pk, created_by=request.user)
    locked = profile.assessments.exists() or profile.analysis_runs.exists()
    if request.method == "POST" and locked:
        messages.error(request, "Профіль уже використано. Зміни критеріїв потребують нової версії профілю.")
        return redirect("profile_detail", pk=pk)
    form = CriterionForm(request.POST or None) if not locked else None
    if request.method == "POST" and form.is_valid():
        if profile.criteria.filter(name=form.cleaned_data["name"]).exists():
            form.add_error("name", "Критерій із такою назвою вже існує в цьому профілі.")
        else:
            criterion = form.save(commit=False)
            criterion.profile = profile
            criterion.order = profile.criteria.count()
            criterion.save()
            messages.success(request, "Критерій додано.")
            return redirect("profile_detail", pk=pk)
    return render(request, "assessment/profile_detail.html", {
        "profile": profile, "form": form, "locked": locked,
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def assessment_create(request):
    form = AssessmentStartForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        assessment = form.save(commit=False)
        assessment.created_by = request.user
        assessment.full_clean()
        assessment.save()
        messages.info(request, "Чернетку створено. Тепер введіть усі оцінки.")
        return redirect("assessment_detail", pk=assessment.pk)
    return render(request, "assessment/form_page.html", {
        "form": form, "title": "Розпочати оцінювання", "back_url": "dashboard",
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def assessment_detail(request, pk):
    assessment = get_object_or_404(
        Assessment.objects.select_related("student", "profile"), pk=pk, created_by=request.user
    )
    criteria = list(assessment.profile.criteria.all())
    existing = dict(assessment.values.values_list("criterion_id", "value"))
    form = AssessmentScoresForm(criteria, existing, request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            for criterion in criteria:
                value = form.cleaned_data[f"score_{criterion.pk}"]
                record, _ = AssessmentValue.objects.get_or_create(
                    assessment=assessment, criterion=criterion, defaults={"value": value}
                )
                record.value = value
                record.full_clean()
                record.save()
            assessment.status = Assessment.COMPLETE
            assessment.full_clean()
            assessment.save(update_fields=["status", "updated_at"])
        log_event(request.user, request.user, "assessment_completed", "assessment", assessment.pk)
        messages.success(request, "Оцінки збережено. Тепер можна перейти до аналізу компетенцій.")
        return redirect("assessment_detail", pk=pk)
    return render(request, "assessment/assessment_detail.html", {
        "assessment": assessment, "form": form, "criteria_count": len(criteria),
        "values_count": len(existing),
    })



@teacher_only
@require_http_methods(["GET", "POST"])
def group_edit(request, pk):
    group = get_object_or_404(StudentGroup, pk=pk, created_by=request.user)
    form = StudentGroupForm(request.POST or None, instance=group)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Дані навчальної групи оновлено.")
        return redirect("group_detail", pk=pk)
    return render(request, "assessment/form_page.html", {
        "form": form, "title": f"Редагування групи {group.code}", "back_url": "dashboard",
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def student_edit(request, group_pk, pk):
    group = get_object_or_404(StudentGroup, pk=group_pk, created_by=request.user)
    student = get_object_or_404(Student, pk=pk, group=group)
    form = StudentForm(request.POST or None, instance=student)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Дані студента оновлено. Збережені аналізи не змінюються.")
        return redirect("group_detail", pk=group.pk)
    return render(request, "assessment/form_page.html", {
        "form": form, "title": f"Редагування: {student.display_name}", "back_url": "dashboard",
    })


@teacher_only
@require_POST
def group_archive_toggle(request, pk):
    group = get_object_or_404(StudentGroup, pk=pk, created_by=request.user)
    group.is_archived = not group.is_archived
    group.save(update_fields=["is_archived"])
    messages.info(request, "Групу відновлено з архіву." if not group.is_archived else "Групу перенесено в архів.")
    return redirect("group_detail", pk=pk)


@teacher_only
@require_POST
def student_archive_toggle(request, group_pk, pk):
    group = get_object_or_404(StudentGroup, pk=group_pk, created_by=request.user)
    student = get_object_or_404(Student, pk=pk, group=group)
    student.is_archived = not student.is_archived
    student.save(update_fields=["is_archived"])
    messages.info(request, "Студента відновлено з архіву." if not student.is_archived else "Студента перенесено в архів.")
    return redirect("group_detail", pk=group_pk)


@teacher_only
@require_POST
def profile_copy(request, pk):
    """Clone an immutable profile for edits; don't copy assessments/analysis results."""
    original = get_object_or_404(CompetencyProfile, pk=pk, created_by=request.user)
    with transaction.atomic():
        next_version = (CompetencyProfile.objects.filter(created_by=request.user, name=original.name)
                        .aggregate(last=Max("version"))["last"] or 0) + 1
        clone = CompetencyProfile.objects.create(
            name=original.name, discipline=original.discipline,
            version=next_version, created_by=request.user,
        )
        copies = [
            Criterion(profile=clone, name=item.name, unit=item.unit,
                      minimum=item.minimum, maximum=item.maximum, target=item.target,
                      direction=item.direction, order=item.order)
            for item in original.criteria.order_by("order", "pk")
        ]
        Criterion.objects.bulk_create(copies)
    messages.success(request, f"Профіль скопійовано у версію {clone.version}. Тепер критерії можна редагувати.")
    return redirect("profile_detail", pk=clone.pk)


@teacher_only
@require_http_methods(["GET", "POST"])
def criterion_edit(request, profile_pk, pk):
    profile = get_object_or_404(CompetencyProfile, pk=profile_pk, created_by=request.user)
    criterion = get_object_or_404(Criterion, pk=pk, profile=profile)
    if profile.assessments.exists() or profile.analysis_runs.exists():
        messages.error(request, "Цей профіль уже використовувався. Спочатку створіть його копію.")
        return redirect("profile_detail", pk=profile_pk)
    form = CriterionForm(request.POST or None, instance=criterion)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Критерій оновлено.")
        return redirect("profile_detail", pk=profile_pk)
    return render(request, "assessment/form_page.html", {
        "form": form, "title": f"Редагування критерію: {criterion.name}",
        "back_url": "dashboard",
    })


@teacher_only
@require_http_methods(["GET", "POST"])
def analysis_create(request):
    """Choose group/profile, rate pairwise criteria, and calculate both rankings."""
    from django.core.exceptions import ValidationError
    from .analysis_service import load_students, calculate_snapshot
    from .decision_methods import DecisionError
    from .forms import AHPComparisonForm, AnalysisSelectionForm
    from .models import AnalysisRun, ExpertPanel
    from .stage17_22_services import geometric_ahp

    data = request.POST if request.method == "POST" else request.GET
    selection_form = AnalysisSelectionForm(request.user, data if data else None)
    comparison_form = None
    group = profile = None
    students = []
    data_warning = None
    criteria = []
    if data and selection_form.is_valid():
        group = selection_form.cleaned_data["group"]
        profile = selection_form.cleaned_data["profile"]
        criteria, students = load_students(group, profile)
        comparison_form = AHPComparisonForm(criteria, request.POST if request.method == "POST" else None)
        if len(criteria) < 2 or len(criteria) > 10:
            data_warning = "Виберіть профіль із 2–10 критеріями для AHP."
        elif len(students) < 2:
            data_warning = "Для аналізу потрібні щонайменше два студенти із завершеними оцінюваннями за всіма критеріями."
        if request.method == "POST" and not data_warning and comparison_form.is_valid():
            try:
                pairwise = comparison_form.pairwise_matrix()
                selected_panel = request.POST.get("expert_panel")
                panel_info = None
                if selected_panel:
                    panel = ExpertPanel.objects.filter(pk=int(selected_panel), profile=profile,
                                                       owner=request.user).first()
                    if panel is None or [c["id"] for c in panel.criteria_snapshot] != [c.pk for c in criteria]:
                        raise DecisionError("Неприпустима або несумісна експертна панель.")
                    matrices = list(panel.experts.exclude(matrix__isnull=True).values_list("matrix", flat=True))
                    collective = geometric_ahp(matrices)
                    pairwise = collective["matrix"]
                    panel_info = {"panel_id": panel.pk, "expert_count": len(matrices),
                                  "aggregation": "geometric_mean_of_pairwise_judgments"}
                source, result = calculate_snapshot(group, profile, criteria, students,
                    pairwise, comparison_form.cleaned_data["v"])
                if panel_info is not None:
                    source["expert_panel"] = panel_info
                with transaction.atomic():
                    analysis = AnalysisRun(group=group, profile=profile, created_by=request.user,
                                           source_snapshot=source, result_snapshot=result)
                    analysis.full_clean()
                    analysis.save()
                    log_event(request.user, request.user, "analysis_created", "analysis", analysis.pk)
            except (DecisionError, ValidationError, ValueError) as exc:
                comparison_form.add_error(None, str(exc))
            else:
                messages.success(request, "Аналіз виконано та збережено. Перегляньте рейтинги і рекомендації.")
                return redirect("analysis_detail", pk=analysis.pk)

    return render(request, "assessment/analysis_create.html", {
        "selection_form": selection_form, "comparison_form": comparison_form,
        "group": group, "profile": profile, "criteria": criteria,
        "students": students, "data_warning": data_warning,
        "expert_panels": (ExpertPanel.objects.filter(owner=request.user, profile=profile)
                          if profile is not None else ExpertPanel.objects.none()),
    })


@teacher_only
@require_http_methods(["GET"])
def analysis_detail(request, pk):
    from .models import AnalysisRun
    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    return render(request, "assessment/analysis_detail.html", {
        "analysis": analysis,
        "source": analysis.source_snapshot,
        "result": analysis.result_snapshot,
    })


@teacher_only
@require_http_methods(["GET"])
def analysis_analytics(request, pk):
    """Interactive charts always use the persisted snapshot, not current scores."""
    from .analytics_service import analytics_context
    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    source, result = analysis.source_snapshot, analysis.result_snapshot
    return render(request, "assessment/analysis_analytics.html", {
        "analysis": analysis, "source": source, "result": result,
        "analytics": analytics_context(source, result),
    })


@teacher_only
@require_http_methods(["GET"])
def analysis_report(request, pk):
    """Print-friendly teacher report from an immutable saved calculation."""
    from .analytics_service import analytics_context
    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    return render(request, "assessment/analysis_report.html", {
        "analysis": analysis, "source": analysis.source_snapshot,
        "result": analysis.result_snapshot,
        "analytics": analytics_context(analysis.source_snapshot, analysis.result_snapshot),
    })


@teacher_only
@require_http_methods(["GET"])
def analysis_export_pdf(request, pk):
    from django.http import HttpResponse
    from .reporting import pdf_report
    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    try:
        contents = pdf_report(analysis)
    except RuntimeError as exc:
        messages.error(request, str(exc))
        return redirect("analysis_report", pk=analysis.pk)
    response = HttpResponse(contents, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="competency_analysis_{analysis.pk}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


@teacher_only
@require_http_methods(["GET"])
def analysis_export_xlsx(request, pk):
    from django.http import HttpResponse
    from .reporting import excel_report
    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    contents = excel_report(analysis)
    response = HttpResponse(contents, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="competency_analysis_{analysis.pk}.xlsx"'
    response["Cache-Control"] = "private, no-store"
    return response


@teacher_only
@require_http_methods(["GET", "POST"])
def analysis_sensitivity(request, pk):
    """Stage 5 sensitivity exploration; no writes, only saved snapshots."""
    from .decision_methods import DecisionError
    from .sensitivity_service import (prepare_snapshot, scenario, sweep,
                                      read_scenario_input)

    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    source, result = analysis.source_snapshot, analysis.result_snapshot
    try:
        prepared = prepare_snapshot(source, result)
    except (DecisionError, ValueError, KeyError, TypeError) as exc:
        return render(request, "assessment/analysis_sensitivity.html", {
            "analysis": analysis, "source": source, "error": str(exc),
        })
    weights, v, idx = prepared["weights"], prepared["v"], 0
    error = None
    if request.method == "POST":
        try:
            weights, v, idx = read_scenario_input(request.POST, prepared)
        except DecisionError as exc:
            error = str(exc)
            # Fall back to the baseline results, never a partially applied scenario.
            weights, v, idx = prepared["weights"], prepared["v"], 0

    calculated = scenario(prepared, weights, v)
    experiment = sweep(prepared, weights, idx, v)
    display_weights = [f"{w*100:.2f}" for w in weights]
    if error:
        # Preserve entered fields for easier corrections, without using them in calculations.
        display_weights = [request.POST.get(f"w_{i}", display_weights[i])
                           for i in range(len(weights))]

    return render(request, "assessment/analysis_sensitivity.html", {
        "analysis": analysis, "source": source, "result": result,
        "criteria_inputs": list(zip(range(len(prepared["criteria"])), prepared["criteria"], display_weights)),
        "v": v, "selected_index": idx, "calculated": calculated,
        "experiment": experiment, "error": error,
        "is_baseline": (all(abs(a-b) < 1e-10 for a, b in zip(weights, prepared["weights"]))
                        and abs(v - prepared["v"]) < 1e-10),
    })


@teacher_only
@require_POST
def analysis_sensitivity_csv(request, pk):
    """Download the exact 21 grid scenarios shown by the submitted settings."""
    import csv
    import io
    from django.http import HttpResponse
    from .decision_methods import DecisionError
    from .sensitivity_service import prepare_snapshot, read_scenario_input, sweep

    analysis = get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)
    try:
        prepared = prepare_snapshot(analysis.source_snapshot, analysis.result_snapshot)
        weights, v, idx = read_scenario_input(request.POST, prepared)
        experiment = sweep(prepared, weights, idx, v)
    except (DecisionError, ValueError, KeyError, TypeError) as exc:
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest(str(exc), content_type="text/plain; charset=utf-8")

    def safe_cell(name):
        name = str(name)
        # Prevent user-supplied names being interpreted as spreadsheet formulas.
        return "'" + name if name.lstrip().startswith(("=", "+", "-", "@")) else name

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(["Вага обраного критерію (%)", "Критерій", "Студент",
                     "Місце TOPSIS", "Місце VIKOR", "Всі ваги (%)", "VIKOR v"])
    for point in experiment["points"]:
        for i, name in enumerate(experiment["names"]):
            writer.writerow([point["percent"], safe_cell(experiment["criterion_name"]),
                             safe_cell(name), point["topsis_ranks"][i],
                             point["vikor_ranks"][i],
                             " | ".join(f"{w*100:.4f}" for w in point["weights"]), f"{v:.2f}"])
    response = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="sensitivity_analysis_{analysis.pk}.csv"'
    response["Cache-Control"] = "private, no-store"
    return response
