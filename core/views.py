from functools import wraps

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db.models import Q, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import (AdminSubjectForm, AdminTutorForm, AdminUserForm, BookingForm, LoginForm,
                    ProfileForm, RegisterForm, ReviewForm, TutorProfileForm)
from .models import Message, Notification, Review, Role, Session, Subject, TutorProfile, User, notify

LANG_COOKIE = "django_language"


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_admin_role:
            return HttpResponseForbidden(_("Admins only."))
        return view(request, *args, **kwargs)
    return wrapper


def notify_admins(title, message=""):
    for admin in User.objects.filter(Q(role__name=Role.ADMIN) | Q(is_superuser=True)):
        notify(admin, title, message)


# ---------------- Language ----------------
def set_language(request):
    lang = request.POST.get("language") or request.GET.get("language") or "en"
    if lang not in ("en", "kk", "ru"):
        lang = "en"
    nxt = request.POST.get("next") or request.GET.get("next") or "/"
    if not url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
        nxt = "/"
    resp = redirect(nxt)
    resp.set_cookie(LANG_COOKIE, lang, max_age=365 * 24 * 3600)
    if request.user.is_authenticated:
        request.user.preferred_lang = lang
        request.user.save(update_fields=["preferred_lang"])
    return resp


# ---------------- Home & Search ----------------
def home(request):
    q = request.GET.get("q", "").strip()
    subject_id = request.GET.get("subject", "")
    min_price = request.GET.get("min_price", "")
    max_price = request.GET.get("max_price", "")
    min_rating = request.GET.get("min_rating", "")

    tutors = TutorProfile.objects.filter(approval_status=TutorProfile.APPROVED, user__is_banned=False)
    tutors = tutors.select_related("user", "subject")
    if q:
        tutors = tutors.filter(Q(user__full_name__icontains=q) | Q(user__username__icontains=q) |
                               Q(bio__icontains=q) | Q(subject__code__icontains=q) |
                               Q(subject__name_en__icontains=q) | Q(subject__name_kk__icontains=q) |
                               Q(subject__name_ru__icontains=q))
    if subject_id.isdigit():
        tutors = tutors.filter(subject_id=subject_id)
    try:
        if min_price:
            tutors = tutors.filter(hourly_rate__gte=float(min_price))
        if max_price:
            tutors = tutors.filter(hourly_rate__lte=float(max_price))
        if min_rating:
            tutors = tutors.filter(avg_rating__gte=float(min_rating))
    except ValueError:
        messages.error(request, _("Filters must be numbers."))
    tutors = tutors.order_by("-avg_rating")

    subjects, reviews = [], []
    if q:
        subjects = Subject.objects.filter(Q(code__icontains=q) | Q(name_en__icontains=q) |
                                          Q(name_kk__icontains=q) | Q(name_ru__icontains=q))
        reviews = Review.objects.filter(comment__icontains=q, session__tutor__approval_status=TutorProfile.APPROVED)
        reviews = reviews.select_related("session__tutor__user", "session__student")
        if min_rating:
            try:
                reviews = reviews.filter(rating__gte=float(min_rating))
            except ValueError:
                pass

    return render(request, "core/home.html", {
        "tutors": tutors, "subjects": subjects, "reviews": reviews, "q": q,
        "all_subjects": Subject.objects.all(),
        "f": {"subject": subject_id, "min_price": min_price, "max_price": max_price, "min_rating": min_rating},
    })


def tutor_detail(request, pk):
    tutor = get_object_or_404(TutorProfile.objects.select_related("user", "subject"), pk=pk)
    is_owner_or_admin = request.user.is_authenticated and (request.user == tutor.user or request.user.is_admin_role)
    if tutor.approval_status != TutorProfile.APPROVED and not is_owner_or_admin:
        return HttpResponseForbidden(_("This tutor is not approved yet."))

    form = BookingForm()
    if request.method == "POST":
        if not request.user.is_authenticated or not request.user.is_student:
            return HttpResponseForbidden(_("Only students can book sessions."))
        form = BookingForm(request.POST)
        if form.is_valid():
            s = form.save(commit=False)
            if s.scheduled_at <= timezone.now():
                form.add_error("scheduled_at", _("Choose a time in the future."))
            else:
                s.student = request.user
                s.tutor = tutor
                s.subject = tutor.subject
                s.save()
                notify(tutor.user, _("New session request"),
                       _("%(student)s booked a session on %(date)s.") % {
                           "student": request.user, "date": timezone.localtime(s.scheduled_at).strftime("%d.%m.%Y %H:%M")})
                messages.success(request, _("Session requested! The tutor will confirm it."))
                return redirect("sessions")

    reviews = Review.objects.filter(session__tutor=tutor).select_related("session__student")
    return render(request, "core/tutor_detail.html", {"tutor": tutor, "form": form, "reviews": reviews})


# ---------------- Auth & Profile ----------------
def register(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.set_password(form.cleaned_data["password"])
        user.role, _created = Role.objects.get_or_create(name=form.cleaned_data["role"])
        user.preferred_lang = request.COOKIES.get(LANG_COOKIE, "en")
        user.save()
        if user.is_tutor:
            TutorProfile.objects.create(user=user)
            notify_admins(_("New tutor registered"), _("%(name)s is waiting for approval.") % {"name": user})
        login(request, user)
        messages.success(request, _("Welcome to TutorFind!"))
        return redirect("profile" if user.is_tutor else "home")
    return render(request, "core/register.html", {"form": form})


class TutorLoginView(LoginView):
    template_name = "core/login.html"
    authentication_form = LoginForm

    def form_valid(self, form):
        resp = super().form_valid(form)
        resp.set_cookie(LANG_COOKIE, form.get_user().preferred_lang, max_age=365 * 24 * 3600)
        return resp


def logout_view(request):
    logout(request)
    return redirect("home")


@login_required
def profile(request):
    user = request.user
    user_form = ProfileForm(request.POST or None, instance=user, prefix="u")
    tutor_form = None
    tp = getattr(user, "tutor_profile", None) if user.is_tutor else None
    if user.is_tutor:
        if tp is None:
            tp = TutorProfile.objects.create(user=user)
        tutor_form = TutorProfileForm(request.POST or None, request.FILES or None, instance=tp, prefix="t")

    if request.method == "POST":
        ok = user_form.is_valid() and (tutor_form is None or tutor_form.is_valid())
        if ok:
            user_form.save()
            if tutor_form:
                tp = tutor_form.save(commit=False)
                if tp.approval_status == TutorProfile.REJECTED:
                    tp.approval_status = TutorProfile.PENDING
                    notify_admins(_("Tutor profile resubmitted"), str(user))
                tp.save()
            messages.success(request, _("Profile saved."))
            return redirect("profile")
    return render(request, "core/profile.html", {"user_form": user_form, "tutor_form": tutor_form, "tp": tp})


# ---------------- Sessions & Progress ----------------
@login_required
def sessions(request):
    user = request.user
    if user.is_admin_role:
        qs = Session.objects.all()
    elif user.is_tutor:
        qs = Session.objects.filter(tutor__user=user)
    else:
        qs = Session.objects.filter(student=user)
    qs = qs.select_related("student", "tutor__user", "subject", "review")

    active = qs.filter(status__in=[Session.PENDING, Session.CONFIRMED]).order_by("scheduled_at")
    completed = qs.filter(status=Session.COMPLETED)
    cancelled = qs.filter(status=Session.CANCELLED)
    minutes = completed.aggregate(m=Sum("duration_minutes"))["m"] or 0
    return render(request, "core/sessions.html", {
        "active": active, "completed": completed, "cancelled": cancelled,
        "total_completed": completed.count(), "total_hours": round(minutes / 60, 1),
    })


@login_required
@require_POST
def session_action(request, pk, action):
    s = get_object_or_404(Session, pk=pk)
    user = request.user
    is_student = s.student == user
    is_tutor = s.tutor.user == user
    is_admin = user.is_admin_role

    allowed = {
        "confirm": (is_tutor or is_admin) and s.status == Session.PENDING,
        "complete": (is_tutor or is_admin) and s.status == Session.CONFIRMED,
        "cancel": (is_student or is_tutor or is_admin) and s.status in (Session.PENDING, Session.CONFIRMED),
    }
    if not allowed.get(action):
        return HttpResponseForbidden(_("Action not allowed."))

    s.status = {"confirm": Session.CONFIRMED, "complete": Session.COMPLETED, "cancel": Session.CANCELLED}[action]
    s.save(update_fields=["status"])
    text = _("Session on %(date)s is now: %(status)s") % {
        "date": timezone.localtime(s.scheduled_at).strftime("%d.%m.%Y %H:%M"), "status": s.get_status_display()}
    for u in (s.student, s.tutor.user):
        if u != user:
            notify(u, _("Session status updated"), text)
    messages.success(request, text)
    return redirect("sessions")


@login_required
def leave_review(request, pk):
    s = get_object_or_404(Session, pk=pk, student=request.user, status=Session.COMPLETED)
    if hasattr(s, "review"):
        messages.info(request, _("You already reviewed this session."))
        return redirect("sessions")
    form = ReviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        r = form.save(commit=False)
        r.session = s
        r.save()
        s.tutor.recalc_rating()
        notify(s.tutor.user, _("New review"), _("%(student)s rated you %(n)s/5.") % {"student": request.user, "n": r.rating})
        messages.success(request, _("Thank you for your review!"))
        return redirect("sessions")
    return render(request, "core/review_form.html", {"form": form, "s": s})


# ---------------- Messaging & Notifications ----------------
@login_required
def inbox(request, user_id=None):
    me = request.user
    if user_id:
        Message.objects.filter(sender_id=user_id, receiver=me, is_read=False).update(is_read=True)
    # build conversation partner list with a simple loop
    partners = []
    seen = set()
    all_msgs = Message.objects.filter(Q(sender=me) | Q(receiver=me)).select_related("sender", "receiver").order_by("-sent_at")
    for m in all_msgs:
        other = m.receiver if m.sender == me else m.sender
        if other.id not in seen:
            seen.add(other.id)
            unread = Message.objects.filter(sender=other, receiver=me, is_read=False).count()
            partners.append({"user": other, "last": m, "unread": unread})

    other, thread = None, []
    if user_id:
        other = get_object_or_404(User, pk=user_id)
        if other == me:
            return redirect("inbox")
        if request.method == "POST":
            body = request.POST.get("body", "").strip()
            if body:
                Message.objects.create(sender=me, receiver=other, body=body)
                notify(other, _("New message"), _("%(name)s sent you a message.") % {"name": me})
            return redirect("thread", user_id=other.id)
        thread = Message.objects.filter(Q(sender=me, receiver=other) | Q(sender=other, receiver=me)).order_by("sent_at")
        if other.id not in seen:
            partners.insert(0, {"user": other, "last": None, "unread": 0})

    return render(request, "core/inbox.html", {"partners": partners, "other": other, "thread": thread})


@login_required
def notifications(request):
    if request.method == "POST":
        nid = request.POST.get("id")
        qs = request.user.notifications.filter(is_read=False)
        if nid:
            qs = qs.filter(pk=nid)
        qs.update(is_read=True)
        return redirect("notifications")
    return render(request, "core/notifications.html", {"items": request.user.notifications.all()})


# ---------------- Admin Panel ----------------
PANEL = {
    "users": {"model": User, "form": AdminUserForm, "title": "Users"},
    "subjects": {"model": Subject, "form": AdminSubjectForm, "title": "Subjects"},
    "tutors": {"model": TutorProfile, "form": AdminTutorForm, "title": "Tutors"},
}


@admin_required
def admin_panel(request, tab="users"):
    if tab not in PANEL:
        tab = "users"
    q = request.GET.get("q", "").strip()
    if tab == "users":
        items = User.objects.select_related("role").order_by("id")
        if q:
            items = items.filter(Q(username__icontains=q) | Q(full_name__icontains=q) | Q(email__icontains=q))
    elif tab == "subjects":
        items = Subject.objects.all()
        if q:
            items = items.filter(Q(code__icontains=q) | Q(name_en__icontains=q) | Q(name_kk__icontains=q) | Q(name_ru__icontains=q))
    else:
        items = TutorProfile.objects.select_related("user", "subject").order_by("approval_status", "id")
        if q:
            items = items.filter(Q(user__full_name__icontains=q) | Q(user__username__icontains=q))
    stats = {
        "users": User.objects.count(),
        "pending": TutorProfile.objects.filter(approval_status=TutorProfile.PENDING).count(),
        "sessions": Session.objects.count(),
        "banned": User.objects.filter(is_banned=True).count(),
    }
    return render(request, "core/admin_panel.html", {"tab": tab, "items": items, "q": q, "stats": stats})


@admin_required
def admin_edit(request, tab, pk=None):
    cfg = PANEL.get(tab)
    if not cfg:
        return redirect("admin_panel")
    obj = get_object_or_404(cfg["model"], pk=pk) if pk else None
    form = cfg["form"](request.POST or None, request.FILES or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Saved."))
        return redirect("admin_tab", tab=tab)
    return render(request, "core/admin_form.html", {"form": form, "tab": tab, "obj": obj})


@admin_required
@require_POST
def admin_delete(request, tab, pk):
    cfg = PANEL.get(tab)
    obj = get_object_or_404(cfg["model"], pk=pk)
    if obj == request.user:
        messages.error(request, _("You cannot delete yourself."))
    else:
        obj.delete()
        messages.success(request, _("Deleted."))
    return redirect("admin_tab", tab=tab)


@admin_required
@require_POST
def admin_tutor_status(request, pk, status):
    tp = get_object_or_404(TutorProfile, pk=pk)
    if status not in (TutorProfile.APPROVED, TutorProfile.REJECTED):
        return redirect("admin_tab", tab="tutors")
    tp.approval_status = status
    tp.save(update_fields=["approval_status"])
    if status == TutorProfile.APPROVED:
        notify(tp.user, _("Profile approved"), _("Your tutor profile is now visible in search."))
    else:
        notify(tp.user, _("Profile rejected"), _("Please update your profile and certificate."))
    messages.success(request, _("Tutor status updated."))
    return redirect("admin_tab", tab="tutors")


@admin_required
@require_POST
def admin_toggle_ban(request, pk):
    u = get_object_or_404(User, pk=pk)
    if u == request.user:
        messages.error(request, _("You cannot ban yourself."))
    else:
        u.is_banned = not u.is_banned
        u.save(update_fields=["is_banned"])
        messages.success(request, _("User banned.") if u.is_banned else _("User unbanned."))
    return redirect("admin_tab", tab="users")
