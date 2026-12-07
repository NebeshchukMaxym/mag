"""Stage 6: teacher-controlled provisioning and a student-only dashboard."""
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from .models import Student, StudentAccess
from .permissions import teacher_only, student_only
from .stage6_forms import StudentAccountCreateForm, StudentPasswordResetForm
from .student_service import build_student_context
from .audit_service import log_event


def owned_student(request, group_pk, pk):
    return get_object_or_404(Student.objects.select_related("group"), pk=pk, group_id=group_pk,
                             group__created_by_id=request.user.pk)


@teacher_only
@require_http_methods(["GET", "POST"])
def student_account(request, group_pk, pk):
    student = owned_student(request, group_pk, pk)
    existing = StudentAccess.objects.select_related("user").filter(student=student).first()
    form = StudentAccountCreateForm(request.POST or None) if existing is None else None
    if request.method == "POST" and existing is None and form.is_valid():
        with transaction.atomic():
            user = form.save(commit=False)
            user.is_staff = False
            user.is_superuser = False
            user.save()
            access = StudentAccess(user=user, student=student, created_by=request.user)
            access.full_clean()
            access.save()
            log_event(request.user, request.user, "student_account_created", "student", student.pk)
        messages.success(request, "Студентський доступ створено. Передайте логін і пароль приватно.")
        return redirect("student_account", group_pk=group_pk, pk=pk)
    return render(request, "assessment/student_account.html", {"student": student,
                    "access": existing, "form": form})


@teacher_only
@require_POST
def student_account_toggle(request, group_pk, pk):
    student = owned_student(request, group_pk, pk)
    access = get_object_or_404(StudentAccess.objects.select_related("user"),
                               student=student, created_by=request.user)
    with transaction.atomic():
        access.is_active = not access.is_active
        access.save(update_fields=["is_active"])
        access.user.is_active = access.is_active
        access.user.save(update_fields=["is_active"])
        log_event(request.user, request.user, "student_account_access", "student", student.pk)
    messages.info(request, "Доступ студента змінено.")
    return redirect("student_account", group_pk=group_pk, pk=pk)


@teacher_only
@require_http_methods(["GET", "POST"])
def student_account_password(request, group_pk, pk):
    student = owned_student(request, group_pk, pk)
    access = get_object_or_404(StudentAccess.objects.select_related("user"),
                               student=student, created_by=request.user)
    form = StudentPasswordResetForm(access.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        access.user.set_password(form.cleaned_data["password1"])
        access.user.save(update_fields=["password"])
        log_event(request.user, request.user, "student_password_changed", "student", student.pk)
        messages.success(request, "Пароль змінено. Передайте новий пароль студенту приватно.")
        return redirect("student_account", group_pk=group_pk, pk=pk)
    return render(request, "assessment/student_password.html", {"student": student, "form": form})


@student_only
@require_http_methods(["GET"])
def student_portal(request):
    context = build_student_context(request.student_access.student)
    return render(request, "assessment/student_portal.html", context)
