from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from ..forms import ContactForm
from ..models import Review, Session, Subject, TutorProfile
from ..services import GOALS, platform_stats, smart_match
from .common import admins
from ..models import notify

LANG_COOKIE = "django_language"


def set_language(request):
    lang = request.POST.get("language") or request.GET.get("language") or "en"
    if lang not in ("en", "kk", "ru"):
        lang = "en"
    nxt = request.POST.get("next") or request.GET.get("next") or "/"
    if not url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
        nxt = "/"
    resp = redirect(nxt)
    resp.set_cookie(LANG_COOKIE, lang, max_age=365 * 24 * 3600, samesite="Lax")
    if request.user.is_authenticated and request.user.preferred_lang != lang:
        request.user.preferred_lang = lang
        request.user.save(update_fields=["preferred_lang"])
    return resp


def approved_tutors():
    return (TutorProfile.objects.filter(approval_status=TutorProfile.APPROVED, user__is_banned=False)
            .select_related("user", "subject"))


def subjects_with_counts():
    return (Subject.objects.annotate(n=Count("tutors", filter=Q(tutors__approval_status=TutorProfile.APPROVED,
                                                              tutors__user__is_banned=False), distinct=True))
            .order_by("-n", "code"))


def home(request):
    tutors = approved_tutors()
    featured = list(tutors.order_by("-avg_rating", "-review_count")[:6])
    subjects = list(subjects_with_counts())
    testimonials, seen = [], set()
    for r in (Review.objects.filter(rating__gte=5, is_hidden=False).exclude(comment="")
              .select_related("session__student", "session__tutor__user", "session__subject").order_by("-created_at")[:40]):
        if r.comment not in seen and r.session.student_id not in seen:
            seen.update([r.comment, r.session.student_id])
            testimonials.append(r)
        if len(testimonials) == 3:
            break
    return render(request, "pages/home.html", {
        "featured": featured, "hero_tutor": featured[0] if featured else None,
        "subjects": subjects, "trending": [s for s in subjects if s.n][:6],
        "stats": platform_stats(), "testimonials": testimonials, "goals": GOALS,
        "fav_ids": set(request.user.favorites.values_list("tutor_id", flat=True)) if request.user.is_authenticated else set(),
    })


def match(request):
    subjects = Subject.objects.all()
    results, answers = None, {}
    if request.GET.get("go"):
        try:
            subject_id = int(request.GET.get("subject") or 0) or None
        except ValueError:
            subject_id = None
        goal = request.GET.get("goal", "")
        delivery = request.GET.get("delivery", "")
        language = request.GET.get("language", "")
        try:
            max_rate = Decimal(request.GET.get("max_rate") or 0) or None
        except InvalidOperation:
            max_rate = None
        answers = {"subject": subject_id, "goal": goal, "delivery": delivery, "language": language, "max_rate": max_rate}
        results = smart_match(subject_id, goal, delivery, language, max_rate)
    return render(request, "pages/match.html", {"subjects": subjects, "goals": GOALS, "results": results,
                                                "answers": answers})


def page(request, name):
    ctx = {}
    if name == "about":
        ctx["stats"] = platform_stats()
    return render(request, f"pages/{name}.html", ctx)


def contact(request):
    initial = {}
    if request.user.is_authenticated:
        initial = {"name": str(request.user), "email": request.user.email}
    if request.GET.get("kind"):
        initial["kind"] = request.GET["kind"]
    if request.GET.get("session"):
        initial["session_code"] = request.GET["session"][:12]
    form = ContactForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        inquiry = form.save(commit=False)
        if request.user.is_authenticated:
            inquiry.user = request.user
        inquiry.save()
        if inquiry.kind == "DISPUTE" and inquiry.session_code:
            s = Session.objects.filter(code__iexact=inquiry.session_code).first()
            if s and request.user.is_authenticated and s.is_party(request.user) and s.status == Session.COMPLETED:
                s.previous_status, s.status = s.status, Session.DISPUTED
                s.save(update_fields=["status", "previous_status"])
        for a in admins():
            notify(a, _l_inquiry(inquiry), inquiry.message[:140], "SYSTEM", "/admin-panel/inquiries/")
        messages.success(request, _("Thanks! We received your message and will reply by email within 1 business day."))
        return redirect("contact")
    return render(request, "pages/contact.html", {"form": form})


def _l_inquiry(inquiry):
    from django.utils.translation import gettext_lazy
    return (gettext_lazy("New inquiry from %(name)s"), {"name": inquiry.name})


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)
