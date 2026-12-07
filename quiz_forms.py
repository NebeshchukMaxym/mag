"""Form validation of quiz ownership and complete answer sets."""
from django import forms
from django.core.exceptions import ValidationError
from .models import CompetencyQuiz, CompetencyProfile, Criterion, StudentGroup


class QuizCreateForm(forms.ModelForm):
    class Meta:
        model = CompetencyQuiz
        fields = ["title", "description", "group", "profile", "criterion", "time_limit_minutes"]
        labels = {"title": "Назва тесту", "description": "Інструкція", "group": "Навчальна група", "profile": "Профіль компетенцій", "criterion": "Критерій", "time_limit_minutes": "Час на виконання (хвилини, 0 — без обмеження)"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, teacher, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].queryset = StudentGroup.objects.filter(created_by=teacher, is_archived=False)
        self.fields["profile"].queryset = CompetencyProfile.objects.filter(created_by=teacher, is_archived=False)
        self.fields["criterion"].queryset = Criterion.objects.filter(
            profile__created_by=teacher, profile__is_archived=False, direction=Criterion.BENEFIT
        ).select_related("profile")
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["time_limit_minutes"].required = False
        self.fields["time_limit_minutes"].min_value = 0
        self.fields["time_limit_minutes"].max_value = 180
        self.fields["criterion"].help_text = "Оберіть критерій із вказаного профілю та напрямом «більше — краще»."

    def clean_time_limit_minutes(self):
        val = self.cleaned_data.get("time_limit_minutes") or 0
        if val > 180:
            raise ValidationError("Оберіть значення від 0 до 180 хвилин.")
        return val

    def clean(self):
        values = super().clean()
        criterion, profile = values.get("criterion"), values.get("profile")
        if criterion and profile and criterion.profile_id != profile.pk:
            self.add_error("criterion", "Критерій має належати вибраному профілю.")
        return values


class QuizQuestionForm(forms.Form):
    text = forms.CharField(label="Текст питання", widget=forms.Textarea(attrs={"rows": 3}))
    option_0 = forms.CharField(label="Варіант 1")
    option_1 = forms.CharField(label="Варіант 2")
    option_2 = forms.CharField(label="Варіант 3")
    option_3 = forms.CharField(label="Варіант 4")
    difficulty = forms.ChoiceField(label="Складність питання", required=False, initial="medium", choices=[
        ("easy", "Базова"), ("medium", "Середня"), ("hard", "Висока")])
    correct_index = forms.TypedChoiceField(
        label="Правильна відповідь", coerce=int,
        choices=[(i, f"Варіант {i + 1}") for i in range(4)],
    )

    def clean_difficulty(self):
        return self.cleaned_data.get("difficulty") or "medium"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-control")


class QuizTakeForm(forms.Form):
    def __init__(self, questions, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.questions = list(questions)
        for q in self.questions:
            self.fields[f"question_{q.pk}"] = forms.TypedChoiceField(
                label=q.text, coerce=int,
                choices=[(i, text) for i, text in enumerate(q.options)],
                widget=forms.RadioSelect,
                error_messages={"required": "Дайте відповідь на це питання."},
            )

    def clean(self):
        values = super().clean()
        if not self.questions:
            raise ValidationError("Тест не містить питань.")
        return values
