"""Stage 1: data collection and validation, before ranking algorithms."""
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class StudentGroup(models.Model):
    name = models.CharField("Назва групи", max_length=120)
    code = models.CharField("Код групи", max_length=30)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="student_groups", verbose_name="Викладач")
    created_at = models.DateTimeField("Створено", auto_now_add=True)
    is_archived = models.BooleanField("В архіві", default=False)

    class Meta:
        verbose_name = "Навчальна група"
        verbose_name_plural = "Навчальні групи"
        constraints = [models.UniqueConstraint(fields=["created_by", "code"], name="uniq_teacher_group_code")]
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.name}"


class Student(models.Model):
    group = models.ForeignKey(StudentGroup, on_delete=models.PROTECT, related_name="students",
                              verbose_name="Навчальна група")
    display_name = models.CharField("ПІБ або умовне ім'я", max_length=150)
    code = models.CharField("Ідентифікатор студента", max_length=30)
    created_at = models.DateTimeField(auto_now_add=True)
    is_archived = models.BooleanField("В архіві", default=False)

    class Meta:
        verbose_name = "Студент"
        verbose_name_plural = "Студенти"
        constraints = [models.UniqueConstraint(fields=["group", "code"], name="uniq_student_code_in_group")]
        ordering = ["display_name"]

    def __str__(self):
        return f"{self.display_name} ({self.group.code})"


class CompetencyProfile(models.Model):
    name = models.CharField("Назва профілю", max_length=150)
    discipline = models.CharField("Навчальна дисципліна", max_length=150)
    version = models.PositiveIntegerField("Версія", default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="competency_profiles", verbose_name="Автор")
    created_at = models.DateTimeField(auto_now_add=True)
    is_archived = models.BooleanField("В архіві", default=False)

    class Meta:
        verbose_name = "Профіль компетенцій"
        verbose_name_plural = "Профілі компетенцій"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} · v{self.version}"


class Criterion(models.Model):
    BENEFIT = "benefit"
    COST = "cost"
    DIRECTION_CHOICES = [(BENEFIT, "Більше — краще"), (COST, "Менше — краще")]
    profile = models.ForeignKey(CompetencyProfile, on_delete=models.PROTECT, related_name="criteria",
                                verbose_name="Профіль компетенцій")
    name = models.CharField("Назва критерію", max_length=150)
    unit = models.CharField("Одиниця вимірювання", max_length=30, default="бали")
    minimum = models.DecimalField("Мінімум", max_digits=10, decimal_places=2, default=Decimal("0"))
    maximum = models.DecimalField("Максимум", max_digits=10, decimal_places=2, default=Decimal("100"))
    target = models.DecimalField("Цільове значення", max_digits=10, decimal_places=2,
                                 null=True, blank=True)
    direction = models.CharField("Напрям", max_length=7, choices=DIRECTION_CHOICES, default=BENEFIT)
    order = models.PositiveIntegerField("Порядок", default=0)

    class Meta:
        verbose_name = "Критерій"
        verbose_name_plural = "Критерії"
        ordering = ["order", "pk"]
        constraints = [models.UniqueConstraint(fields=["profile", "name"], name="uniq_criterion_profile_name")]

    def clean(self):
        super().clean()
        errors = {}
        if self.minimum is not None and self.maximum is not None and self.minimum >= self.maximum:
            errors["maximum"] = "Максимум має бути більшим за мінімум."
        if (self.target is not None and self.minimum is not None and self.maximum is not None
                and not self.minimum <= self.target <= self.maximum):
            errors["target"] = "Цільове значення має бути в межах шкали."
        if self.profile_id and (self.profile.assessments.exists() or self.profile.analysis_runs.exists()):
            if self.pk is None:
                raise ValidationError("Профіль уже використано; створення нових критеріїв заборонене.")
            old = Criterion.objects.get(pk=self.pk)
            locked_fields = ("name", "unit", "minimum", "maximum", "target", "direction", "order", "profile_id")
            if any(getattr(self, f) != getattr(old, f) for f in locked_fields):
                raise ValidationError("Профіль уже використано; створіть нову версію для зміни критеріїв.")
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name


class Assessment(models.Model):
    DRAFT, COMPLETE = "draft", "completed"
    STATUS_CHOICES = [(DRAFT, "Чернетка"), (COMPLETE, "Завершено")]
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="assessments",
                                verbose_name="Студент")
    profile = models.ForeignKey(CompetencyProfile, on_delete=models.PROTECT, related_name="assessments",
                                verbose_name="Профіль компетенцій")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="assessments", verbose_name="Викладач")
    status = models.CharField("Статус", max_length=9, choices=STATUS_CHOICES, default=DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Оцінювання"
        verbose_name_plural = "Оцінювання"
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        if self.student_id and self.created_by_id and self.student.group.created_by_id != self.created_by_id:
            raise ValidationError("Група студента не належить цьому викладачу.")
        if self.profile_id and self.created_by_id and self.profile.created_by_id != self.created_by_id:
            raise ValidationError("Профіль не належить цьому викладачу.")

    def __str__(self):
        return f"{self.student.display_name}: {self.profile.name} [{self.get_status_display()}]"


class AssessmentValue(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="values",
                                   verbose_name="Оцінювання")
    criterion = models.ForeignKey(Criterion, on_delete=models.PROTECT, related_name="scores",
                                  verbose_name="Критерій")
    value = models.DecimalField("Значення", max_digits=10, decimal_places=2)

    class Meta:
        verbose_name = "Значення критерію"
        verbose_name_plural = "Значення критеріїв"
        constraints = [models.UniqueConstraint(fields=["assessment", "criterion"], name="uniq_score_assessment_criterion")]

    def clean(self):
        super().clean()
        if not (self.assessment_id and self.criterion_id) or self.value is None:
            return
        if self.criterion.profile_id != self.assessment.profile_id:
            raise ValidationError("Критерій не належить профілю цього оцінювання.")
        if not self.criterion.minimum <= self.value <= self.criterion.maximum:
            raise ValidationError({"value": "Значення виходить за межі шкали критерію."})

    def __str__(self):
        return f"{self.criterion.name}: {self.value}"


class AnalysisRun(models.Model):
    """Immutable calculation snapshot, not a replacement for original assessments."""
    group = models.ForeignKey(StudentGroup, on_delete=models.PROTECT, related_name="analysis_runs",
                              verbose_name="Навчальна група")
    profile = models.ForeignKey(CompetencyProfile, on_delete=models.PROTECT,
                                related_name="analysis_runs", verbose_name="Профіль")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="analysis_runs", verbose_name="Викладач")
    source_snapshot = models.JSONField("Вхідні дані й методика")
    result_snapshot = models.JSONField("Підсумкові та проміжні результати")
    created_at = models.DateTimeField("Дата аналізу", auto_now_add=True)

    class Meta:
        verbose_name = "Аналіз компетенцій"
        verbose_name_plural = "Аналізи компетенцій"
        ordering = ["-created_at", "-pk"]

    def clean(self):
        super().clean()
        if self.created_by_id:
            if self.group_id and self.group.created_by_id != self.created_by_id:
                raise ValidationError("Чужа навчальна група.")
            if self.profile_id and self.profile.created_by_id != self.created_by_id:
                raise ValidationError("Чужий профіль компетенцій.")

    def __str__(self):
        return f"Аналіз #{self.pk or 'new'}: {self.group.code} / {self.profile.name}"


class StudentAccess(models.Model):
    """One student identity per account; never grant teacher rights to student accounts."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                related_name="student_access", verbose_name="Обліковий запис")
    student = models.OneToOneField(Student, on_delete=models.PROTECT,
                                   related_name="login_access", verbose_name="Студент")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="provisioned_students", verbose_name="Викладач")
    is_active = models.BooleanField("Доступ дозволено", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Доступ студента"
        verbose_name_plural = "Доступи студентів"

    def clean(self):
        super().clean()
        if self.student_id and self.created_by_id and self.student.group.created_by_id != self.created_by_id:
            raise ValidationError("Викладач може надавати доступ лише власним студентам.")
        if self.user_id and (self.user.is_staff or self.user.is_superuser):
            raise ValidationError("Не можна прив'язати адміністратора до студентського кабінету.")
        if self.user_id and self.created_by_id and self.user_id == self.created_by_id:
            raise ValidationError("Акаунт викладача не може бути студентським.")

    def __str__(self):
        return f"{self.user.username} → {self.student.display_name}"


class CompetencyQuiz(models.Model):
    """Published quizzes and their items are immutable; availability can be toggled."""
    title = models.CharField("Назва тесту", max_length=180)
    description = models.TextField("Інструкція", blank=True)
    group = models.ForeignKey(StudentGroup, on_delete=models.PROTECT, related_name="quizzes")
    profile = models.ForeignKey(CompetencyProfile, on_delete=models.PROTECT, related_name="quizzes")
    criterion = models.ForeignKey(Criterion, on_delete=models.PROTECT, related_name="quizzes")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="competency_quizzes")
    time_limit_minutes = models.PositiveSmallIntegerField("Час на тест, хв (0 — без обмеження)", default=0)
    is_published = models.BooleanField("Опубліковано", default=False)
    is_open = models.BooleanField("Доступний для проходження", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Тест компетенцій"
        verbose_name_plural = "Тести компетенцій"

    def clean(self):
        super().clean()
        if self.created_by_id:
            if self.group_id and self.group.created_by_id != self.created_by_id:
                raise ValidationError("Група належить іншому викладачу.")
            if self.profile_id and self.profile.created_by_id != self.created_by_id:
                raise ValidationError("Профіль належить іншому викладачу.")
        if self.criterion_id:
            if self.profile_id and self.criterion.profile_id != self.profile_id:
                raise ValidationError("Критерій не належить вибраному профілю.")
            if self.criterion.direction != Criterion.BENEFIT:
                raise ValidationError("Тестовий бал можна пов’язати лише з критерієм «більше — краще».")

    def __str__(self):
        return self.title


class QuizQuestion(models.Model):
    quiz = models.ForeignKey(CompetencyQuiz, on_delete=models.PROTECT, related_name="questions")
    text = models.TextField("Питання")
    options = models.JSONField("Чотири варіанти відповідей")
    correct_index = models.PositiveSmallIntegerField("Номер правильної відповіді (0–3)")
    difficulty = models.CharField("Складність", max_length=8, default="medium",
        choices=[("easy", "Базова"), ("medium", "Середня"), ("hard", "Висока")])
    order = models.PositiveIntegerField("Порядок", default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "Тестове питання"
        verbose_name_plural = "Тестові питання"

    def clean(self):
        super().clean()
        if self.quiz_id and self.quiz.is_published:
            raise ValidationError("Опубліковані запитання змінювати заборонено.")
        if not isinstance(self.options, list) or len(self.options) != 4 or any(
            not isinstance(item, str) or not item.strip() for item in self.options
        ):
            raise ValidationError("Потрібно вказати чотири непорожні варіанти відповідей.")
        if self.correct_index not in range(4):
            raise ValidationError("Оберіть одну правильну відповідь від 1 до 4.")

    def __str__(self):
        return self.text[:80]


class QuizAttempt(models.Model):
    """One immutable graded submission per student and quiz."""
    quiz = models.ForeignKey(CompetencyQuiz, on_delete=models.PROTECT, related_name="attempts")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="quiz_attempts")
    answers = models.JSONField("Відповіді (ідентифікатор питання → індекс)")
    correct_count = models.PositiveIntegerField()
    total_count = models.PositiveIntegerField()
    percentage = models.DecimalField(max_digits=5, decimal_places=2)
    criterion_score = models.DecimalField(max_digits=10, decimal_places=2)
    submitted_at = models.DateTimeField(auto_now_add=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    question_order = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "Спроба тестування"
        verbose_name_plural = "Спроби тестування"
        ordering = ["-submitted_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["quiz", "student"], name="uniq_quiz_attempt_per_student")]

    def clean(self):
        super().clean()
        if self.quiz_id and self.student_id and self.student.group_id != self.quiz.group_id:
            raise ValidationError("Студент не належить групі цього тесту.")


class QuizGradeImport(models.Model):
    """Traceability and replay protection for transferring attempts to assessments."""
    attempt = models.OneToOneField(QuizAttempt, on_delete=models.PROTECT,
                                   related_name="grade_import")
    assessment = models.ForeignKey(Assessment, on_delete=models.PROTECT,
                                   related_name="quiz_imports")
    imported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Перенесення результату тесту"
        verbose_name_plural = "Перенесення результатів тестів"


class QuizSession(models.Model):
    """Server-stored first start; unique per student and quiz (no timer reset on reload)."""
    quiz = models.ForeignKey(CompetencyQuiz, on_delete=models.PROTECT, related_name="sessions")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="quiz_sessions")
    started_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["quiz", "student"], name="uniq_quiz_session_student")]


class AuditEvent(models.Model):
    """Minimal activity record: no grades, passwords, answer text, IP or raw requests."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                              related_name="competency_audit_events")
    action = models.CharField(max_length=48)
    entity = models.CharField(max_length=48)
    entity_id = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="audit_owner_date_idx")]


# Stages 17–22. Existing entities and saved assessments remain unchanged.
class ExpertPanel(models.Model):
    """Collect independent judgments without mutating historical AHP analyses."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='expert_panels')
    profile = models.ForeignKey(CompetencyProfile, on_delete=models.PROTECT, related_name='expert_panels')
    title = models.CharField('Назва експертної групи', max_length=180)
    criteria_snapshot = models.JSONField(default=list)  # immutable IDs/names/order for reproducibility
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.profile_id and self.owner_id and self.profile.created_by_id != self.owner_id:
            raise ValidationError('Експертна група може використовувати лише власний профіль.')

    def __str__(self):
        return self.title


class PanelExpert(models.Model):
    panel = models.ForeignKey(ExpertPanel, on_delete=models.CASCADE, related_name='experts')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='panel_invitations')
    matrix = models.JSONField(null=True, blank=True)
    cr = models.FloatField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['panel', 'user'], name='uniq_ahp_panel_expert')]

    def clean(self):
        if self.user_id and StudentAccess.objects.filter(user_id=self.user_id).exists():
            raise ValidationError('Студент не може бути експертом цієї панелі.')


class CompetencyArea(models.Model):
    """Profile-specific competence hierarchy, separate from existing criterion scales."""
    profile = models.ForeignKey(CompetencyProfile, on_delete=models.PROTECT, related_name='competency_areas')
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='children')
    name = models.CharField('Компетенція', max_length=150)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'pk']
        constraints = [models.UniqueConstraint(fields=['profile', 'name'], name='uniq_area_profile_name')]

    def clean(self):
        if self.parent_id:
            if self.pk and self.parent_id == self.pk:
                raise ValidationError('Компетенція не може бути власним батьківським вузлом.')
            if self.profile_id and self.parent.profile_id != self.profile_id:
                raise ValidationError('Батьківська компетенція має належати тому самому профілю.')
            seen = {self.pk}
            ancestor = self.parent
            while ancestor is not None:
                if ancestor.pk in seen:
                    raise ValidationError('Цикл у дереві компетенцій заборонено.')
                seen.add(ancestor.pk)
                ancestor = ancestor.parent


class CriterionArea(models.Model):
    criterion = models.OneToOneField(Criterion, on_delete=models.CASCADE, related_name='area_mapping')
    area = models.ForeignKey(CompetencyArea, on_delete=models.CASCADE, related_name='criterion_links')

    def clean(self):
        if self.criterion_id and self.area_id and self.criterion.profile_id != self.area.profile_id:
            raise ValidationError('Критерій і компетенція мають належати одному профілю.')


class DataImportBatch(models.Model):
    """Replay guard for completed uploads; rows are validated before batch creation."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='data_import_batches')
    kind = models.CharField(max_length=20)
    digest = models.CharField(max_length=64)
    count = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner', 'kind', 'digest'], name='uniq_import_fingerprint')]
        ordering = ['-created_at']
