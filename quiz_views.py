"""Stage 9: teacher-created quizzes, student's one-time submissions, auditable imports."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden
from datetime import timedelta
import hashlib
import hmac
import random
from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from .models import CompetencyQuiz, QuizAttempt, QuizQuestion, QuizSession
from .permissions import teacher_only, student_only
from .quiz_forms import QuizCreateForm, QuizQuestionForm, QuizTakeForm
from .quiz_service import grade, transfer_quiz_results
from .audit_service import log_event


def teacher_quiz(request, pk):
    return get_object_or_404(
        CompetencyQuiz.objects.select_related("group", "profile", "criterion"),
        pk=pk, created_by=request.user,
    )


@teacher_only
@require_http_methods(["GET"])
def quiz_list(request):
    quizzes = (CompetencyQuiz.objects.filter(created_by=request.user)
               .select_related("group", "profile", "criterion")
               .prefetch_related("questions", "attempts"))
    return render(request, "assessment/quiz_list.html", {"quizzes": quizzes})


@teacher_only
@require_http_methods(["GET", "POST"])
def quiz_create(request):
    form = QuizCreateForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        quiz = form.save(commit=False)
        quiz.created_by = request.user
        quiz.full_clean()
        quiz.save()
        log_event(request.user, request.user, "quiz_created", "quiz", quiz.pk)
        messages.success(request, "Тест створено. Додайте питання, потім опублікуйте.")
        return redirect("quiz_detail", pk=quiz.pk)
    return render(request, "assessment/quiz_create.html", {"form": form})


@teacher_only
@require_http_methods(["GET", "POST"])
def quiz_detail(request, pk):
    quiz = teacher_quiz(request, pk)
    questions = list(quiz.questions.all())
    attempts = list(quiz.attempts.select_related("student", "grade_import__assessment")
                .order_by("student__display_name"))
    now = timezone.now()
    expired_sessions = []
    if quiz.time_limit_minutes:
        for item in quiz.sessions.select_related('student'):
            if (item.started_at + timedelta(minutes=quiz.time_limit_minutes) < now
                    and not any(a.student_id == item.student_id for a in attempts)):
                expired_sessions.append(item)
    question_stats = {}
    for question in questions:
        correct = sum(a.answers.get(str(question.pk)) == question.correct_index for a in attempts)
        question_stats[question.pk] = {"total": len(attempts), "correct": correct,
                                    "wrong": len(attempts) - correct}
    form = QuizQuestionForm(request.POST or None) if not quiz.is_published else None
    if request.method == "POST":
        if quiz.is_published:
            raise Http404("Опублікований тест не можна редагувати.")
        if form.is_valid():
            question = QuizQuestion(
                quiz=quiz, text=form.cleaned_data["text"],
                options=[form.cleaned_data[f"option_{i}"] for i in range(4)],
                correct_index=form.cleaned_data["correct_index"],
                difficulty=form.cleaned_data["difficulty"], order=len(questions),
            )
            question.full_clean()
            question.save()
            messages.success(request, "Питання додано.")
            return redirect("quiz_detail", pk=quiz.pk)
    return render(request, "assessment/quiz_detail.html", {
        "quiz": quiz, "questions": questions, "attempts": attempts, "form": form,
        "question_stats": question_stats,
        "expired_sessions": expired_sessions,
        "question_stats_list": [{"question": q, **question_stats[q.pk]} for q in questions],
    })


@teacher_only
@require_POST
def quiz_question_delete(request, pk, question_pk):
    with transaction.atomic():
        quiz = get_object_or_404(CompetencyQuiz.objects.select_for_update(),
                                 pk=pk, created_by=request.user)
        if quiz.is_published:
            messages.error(request, "Опубліковані питання видаляти не можна.")
        else:
            question = get_object_or_404(QuizQuestion, pk=question_pk, quiz=quiz)
            question.delete()
            messages.success(request, "Питання видалено.")
    return redirect("quiz_detail", pk=pk)


@teacher_only
@require_POST
def quiz_publish(request, pk):
    with transaction.atomic():
        quiz = get_object_or_404(CompetencyQuiz.objects.select_for_update(),
                                 pk=pk, created_by=request.user)
        if quiz.is_published:
            messages.info(request, "Тест уже опублікований.")
        elif quiz.group.is_archived or quiz.profile.is_archived:
            messages.error(request, "Група або профіль у архіві.")
        elif not quiz.questions.exists():
            messages.error(request, "Спочатку додайте хоча б одне питання.")
        else:
            quiz.full_clean()
            quiz.is_published = True
            quiz.is_open = True
            quiz.published_at = timezone.now()
            quiz.save(update_fields=["is_published", "is_open", "published_at"])
            log_event(request.user, request.user, "quiz_published", "quiz", quiz.pk)
            messages.success(request, "Тест опубліковано для студентів групи.")
    return redirect("quiz_detail", pk=pk)


@teacher_only
@require_POST
def quiz_toggle(request, pk):
    quiz = teacher_quiz(request, pk)
    if not quiz.is_published:
        raise Http404
    quiz.is_open = not quiz.is_open
    quiz.save(update_fields=["is_open"])
    log_event(request.user, request.user, "quiz_availability", "quiz", quiz.pk)
    messages.info(request, "Доступ до тесту змінено.")
    return redirect("quiz_detail", pk=pk)


@teacher_only
@require_POST
def quiz_reset_session(request, pk, student_pk):
    """Teacher may reopen an expired, unsubmitted session without touching grades."""
    with transaction.atomic():
        quiz = get_object_or_404(CompetencyQuiz.objects.select_for_update(),
                                 pk=pk, created_by=request.user)
        if not quiz.is_published or not quiz.time_limit_minutes:
            raise Http404
        session = get_object_or_404(QuizSession.objects.select_for_update(),
                                    quiz=quiz, student_id=student_pk)
        if QuizAttempt.objects.filter(quiz=quiz, student_id=student_pk).exists():
            messages.error(request, "Результат уже збережено. Повторна спроба недоступна.")
        elif timezone.now() <= session.started_at + timedelta(minutes=quiz.time_limit_minutes):
            messages.error(request, "Час ще не вичерпано.")
        else:
            session.delete()
            log_event(request.user, request.user, "quiz_session_reopened", "quiz", quiz.pk)
            messages.success(request, "Початок тесту скинуто. Студент може повторно відкрити його.")
    return redirect("quiz_detail", pk=pk)


@teacher_only
@require_POST
def quiz_import(request, pk):
    quiz = teacher_quiz(request, pk)
    if not quiz.is_published:
        raise Http404
    complete, drafts = transfer_quiz_results(quiz, request.user)
    if complete or drafts:
        log_event(request.user, request.user, "quiz_grades_imported", "quiz", quiz.pk)
    if complete or drafts:
        messages.success(request,
            f"Перенесено до оцінювань: завершених — {complete}, чернеток — {drafts}. "
            "Раніше збережені оцінювання не змінено.")
    else:
        messages.info(request, "Немає нових результатів для перенесення.")
    return redirect("quiz_detail", pk=pk)


@student_only
@require_http_methods(["GET"])
def my_quizzes(request):
    student = request.student_access.student
    quizzes = (CompetencyQuiz.objects.filter(group_id=student.group_id,
                created_by_id=request.student_access.created_by_id, is_published=True)
               .select_related("criterion", "profile").order_by("-created_at", "-pk"))
    attempts = {a.quiz_id: a for a in QuizAttempt.objects.filter(student=student, quiz__in=quizzes)}
    rows = [{"quiz": q, "attempt": attempts.get(q.pk)}
            for q in quizzes if q.is_open or q.pk in attempts]
    return render(request, "assessment/my_quizzes.html", {"rows": rows})


@student_only
@require_http_methods(["GET", "POST"])
def quiz_take(request, pk):
    student = request.student_access.student
    quiz = get_object_or_404(
        CompetencyQuiz.objects.select_related("group", "criterion"),
        pk=pk, group_id=student.group_id, created_by_id=request.student_access.created_by_id,
        is_published=True,
    )
    existing = QuizAttempt.objects.filter(quiz=quiz, student=student).first()
    if existing:
        return redirect("quiz_result", pk=quiz.pk)
    if not quiz.is_open or student.is_archived or student.group.is_archived:
        raise Http404("Тест недоступний.")
    session, _ = QuizSession.objects.get_or_create(quiz=quiz, student=student)
    now = timezone.now()
    expires_at = (session.started_at + timedelta(minutes=quiz.time_limit_minutes)
                  if quiz.time_limit_minutes else None)
    if expires_at and now > expires_at:
        return HttpResponseForbidden("Час виконання тесту вичерпано. Зверніться до викладача.")
    questions = list(quiz.questions.order_by("order", "pk"))
    # Stable ordering across GET/POST and refreshes; no browser-side or global RNG state.
    digest = hmac.new(settings.SECRET_KEY.encode(),
                      f"quiz:{quiz.pk}:student:{student.pk}".encode(), hashlib.sha256).digest()
    random.Random(int.from_bytes(digest, "big")).shuffle(questions)
    form = QuizTakeForm(questions, request.POST or None)
    if request.method == "POST" and form.is_valid():
        selected = {str(q.pk): form.cleaned_data[f"question_{q.pk}"] for q in questions}
        correct, count, percent, score = grade(quiz, questions, selected)
        try:
            with transaction.atomic():
                # Re-check deadline inside the transaction to avoid accepting late responses.
                if expires_at and timezone.now() > expires_at:
                    return HttpResponseForbidden("Час виконання тесту вичерпано.")
                attempt = QuizAttempt(quiz=quiz, student=student, answers=selected,
                                      correct_count=correct, total_count=count,
                                      percentage=percent, criterion_score=score,
                                      question_order=[q.pk for q in questions],
                                      duration_seconds=max(0, int((timezone.now() - session.started_at).total_seconds())))
                attempt.full_clean()
                attempt.save()
                log_event(request.user, request.student_access.created_by,
                          "quiz_submitted", "quiz", quiz.pk)
        except (IntegrityError, ValueError):
            if QuizAttempt.objects.filter(quiz=quiz, student=student).exists():
                return redirect("quiz_result", pk=quiz.pk)
            raise
        return redirect("quiz_result", pk=quiz.pk)
    return render(request, "assessment/quiz_take.html", {
        "quiz": quiz, "form": form, "count": len(questions),
        "expires_at": expires_at,
    })

@student_only
@require_http_methods(["GET"])
def quiz_result(request, pk):
    student = request.student_access.student
    attempt = get_object_or_404(
        QuizAttempt.objects.select_related("quiz", "quiz__criterion"),
        quiz_id=pk, student=student, quiz__group_id=student.group_id,
        quiz__created_by_id=request.student_access.created_by_id,
    )
    return render(request, "assessment/quiz_result.html", {"attempt": attempt})
