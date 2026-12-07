"""Teacher/student scoped research reports and audit trail for stages 14-16."""
import csv
from django.http import HttpResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET
from .models import AnalysisRun, AuditEvent
from .permissions import teacher_only, student_only
from .learning_plan import learning_plans
from .experiment_service import experiment_report
from .comparison_views import _safe_csv


def _owned_run(request, pk):
    return get_object_or_404(AnalysisRun.objects.select_related('group', 'profile'),
                             pk=pk, created_by=request.user)


@teacher_only
@require_GET
def plans(request, pk):
    analysis = _owned_run(request, pk)
    try:
        rows = learning_plans(analysis.source_snapshot, analysis.result_snapshot)
    except ValueError as exc:
        rows, error = [], str(exc)
    else:
        error = None
    return render(request, 'assessment/learning_plans.html',
                  {'analysis': analysis, 'rows': rows, 'error': error})


@student_only
@require_GET
def my_plan(request, pk):
    student = request.student_access.student
    analysis = get_object_or_404(AnalysisRun,
        pk=pk, group_id=student.group_id, created_by_id=request.student_access.created_by_id)
    try:
        rows = learning_plans(analysis.source_snapshot, analysis.result_snapshot)
    except ValueError:
        raise Http404('План недоступний для цього аналізу.')
    mine = next((r for r in rows if r['student_id'] == student.pk), None)
    if mine is None:
        raise Http404('У цьому аналізі немає результату цього студента.')
    # Never pass the entire student list or all plans into the student template.
    return render(request, 'assessment/my_learning_plan.html',
                  {'analysis': analysis, 'plan': mine})


@teacher_only
@require_GET
def experiments(request, pk):
    analysis = _owned_run(request, pk)
    try:
        report = experiment_report(analysis.source_snapshot, analysis.result_snapshot)
    except ValueError as exc:
        report, error = None, str(exc)
    else:
        error = None
    return render(request, 'assessment/experiment_report.html',
                  {'analysis': analysis, 'report': report, 'error': error})


@teacher_only
@require_GET
def experiments_csv(request, pk):
    analysis = _owned_run(request, pk)
    try:
        report = experiment_report(analysis.source_snapshot, analysis.result_snapshot)
    except ValueError:
        return HttpResponse('Недостатньо даних для експерименту.', status=422,
                            content_type='text/plain; charset=utf-8')
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="experiment_{analysis.pk}.csv"'
    response['Cache-Control'] = 'private, no-store'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Критерій', 'Зміна ваги', 'Той самий лідер TOPSIS',
                     'Той самий лідер VIKOR', 'Spearman TOPSIS', 'Spearman VIKOR',
                     'Змінено позицій TOPSIS', 'Змінено позицій VIKOR'])
    for item in report['scenarios']:
        writer.writerow([_safe_csv(item['criterion']), item['change'],
            int(item['topsis_same_leader']), int(item['vikor_same_leader']),
            item['topsis_rho'] if item['topsis_rho'] is not None else '',
            item['vikor_rho'] if item['vikor_rho'] is not None else '',
            item['topsis_changed'], item['vikor_changed']])
    return response


@teacher_only
@require_GET
def audit_log(request):
    events = (AuditEvent.objects.filter(owner=request.user)
              .select_related('actor')[:150])
    return render(request, 'assessment/audit_log.html', {'events': events})
