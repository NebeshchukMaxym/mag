"""Separate teacher and student roles at the server boundary."""
from functools import wraps
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from .models import StudentAccess


def teacher_only(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if StudentAccess.objects.filter(user_id=request.user.pk).exists():
            if request.resolver_match and request.resolver_match.url_name == "dashboard":
                return redirect("student_portal")
            return HttpResponseForbidden("Цей розділ доступний лише викладачу.")
        return view(request, *args, **kwargs)
    return wrapper


def student_only(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        access = (StudentAccess.objects.select_related("student", "student__group")
                  .filter(user_id=request.user.pk, is_active=True).first())
        if access is None:
            return HttpResponseForbidden("Студентський кабінет недоступний для цього облікового запису.")
        if access.student.group.created_by_id != access.created_by_id:
            return HttpResponseForbidden("Невірно налаштовані права доступу.")
        request.student_access = access
        return view(request, *args, **kwargs)
    return wrapper
