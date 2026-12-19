from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _

from .models import LANG_CHOICES, ContactInquiry, Review, Role, Subject, TutorProfile, User

LANG_OPTS = [("en", "English"), ("kk", "Қазақша"), ("ru", "Русский")]


class CsvMultiField(forms.MultipleChoiceField):
    widget = forms.CheckboxSelectMultiple


class RegisterForm(forms.ModelForm):
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput, min_length=6)
    role = forms.ChoiceField(label=_("I want to"), choices=[(Role.STUDENT, _("Learn")), (Role.TUTOR, _("Teach"))],
                             widget=forms.RadioSelect, initial=Role.STUDENT)

    class Meta:
        model = User
        fields = ["full_name", "username", "email"]
        labels = {"username": _("Username")}

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(_("An account with this email already exists."))
        return email


class LoginForm(AuthenticationForm):
    error_messages = {
        "invalid_login": _("Wrong username or password."),
        "inactive": _("This account is inactive."),
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_banned:
            raise forms.ValidationError(_("Your account has been suspended. Contact support."), code="banned")


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "email", "university", "avatar", "monthly_goal_hours"]
        widgets = {"avatar": forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"})}


class NotificationPrefsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["notify_bookings", "notify_messages", "notify_reviews", "notify_system"]


class TutorProfileForm(forms.ModelForm):
    languages_list = CsvMultiField(label=_("Teaching languages"), choices=LANG_OPTS)
    levels_list = CsvMultiField(label=_("Levels you teach"), choices=TutorProfile.LEVELS, required=False)

    class Meta:
        model = TutorProfile
        fields = ["subject", "extra_subjects", "major", "experience_years", "hourly_rate", "bio", "teaching_style",
                  "delivery", "offers_trial", "offers_packages", "meeting_location", "meeting_link", "certificate"]
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 4}), "teaching_style": forms.Textarea(attrs={"rows": 3}),
            "extra_subjects": forms.CheckboxSelectMultiple,
            "certificate": forms.ClearableFileInput(attrs={"accept": ".pdf,image/png,image/jpeg"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].required = True
        if self.instance and self.instance.pk:
            self.initial["languages_list"] = self.instance.lang_list
            self.initial["levels_list"] = [k for k, _l in self.instance.level_list]

    def save(self, commit=True):
        tp = super().save(commit=False)
        tp.languages = ",".join(self.cleaned_data["languages_list"])
        tp.levels = ",".join(self.cleaned_data.get("levels_list") or [])
        if commit:
            tp.save()
            self.save_m2m()
        return tp


class BookingForm(forms.Form):
    slot = forms.DateTimeField(label=_("Time slot"), input_formats=["%Y-%m-%dT%H:%M"])
    duration = forms.TypedChoiceField(coerce=int, initial=60, choices=[(60, "60"), (90, "90")])
    package = forms.ChoiceField(initial="SINGLE", choices=[("SINGLE", "1"), ("PACK4", "4"), ("PACK8", "8")])
    trial = forms.BooleanField(required=False)
    delivery = forms.ChoiceField(choices=[("ONLINE", _("Online")), ("INPERSON", _("In-person campus meetup"))])
    goal = forms.CharField(label=_("Topic or goal"), max_length=600, required=False, widget=forms.Textarea(attrs={"rows": 3}))


class ReviewForm(forms.ModelForm):
    rating = forms.TypedChoiceField(label=_("Rating"), coerce=int, choices=[(i, str(i)) for i in range(5, 0, -1)],
                                    widget=forms.RadioSelect)
    tag_list = CsvMultiField(label=_("What stood out?"), choices=Review.TAGS, required=False)

    class Meta:
        model = Review
        fields = ["rating", "comment"]
        widgets = {"comment": forms.Textarea(attrs={"rows": 4, "maxlength": 1000})}


class RescheduleForm(forms.Form):
    new_time = forms.DateTimeField(label=_("New date and time"), input_formats=["%Y-%m-%dT%H:%M"],
                                   widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    reason = forms.CharField(label=_("Reason"), max_length=300)


class ResourceForm(forms.Form):
    file = forms.FileField(label=_("File"))


class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactInquiry
        fields = ["name", "email", "kind", "session_code", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 5, "maxlength": 3000})}


# ---- Admin ops forms ----
class AdminUserForm(forms.ModelForm):
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput, required=False,
                               help_text=_("Leave empty to keep the current password."))

    class Meta:
        model = User
        fields = ["username", "full_name", "email", "role", "university", "is_banned"]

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
        fields = ["code", "name_en", "name_kk", "name_ru", "category", "icon"]
