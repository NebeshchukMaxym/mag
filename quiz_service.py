"""Transparent grading and explicitly initiated, non-destructive assessment import."""
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from .models import (Assessment, AssessmentValue, CompetencyQuiz,
                     QuizAttempt, QuizGradeImport)


def grade(quiz, questions, selected):
    """Equal question weights, one correct answer each; score mapped to benefit scale."""
    if not questions:
        raise ValueError("Тест не містить питань.")
    if not quiz.is_published or quiz.criterion.direction != "benefit":
        raise ValueError("Тест не готовий для оцінювання.")
    correct = sum(selected[str(q.pk)] == q.correct_index for q in questions)
    fraction = Decimal(correct) / Decimal(len(questions))
    percentage = (fraction * Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    low, high = quiz.criterion.minimum, quiz.criterion.maximum
    result = (low + fraction * (high - low)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return correct, len(questions), percentage, result


@transaction.atomic
def transfer_quiz_results(quiz, teacher):
    """Import latest unimported attempts of a single quiz; preserve all prior assessments.

    Each student's newest complete assessment provides values for non-tested criteria.
    Without a full baseline, create a draft, prefilled with the test result.
    A unique QuizGradeImport prevents replaying the same attempt.
    """
    quiz = CompetencyQuiz.objects.select_for_update().get(pk=quiz.pk, created_by=teacher)
    criteria = list(quiz.profile.criteria.order_by("order", "pk"))
    criterion_ids = {criterion.pk for criterion in criteria}
    attempts = (QuizAttempt.objects.select_related("student")
                .filter(quiz=quiz, grade_import__isnull=True)
                .order_by("student_id", "pk"))
    created_complete = created_draft = 0
    for attempt in attempts:
        if attempt.student.is_archived or attempt.student.group.is_archived:
            continue
        original = (Assessment.objects.filter(student=attempt.student, profile=quiz.profile,
                         created_by=teacher, status=Assessment.COMPLETE)
                    .prefetch_related("values").order_by("-updated_at", "-pk"))
        score_map = {}
        for record in original:
            values = {score.criterion_id: score.value for score in record.values.all()}
            if values.keys() == criterion_ids:
                score_map = values
                break
        score_map[quiz.criterion_id] = attempt.criterion_score
        status = Assessment.COMPLETE if score_map.keys() == criterion_ids else Assessment.DRAFT
        new_assessment = Assessment(student=attempt.student, profile=quiz.profile,
                                    created_by=teacher, status=status)
        new_assessment.full_clean()
        new_assessment.save()
        for criterion in criteria:
            if criterion.pk in score_map:
                value = AssessmentValue(assessment=new_assessment, criterion=criterion,
                                        value=score_map[criterion.pk])
                value.full_clean()
                value.save()
        QuizGradeImport.objects.create(attempt=attempt, assessment=new_assessment, imported_by=teacher)
        if status == Assessment.COMPLETE:
            created_complete += 1
        else:
            created_draft += 1
    return created_complete, created_draft
