from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _

from .models import Review, Role, Session, Subject, TutorProfile, User


class RegisterForm(forms.ModelForm):
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput, min_length=4)
    role = forms.ChoiceField(label=_("I am a"), choices=[(Role.STUDENT, _("Student")), (Role.TUTOR, _("Tutor"))])

    class Meta:
        model = User
        fields = ["username", "full_name", "email"]
        labels = {"username": _("Username")}


class LoginForm(AuthenticationForm):
    error_messages = {
        "invalid_login": _("Wrong username or password."),
        "inactive": _("This account is inactive."),
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_banned:
            raise forms.ValidationError(_("Your account has been banned."), code="banned")


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email"]


class TutorProfileForm(forms.ModelForm):
    class Meta:
        model = TutorProfile
        fields = ["subject", "hourly_rate", "bio", "avatar", "certificate"]
        widgets = {"bio": forms.Textarea(attrs={"rows": 4})}


class BookingForm(forms.ModelForm):
    class Meta:
        model = Session
        fields = ["scheduled_at", "duration_minutes"]
        widgets = {"scheduled_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}


class ReviewForm(forms.ModelForm):
    rating = forms.TypedChoiceField(label=_("Rating"), coerce=int,
                                    choices=[(i, "★" * i) for i in range(5, 0, -1)])

    class Meta:
        model = Review
        fields = ["rating", "comment"]
        widgets = {"comment": forms.Textarea(attrs={"rows": 3})}


# ---- Admin panel forms ----
class AdminUserForm(forms.ModelForm):
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput, required=False,
                               help_text=_("Leave empty to keep the current password."))

    class Meta:
        model = User
        fields = ["username", "full_name", "email", "role", "is_banned"]

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data.get("password"):
            user.set_password(self.cleaned_data["password"])
        elif not user.pk:
            user.set_unusable_password()
        if commit:
            user.save()
        return user


class AdminSubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ["code", "name_en", "name_kk", "name_ru"]


class AdminTutorForm(forms.ModelForm):
    class Meta:
        model = TutorProfile
        fields = ["user", "subject", "hourly_rate", "bio", "avatar", "certificate", "approval_status"]
        widgets = {"bio": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = User.objects.filter(role__name=Role.TUTOR)
