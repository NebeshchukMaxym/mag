"""Form validation for expert panels, competence hierarchy, and imports."""
from django import forms
from .models import CompetencyArea, CompetencyProfile, ExpertPanel


class PanelCreateForm(forms.ModelForm):
    class Meta:
        model = ExpertPanel
        fields = ['title', 'profile']

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['profile'].queryset = CompetencyProfile.objects.filter(created_by=user, is_archived=False)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class AreaCreateForm(forms.ModelForm):
    class Meta:
        model = CompetencyArea
        fields = ['name', 'description', 'parent']
        labels = {'name': 'Назва компетенції', 'description': 'Опис', 'parent': 'Батьківська компетенція'}

    def __init__(self, profile, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.profile = profile
        self.fields['parent'].queryset = CompetencyArea.objects.filter(profile=profile)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class ImportUploadForm(forms.Form):
    KIND = [('groups', 'Навчальні групи'), ('students', 'Студенти'),
            ('scores', 'Повні оцінювання'), ('questions', 'Тестові питання')]
    kind = forms.ChoiceField(label='Тип імпорту', choices=KIND,
                             widget=forms.Select(attrs={'class': 'form-control'}))
    file = forms.FileField(label='CSV або XLSX (максимум 1 МБ)')


class PanelInviteForm(forms.Form):
    username = forms.CharField(label='Логін запрошеного викладача', max_length=150,
                               widget=forms.TextInput(attrs={'class': 'form-control'}))
