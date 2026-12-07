from django.contrib import admin
from .models import (Assessment, AssessmentValue, CompetencyProfile, Criterion,
                     Student, StudentGroup)


@admin.register(StudentGroup)
class StudentGroupAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "created_by")
    search_fields = ("code", "name")


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("display_name", "code", "group")
    list_filter = ("group",)


@admin.register(CompetencyProfile)
class CompetencyProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "discipline", "version", "created_by")


@admin.register(Criterion)
class CriterionAdmin(admin.ModelAdmin):
    list_display = ("name", "profile", "direction", "minimum", "maximum", "target")
    list_filter = ("profile",)


@admin.register(Assessment)
class AssessmentAdmin(admin.ModelAdmin):
    list_display = ("student", "profile", "status", "created_at", "created_by")
    list_filter = ("status",)


@admin.register(AssessmentValue)
class AssessmentValueAdmin(admin.ModelAdmin):
    list_display = ("assessment", "criterion", "value")

from .models import AnalysisRun


@admin.register(AnalysisRun)
class AnalysisRunAdmin(admin.ModelAdmin):
    list_display = ("id", "group", "profile", "created_by", "created_at")
    list_filter = ("created_at",)
    readonly_fields = ("group", "profile", "created_by", "source_snapshot", "result_snapshot", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


from .models import StudentAccess


@admin.register(StudentAccess)
class StudentAccessAdmin(admin.ModelAdmin):
    list_display = ("user", "student", "created_by", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("user__username", "student__display_name", "student__code")
    readonly_fields = ("user", "student", "created_by", "is_active", "created_at")

    def has_add_permission(self, request):
        return False  # Provision only via the teacher-facing verified workflow.

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

from .models import CompetencyQuiz, QuizQuestion, QuizAttempt, QuizGradeImport

@admin.register(CompetencyQuiz)
class CompetencyQuizAdmin(admin.ModelAdmin):
    list_display = ("title", "group", "profile", "criterion", "created_by", "is_published", "is_open")
    list_filter = ("is_published", "is_open")
    readonly_fields = ("title", "description", "group", "profile", "criterion",
                       "created_by", "is_published", "is_open", "created_at", "published_at")
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(QuizQuestion)
class QuizQuestionAdmin(admin.ModelAdmin):
    list_display = ("quiz", "order", "text")
    readonly_fields = ("quiz", "text", "options", "correct_index", "order")
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = ("quiz", "student", "correct_count", "total_count", "percentage", "submitted_at")
    readonly_fields = ("quiz", "student", "answers", "correct_count", "total_count",
                       "percentage", "criterion_score", "submitted_at")
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(QuizGradeImport)
class QuizGradeImportAdmin(admin.ModelAdmin):
    list_display = ("attempt", "assessment", "imported_by", "imported_at")
    readonly_fields = ("attempt", "assessment", "imported_by", "imported_at")
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
