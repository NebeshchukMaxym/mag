"""Accounts are provisioned by teachers, never through public self-registration."""
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm


class StudentAccountCreateForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class StudentPasswordResetForm(forms.Form):
    password1 = forms.CharField(label="Новий пароль", strip=False, widget=forms.PasswordInput(attrs={"class":"form-control"}))
    password2 = forms.CharField(label="Підтвердження", strip=False, widget=forms.PasswordInput(attrs={"class":"form-control"}))

    def __init__(self, user, *args, **kwargs):
        self.account_user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError
        cleaned = super().clean()
        pwd1 = cleaned.get("password1")
        if pwd1 and cleaned.get("password2") and pwd1 != cleaned["password2"]:
            self.add_error("password2", "Паролі не збігаються.")
        elif pwd1:
            try:
                validate_password(pwd1, self.account_user)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned
