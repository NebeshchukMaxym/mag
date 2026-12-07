"""Teachers-only extension points for stages 17–22.

All lookups are scoped to the authenticated teacher or explicit panel membership.
Read-only research always uses saved snapshots, and imports are transactional.
"""
import csv
import hashlib
import json
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import HttpResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_GET
from .models import (ExpertPanel, PanelExpert, StudentAccess, CompetencyArea, CriterionArea,
                     CompetencyProfile, Criterion, AnalysisRun, CompetencyQuiz, QuizAttempt,
                     StudentGroup, DataImportBatch)
from .permissions import teacher_only
from .decision_methods import ahp_priority, DecisionError
from .stage17_22_forms import PanelCreateForm, PanelInviteForm, AreaCreateForm, ImportUploadForm
from .stage17_22_services import (geometric_ahp, area_report, item_quality,
                                  fixed_scale_group_comparison)
from .analysis_service import load_students
from .comparison_service import compare_snapshots
from .experiment_service import experiment_report
from .audit_service import log_event
from .import_service import prepare, apply_import, HEADERS


def _owned_run(request, pk):
    return get_object_or_404(AnalysisRun, pk=pk, created_by=request.user)


@teacher_only
@require_http_methods(['GET', 'POST'])
def panels(request):
    if request.method == 'POST':
        form = PanelCreateForm(request.user, request.POST)
        if form.is_valid():
            profile = form.cleaned_data['profile']
            criteria = list(profile.criteria.order_by('order', 'pk'))
            if not 2 <= len(criteria) <= 10:
                form.add_error('profile', 'Для AHP потрібно 2–10 критеріїв.')
            else:
                panel = form.save(commit=False)
                panel.owner = request.user
                panel.criteria_snapshot = [{'id': c.pk, 'name': c.name} for c in criteria]
                panel.full_clean()
                panel.save()
                PanelExpert.objects.create(panel=panel, user=request.user)
                log_event(request.user, request.user, 'panel_created', 'expert_panel', panel.pk)
                return redirect('panel_detail', pk=panel.pk)
    else:
        form = PanelCreateForm(request.user)
    mine = ExpertPanel.objects.filter(owner=request.user).select_related('profile')
    invited = ExpertPanel.objects.filter(experts__user=request.user).exclude(owner=request.user).distinct()
    return render(request, 'assessment/panels.html', {'form': form, 'mine': mine, 'invited': invited})


@teacher_only
@require_http_methods(['GET', 'POST'])
def panel_detail(request, pk):
    panel = get_object_or_404(ExpertPanel.objects.select_related('profile', 'owner'), pk=pk)
    member = PanelExpert.objects.filter(panel=panel, user=request.user).first()
    if member is None:
        raise Http404('Експертна група не знайдена.')
    criteria = panel.criteria_snapshot
    current_ids = list(panel.profile.criteria.order_by('order', 'pk').values_list('pk', flat=True))
    valid_structure = current_ids == [c['id'] for c in criteria]
    if request.method == 'POST':
        if not valid_structure:
            messages.error(request, 'Критерії профілю змінено. Створіть нову експертну групу.')
            return redirect('panel_detail', pk=pk)
        action = request.POST.get('action')
        if action == 'invite' and request.user == panel.owner:
            invite = PanelInviteForm(request.POST)
            if invite.is_valid():
                username = invite.cleaned_data['username']
                user = get_user_model().objects.filter(username=username, is_active=True).first()
                if not user or StudentAccess.objects.filter(user=user).exists():
                    messages.error(request, 'Активного облікового запису викладача з таким логіном не знайдено.')
                else:
                    _, created = PanelExpert.objects.get_or_create(panel=panel, user=user)
                    messages.success(request, 'Експерта запрошено.' if created else 'Експерт уже доданий.')
                    if created:
                        log_event(request.user, panel.owner, 'panel_expert_invited', 'expert_panel', panel.pk)
            else:
                messages.error(request, 'Введіть коректний логін викладача.')
        elif action == 'submit':
            try:
                n = len(criteria)
                matrix = [[1.0] * n for _ in range(n)]
                for i in range(n):
                    for j in range(i + 1, n):
                        # Accept both comma and point decimal separators.
                        v = float(request.POST.get(f'pair_{i}_{j}', '').replace(',', '.'))
                        if not 1/9 - 0.0001 <= v <= 9.0001:
                            raise ValueError('Для кожної пари використовуйте шкалу 1/9–9.')
                        matrix[i][j], matrix[j][i] = v, 1/v
                ahp = ahp_priority(matrix)
                if not ahp.is_consistent:
                    messages.error(request, f'CR = {ahp.cr:.4f} > 0,10. Виправте порівняння, результат не збережено.')
                else:
                    member.matrix, member.cr, member.submitted_at = matrix, ahp.cr, timezone.now()
                    member.save(update_fields=['matrix', 'cr', 'submitted_at'])
                    log_event(request.user, panel.owner, 'panel_judgment_saved', 'expert_panel', panel.pk)
                    messages.success(request, 'Експертні оцінки збережено.')
            except (ValueError, TypeError, DecisionError, AttributeError) as exc:
                messages.error(request, f'Не вдалося зберегти AHP: {exc}')
        return redirect('panel_detail', pk=pk)
    experts = list(panel.experts.select_related('user').order_by('pk'))
    matrix_list = [e.matrix for e in experts if e.matrix]
    aggregate, error = None, None
    if len(matrix_list) >= 2 and valid_structure:
        try:
            aggregate = geometric_ahp(matrix_list)
        except (DecisionError, ValueError) as exc:
            error = str(exc)
    pairs = [{'name': criteria[i]['name'] + ' / ' + criteria[j]['name'],
              'field': f'pair_{i}_{j}', 'value': (member.matrix[i][j] if member.matrix else 1)}
             for i in range(len(criteria)) for j in range(i+1, len(criteria))]
    weights = [{'name': c['name'], 'value': round(100 * aggregate['weights'][i], 2)}
               for i,c in enumerate(criteria)] if aggregate else []
    return render(request, 'assessment/panel_detail.html', {'panel': panel, 'member': member,
        'experts': experts, 'pairs': pairs, 'weights': weights, 'aggregate': aggregate,
        'error': error, 'valid_structure': valid_structure, 'invite_form': PanelInviteForm(),
        'submitted_count': len(matrix_list)})


@teacher_only
@require_http_methods(['GET','POST'])
def competence_areas(request, pk):
    profile = get_object_or_404(CompetencyProfile, pk=pk, created_by=request.user)
    form = AreaCreateForm(profile, request.POST if request.method == 'POST' and request.POST.get('action') == 'create' else None)
    if request.method == 'POST':
        if request.POST.get('action') == 'create' and form.is_valid():
            obj = form.save(commit=False)
            obj.profile = profile
            try:
                obj.full_clean()
                obj.save()
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
            else:
                log_event(request.user, request.user, 'area_created', 'area', obj.pk)
                messages.success(request, 'Компетенцію створено.')
                return redirect('competence_areas', pk=pk)
        elif request.POST.get('action') == 'assign':
            try:
                area = get_object_or_404(CompetencyArea, pk=int(request.POST.get('area_id','')), profile=profile)
                criterion = get_object_or_404(Criterion, pk=int(request.POST.get('criterion_id','')), profile=profile)
                obj, _ = CriterionArea.objects.update_or_create(criterion=criterion, defaults={'area': area})
                obj.full_clean()
                log_event(request.user, request.user, 'area_mapped', 'area', area.pk)
                messages.success(request, 'Критерій пов’язано з компетенцією.')
            except (ValueError, TypeError, ValidationError):
                messages.error(request, 'Не вдалося зв’язати критерій із компетенцією.')
            return redirect('competence_areas', pk=pk)
    from .models import Assessment
    criteria, students = [], []
    # Latest complete assessment for each group belonging to this teacher.
    for group in StudentGroup.objects.filter(created_by=request.user):
        criteria, entries = load_students(group, profile)
        students.extend({'name': e['name'] + ' · ' + group.code,
                         'score_map': {c.pk: e['scores'][i] for i,c in enumerate(criteria)}} for e in entries)
    entries, unmapped = area_report(profile, students[:100])
    return render(request, 'assessment/competence_areas.html', {'profile': profile, 'form': form,
        'entries': entries, 'criteria': profile.criteria.all(), 'unmapped': unmapped, 'student_count': len(students)})


@teacher_only
@require_GET
def quality(request, pk):
    quiz = get_object_or_404(CompetencyQuiz, pk=pk, created_by=request.user)
    questions = list(quiz.questions.all())
    attempts = list(QuizAttempt.objects.filter(quiz=quiz))
    result = item_quality(questions, attempts)
    return render(request, 'assessment/quiz_quality.html', {'quiz': quiz, 'quality': result})


@teacher_only
@require_GET
def group_comparison(request):
    runs = (AnalysisRun.objects.filter(created_by=request.user)
            .select_related('profile', 'group').order_by('-created_at')[:100])
    selected = None
    report = []
    error = None
    raw = request.GET.get('analysis', '')
    if raw:
        try:
            selected = get_object_or_404(AnalysisRun, pk=int(raw), created_by=request.user)
            criteria = list(selected.profile.criteria.order_by('order', 'pk'))
            snapshot = selected.source_snapshot
            weights = selected.result_snapshot.get('weights', [])
            snap_ids = [x.get('id') for x in snapshot.get('criteria', [])]
            if snap_ids != [c.pk for c in criteria] or len(weights) != len(criteria):
                raise ValueError('Критерії або ваги аналізу не відповідають поточній версії профілю.')
            values = [float(x['value']) for x in weights]
            groups_data = []
            for group in StudentGroup.objects.filter(created_by=request.user, is_archived=False):
                _, student_rows = load_students(group, selected.profile)
                groups_data.append((group, student_rows))
            report = fixed_scale_group_comparison(criteria, values, groups_data)
        except (ValueError, TypeError, KeyError) as exc:
            error = str(exc)
        except AnalysisRun.DoesNotExist:
            raise Http404
    return render(request, 'assessment/group_comparison.html', {'runs': runs, 'selected': selected,
        'report': report, 'error': error})


@teacher_only
@require_http_methods(['GET','POST'])
def data_import(request):
    form = ImportUploadForm(request.POST or None, request.FILES or None)
    summary = None
    if request.method == 'POST' and form.is_valid():
        uploaded = form.cleaned_data['file']
        kind = form.cleaned_data['kind']
        if uploaded.size > 1024 * 1024:
            messages.error(request, 'Файл перевищує обмеження 1 МБ.')
        else:
            try:
                plan = prepare(kind, uploaded.name, uploaded.read(), request.user)
                if request.POST.get('commit') == 'yes':
                    count = apply_import(plan, request.user)
                    log_event(request.user, request.user, 'bulk_import', kind, count)
                    messages.success(request, f'Успішно додано {count} записів. Старі дані не змінено.')
                    return redirect('data_import')
                summary = {'count': len(plan['rows']), 'kind': kind, 'head': HEADERS[kind]}
            except (ValueError, ValidationError) as exc:
                messages.error(request, '; '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    return render(request, 'assessment/data_import.html', {'form': form, 'summary': summary,
        'formats': HEADERS, 'history': DataImportBatch.objects.filter(owner=request.user)[:15]})


@teacher_only
@require_GET
def research_report(request, pk):
    run = _owned_run(request, pk)
    source, result = run.source_snapshot, run.result_snapshot
    warnings = []
    try:
        comparison = compare_snapshots(source, result)
    except (ValueError, TypeError, KeyError) as exc:
        comparison = None
        warnings.append('Порівняльна аналітика: ' + str(exc))
    try:
        experiment = experiment_report(source, result)
    except (ValueError, TypeError, KeyError) as exc:
        experiment = None
        warnings.append('Експериментальні сценарії: ' + str(exc))
    payload = {'source_snapshot': source, 'result_snapshot': result,
               'analysis_id': run.pk, 'algorithm_version': source.get('algorithm_version') if isinstance(source, dict) else None,
               'experiment': experiment, 'comparison': comparison,
               'notice': 'Дескриптивний дослідницький звіт; не є доказом статистичної значущості.'}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    digest = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
    if request.GET.get('format') == 'json':
        response = HttpResponse(encoded, content_type='application/json; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="research_{run.pk}.json"'
        response['Cache-Control'] = 'private, no-store'
        return response
    return render(request, 'assessment/research_report.html', {'analysis': run,
        'source': source, 'result': result, 'comparison': comparison, 'experiment': experiment,
        'digest': digest, 'warnings': warnings})
