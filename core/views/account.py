from django.conf import settings as dj_settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from ..forms import LoginForm, NotificationPrefsForm, ProfileForm, RegisterForm, TutorProfileForm
from ..models import Availability, Role, Session, TutorProfile, notify
from .common import admins

LANG_COOKIE = "django_language"


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    initial = {"role": Role.TUTOR} if request.GET.get("role") == "tutor" else {}
    form = RegisterForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.set_password(form.cleaned_data["password"])
        user.role, _c = Role.objects.get_or_create(name=form.cleaned_data["role"])
        user.preferred_lang = request.COOKIES.get(LANG_COOKIE, "en")
        user.save()
        if user.is_tutor:
            TutorProfile.objects.create(user=user, languages=user.preferred_lang)
            for a in admins():
                notify(a, gettext_lazy("New tutor application"), (gettext_lazy("%(name)s signed up as a tutor."), {"name": str(user)}),
                       "VERIFY", "/admin-panel/verification/")
        login(request, user)
        messages.success(request, _("Welcome to TutorFind!"))
        return redirect("settings" if user.is_tutor else "dashboard")
    return render(request, "core/register.html", {"form": form})


class TutorLoginView(LoginView):
    template_name = "core/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["demo"] = dj_settings.DEBUG
        return ctx

    def form_valid(self, form):
        resp = super().form_valid(form)
        resp.set_cookie(LANG_COOKIE, form.get_user().preferred_lang, max_age=365 * 24 * 3600, samesite="Lax")
        return resp


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, _("You have been signed out."))
    return redirect("home")


SETTINGS_TABS = ["profile", "teaching", "availability", "security", "notifications", "saved", "receipts"]


@login_required
def settings_view(request):
    user = request.user
    tab = request.GET.get("tab") or request.POST.get("tab") or "profile"
    if tab not in SETTINGS_TABS or (tab in ("teaching", "availability") and not user.is_tutor) \
            or (tab == "saved" and not user.is_student):
        tab = "profile"
    tp = None
    if user.is_tutor:
        tp, _c = TutorProfile.objects.get_or_create(user=user)
    post = request.method == "POST"
    profile_form = ProfileForm(request.POST if post and tab == "profile" else None,
                               request.FILES if post and tab == "profile" else None, instance=user)
    tutor_form = TutorProfileForm(request.POST if post and tab == "teaching" else None,
                                  request.FILES if post and tab == "teaching" else None, instance=tp) if tp else None
    pw_form = PasswordChangeForm(user, request.POST if post and tab == "security" else None)
    prefs_form = NotificationPrefsForm(request.POST if post and tab == "notifications" else None, instance=user)

    if post:
        if tab == "profile" and profile_form.is_valid():
            profile_form.save()
            messages.success(request, _("Profile saved."))
            return redirect(f"{request.path}?tab=profile")
        if tab == "teaching" and tutor_form is not None and tutor_form.is_valid():
            had_cert = bool(tp.certificate.name) if tp else False
            tp = tutor_form.save()
            if tp.approval_status in (TutorProfile.REJECTED, TutorProfile.CHANGES) or \
                    (tp.certificate and not had_cert and tp.approval_status != TutorProfile.APPROVED):
                tp.approval_status = TutorProfile.PENDING
                tp.save(update_fields=["approval_status"])
                for a in admins():
                    notify(a, gettext_lazy("Tutor profile submitted for review"), str(user), "VERIFY", "/admin-panel/verification/")
                messages.success(request, _("Saved and sent to our team for verification."))
            else:
                messages.success(request, _("Teaching profile saved."))
            return redirect(f"{request.path}?tab=teaching")
        if tab == "availability" and tp:
            save_availability(request, tp)
            return redirect(f"{request.path}?tab=availability")
        if tab == "security" and pw_form.is_valid():
            pw_form.save()
            update_session_auth_hash(request, pw_form.user)
            messages.success(request, _("Password changed."))
            return redirect(f"{request.path}?tab=security")
        if tab == "notifications" and prefs_form.is_valid():
            prefs_form.save()
            messages.success(request, _("Notification preferences saved."))
            return redirect(f"{request.path}?tab=notifications")
        messages.error(request, _("Please fix the highlighted fields."))

    receipts = Session.objects.none()
    if tab == "receipts":
        base = Session.objects.filter(tutor=tp) if user.is_tutor else Session.objects.filter(student=user)
        receipts = base.exclude(status=Session.CANCELLED).select_related("tutor__user", "student", "subject")
    saved = []
    if tab == "saved":
        saved = [f.tutor for f in user.favorites.select_related("tutor__user", "tutor__subject")]
    ctx = {"tab": tab, "tp": tp, "profile_form": profile_form, "tutor_form": tutor_form, "pw_form": pw_form,
           "prefs_form": prefs_form, "receipts": receipts, "saved": saved,
           "saved_ids": {t.pk for t in saved},
           "receipts_total": receipts.aggregate(s=Sum("price"))["s"] if tab == "receipts" else 0}
    if tp:
        ctx["slot_set"] = set(tp.slots.values_list("weekday", "hour"))
        ctx["days"] = Availability.DAYS
        ctx["avail_grid"] = [(h, [(d, (d, h) in ctx["slot_set"]) for d in range(7)]) for h in range(8, 22)]
        ctx["checklist"], ctx["completion"] = tp.completion()
    return render(request, "core/settings.html", ctx)


def save_availability(request, tp):
    wanted = set()
    for v in request.POST.getlist("slot"):
        try:
            d, h = v.split("-")
            d, h = int(d), int(h)
        except ValueError:
            continue
        if 0 <= d <= 6 and 7 <= h <= 22:
            wanted.add((d, h))
    current = set(tp.slots.values_list("weekday", "hour"))
    Availability.objects.filter(tutor=tp).exclude(
        pk__in=[a.pk for a in tp.slots.all() if (a.weekday, a.hour) in wanted]).delete()
    Availability.objects.bulk_create([Availability(tutor=tp, weekday=d, hour=h) for d, h in wanted - current])
    messages.success(request, _("Availability saved: %(n)s weekly slots.") % {"n": len(wanted)})
