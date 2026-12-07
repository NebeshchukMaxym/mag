from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from .models import Assessment, AssessmentValue, CompetencyProfile, Criterion, Student, StudentGroup


class StyledForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class StudentGroupForm(StyledForm):
    class Meta:
        model = StudentGroup
        fields = ["name", "code"]


class StudentForm(StyledForm):
    class Meta:
        model = Student
        fields = ["display_name", "code"]


class ProfileForm(StyledForm):
    class Meta:
        model = CompetencyProfile
        fields = ["name", "discipline"]


class CriterionForm(StyledForm):
    class Meta:
        model = Criterion
        fields = ["name", "unit", "minimum", "maximum", "direction", "target"]
        widgets = {
            "minimum": forms.NumberInput(attrs={"step": "0.01"}),
            "maximum": forms.NumberInput(attrs={"step": "0.01"}),
            "target": forms.NumberInput(attrs={"step": "0.01"}),
        }


class AssessmentStartForm(StyledForm):
    class Meta:
        model = Assessment
        fields = ["student", "profile"]

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = Student.objects.filter(
            group__created_by=user, is_archived=False, group__is_archived=False
        ).select_related("group")
        self.fields["profile"].queryset = CompetencyProfile.objects.filter(
            created_by=user, criteria__isnull=False
        ).distinct()


class AssessmentScoresForm(forms.Form):
    def __init__(self, criteria, existing=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        existing = existing or {}
        self.criteria = list(criteria)
        for criterion in self.criteria:
            self.fields[f"score_{criterion.pk}"] = forms.DecimalField(
                label=f"{criterion.name} ({criterion.unit}; {criterion.minimum}–{criterion.maximum})",
                max_digits=10, decimal_places=2, min_value=criterion.minimum,
                max_value=criterion.maximum, initial=existing.get(criterion.pk),
                widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            )

    def clean(self):
        cleaned = super().clean()
        if not self.criteria:
            raise ValidationError("Профіль не містить критеріїв.")
        return cleaned


class AnalysisSelectionForm(forms.Form):
    group = forms.ModelChoiceField(queryset=StudentGroup.objects.none(), label="Навчальна група",
                                   widget=forms.Select(attrs={"class": "form-control"}))
    profile = forms.ModelChoiceField(queryset=CompetencyProfile.objects.none(), label="Профіль компетенцій",
                                     widget=forms.Select(attrs={"class": "form-control"}))

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].queryset = StudentGroup.objects.filter(created_by=user, is_archived=False)
        self.fields["profile"].queryset = CompetencyProfile.objects.filter(
            created_by=user, criteria__isnull=False
        ).distinct()


class AHPComparisonForm(forms.Form):
    v = forms.ChoiceField(
        label="Параметр компромісу VIKOR (v)",
        choices=[("0.25", "0,25"), ("0.5", "0,50"), ("0.75", "0,75")],
        initial="0.5", widget=forms.Select(attrs={"class": "form-control"}),
    )

    def __init__(self, criteria, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.criteria = list(criteria)
        for i, left in enumerate(self.criteria):
            for right in self.criteria[i + 1:]:
                self.fields[f"pair_{left.pk}_{right.pk}"] = forms.DecimalField(
                    label=f"«{left.name}» відносно «{right.name}»",
                    min_value=Decimal("0.111111"), max_value=Decimal("9"),
                    max_digits=10, decimal_places=6, initial=Decimal("1.000000"),
                    help_text="1 — однакова важливість; >1 — перший критерій важливіший; <1 — другий.",
                    widget=forms.NumberInput(attrs={"class": "form-control", "step": "any"}),
                )
        self.order_fields([name for name in self.fields if name != "v"] + ["v"])

    def pairwise_matrix(self):
        count = len(self.criteria)
        result = [[1.0 if i == j else 0.0 for j in range(count)] for i in range(count)]
        for i, left in enumerate(self.criteria):
            for j in range(i + 1, count):
                right = self.criteria[j]
                rating = float(self.cleaned_data[f"pair_{left.pk}_{right.pk}"])
                result[i][j] = rating
                result[j][i] = 1.0 / rating
        return result
