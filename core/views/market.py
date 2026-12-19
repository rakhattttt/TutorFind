from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from ..forms import BookingForm
from ..models import Availability, Favorite, Review, Session, Subject, TutorProfile, notify
from ..services import has_overlap, money, open_slots, quote, slot_is_available, tutor_stats
from .common import is_fetch, serve_private, student_required
from .public import approved_tutors

SORTS = [("match", gettext_lazy("Best match")), ("rating", gettext_lazy("Top rated")), ("price_asc", gettext_lazy("Lowest price")),
         ("price_desc", gettext_lazy("Highest price")), ("sessions", gettext_lazy("Most sessions")), ("newest", gettext_lazy("Newest"))]


def _dec(v):
    try:
        return Decimal(v) if v not in (None, "") else None
    except InvalidOperation:
        return None


def tutors(request):
    g = request.GET
    qs = approved_tutors().prefetch_related("extra_subjects").annotate(
        done=Count("sessions", filter=Q(sessions__status=Session.COMPLETED), distinct=True))
    chips = []
    q = g.get("q", "").strip()
    if q:
        qs = qs.filter(Q(user__full_name__icontains=q) | Q(bio__icontains=q) | Q(major__icontains=q) |
                       Q(subject__code__icontains=q) | Q(subject__name_en__icontains=q) |
                       Q(subject__name_kk__icontains=q) | Q(subject__name_ru__icontains=q)).distinct()
        chips.append(("q", None, f"“{q}”"))
    subjects = list(Subject.objects.all())
    sub_ids = [s for s in g.getlist("subject") if s.isdigit()]
    if sub_ids:
        qs = qs.filter(Q(subject_id__in=sub_ids) | Q(extra_subjects__id__in=sub_ids)).distinct()
        names = {str(s.id): s.name for s in subjects}
        for s in sub_ids:
            chips.append(("subject", s, names.get(s, s)))
    cats = [c for c in g.getlist("category") if c in dict(Subject.CATEGORIES)]
    if cats:
        qs = qs.filter(subject__category__in=cats)
        for c in cats:
            chips.append(("category", c, dict(Subject.CATEGORIES)[c]))
    lo, hi = _dec(g.get("min_price")), _dec(g.get("max_price"))
    if lo is not None:
        qs = qs.filter(hourly_rate__gte=lo)
        chips.append(("min_price", None, _("from %(v)s") % {"v": money(lo)}))
    if hi is not None:
        qs = qs.filter(hourly_rate__lte=hi)
        chips.append(("max_price", None, _("up to %(v)s") % {"v": money(hi)}))
    mr = _dec(g.get("min_rating"))
    if mr:
        qs = qs.filter(avg_rating__gte=mr)
        chips.append(("min_rating", None, _("%(r)s+ stars") % {"r": mr}))
    fmts = [f for f in g.getlist("delivery") if f in ("ONLINE", "INPERSON", "HYBRID")]
    if fmts:
        qs = qs.filter(Q(delivery__in=fmts) | Q(delivery="HYBRID"))
        for f in fmts:
            chips.append(("delivery", f, dict(TutorProfile.FORMATS)[f]))
    langs = [l for l in g.getlist("lang") if l in ("en", "kk", "ru")]
    if langs:
        cond = Q()
        for l in langs:
            cond |= Q(languages__contains=l)
        qs = qs.filter(cond)
        for l in langs:
            chips.append(("lang", l, {"en": "English", "kk": "Қазақша", "ru": "Русский"}[l]))
    if g.get("verified"):
        qs = qs.exclude(certificate="")
        chips.append(("verified", None, _("Documents checked")))
    if g.get("trial"):
        qs = qs.filter(offers_trial=True)
        chips.append(("trial", None, _("Trial lesson")))
    days = [d for d in g.getlist("day") if d.isdigit() and int(d) < 7]
    if days:
        qs = qs.filter(slots__weekday__in=days).distinct()
        dn = dict(Availability.DAYS)
        for d in days:
            chips.append(("day", d, dn[int(d)]))

    sort = g.get("sort", "match")
    order = {
        "rating": ["-avg_rating", "-review_count"], "price_asc": ["hourly_rate"], "price_desc": ["-hourly_rate"],
        "sessions": ["-done", "-avg_rating"], "newest": ["-created_at"],
    }.get(sort)
    if order:
        qs = qs.order_by(*order)
    else:
        # best match: rating weighted by evidence, sessions as tie-breaker
        qs = qs.annotate(score=F("avg_rating") * F("review_count") + F("done")).order_by("-score", "-avg_rating")

    page = Paginator(qs, 12).get_page(g.get("page"))
    fav_ids = set()
    if request.user.is_authenticated:
        fav_ids = set(request.user.favorites.values_list("tutor_id", flat=True))
    ctx = {
        "page": page, "total": page.paginator.count, "chips": chips, "sorts": SORTS, "sort": sort,
        "subjects": subjects, "categories": Subject.CATEGORIES, "formats": TutorProfile.FORMATS,
        "days": Availability.DAYS, "fav_ids": fav_ids, "sel": {
            "subject": sub_ids, "category": cats, "delivery": fmts, "lang": langs, "day": days},
    }
    return render(request, "core/tutors.html", ctx)


def compare(request):
    ids = [i for i in request.GET.get("ids", "").split(",") if i.isdigit()][:3]
    items = list(approved_tutors().filter(pk__in=ids).annotate(
        done=Count("sessions", filter=Q(sessions__status=Session.COMPLETED))))
    leaders = {}
    if len(items) >= 2:
        leaders["price"] = min(items, key=lambda t: t.hourly_rate).pk
        leaders["rating"] = max(items, key=lambda t: (t.avg_rating, t.review_count)).pk
        leaders["sessions"] = max(items, key=lambda t: t.done).pk
    rows = []
    for t in items:
        st = tutor_stats(t)
        rows.append((t, st))
    return render(request, "core/compare.html", {"rows": rows, "leaders": leaders})


@require_POST
def favorite_toggle(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "login"}, status=401)
    if not request.user.is_student:
        return JsonResponse({"error": "students only"}, status=403)
    tutor = get_object_or_404(TutorProfile, pk=pk, approval_status=TutorProfile.APPROVED)
    fav, created = Favorite.objects.get_or_create(user=request.user, tutor=tutor)
    if not created:
        fav.delete()
    msg = _("Saved to your tutors") if created else _("Removed from saved tutors")
    if is_fetch(request):
        return JsonResponse({"saved": created, "message": msg})
    messages.success(request, msg)
    nxt = request.POST.get("next", "")
    if nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect("tutor_detail", pk=pk)


def _visible_tutor(request, pk):
    tutor = get_object_or_404(TutorProfile.objects.select_related("user", "subject"), pk=pk)
    owner_or_admin = request.user.is_authenticated and (request.user.id == tutor.user_id or request.user.is_admin_role)
    if (tutor.approval_status != TutorProfile.APPROVED or tutor.user.is_banned) and not owner_or_admin:
        raise Http404
    return tutor


def tutor_detail(request, pk):
    tutor = _visible_tutor(request, pk)
    reviews = list(Review.objects.filter(session__tutor=tutor, is_hidden=False)
                   .select_related("session__student", "session__subject")
                   .annotate(helpful=Count("helpful_by")).order_by("-created_at"))
    histo = {i: 0 for i in range(5, 0, -1)}
    for r in reviews:
        histo[r.rating] += 1
    total = len(reviews)
    helpful_mine = set()
    if request.user.is_authenticated:
        helpful_mine = set(request.user.helpful_reviews.filter(session__tutor=tutor).values_list("id", flat=True))
    slots = set(tutor.slots.values_list("weekday", "hour"))
    hours = sorted({h for _d, h in slots}) or list(range(9, 19))
    hours = list(range(min(hours), max(hours) + 1))
    grid = [(h, [(d, h) in slots for d in range(7)]) for h in hours]
    similar = approved_tutors().filter(subject__category=tutor.subject.category if tutor.subject else "").exclude(pk=tutor.pk).order_by("-avg_rating")[:3]
    is_fav = request.user.is_authenticated and Favorite.objects.filter(user=request.user, tutor=tutor).exists()
    next_slots = open_slots(tutor, days=14, limit=4)
    return render(request, "core/tutor_detail.html", {
        "tutor": tutor, "reviews": reviews, "histo": histo, "total": total, "stats": tutor_stats(tutor),
        "slots": slots, "grid": grid, "days": Availability.DAYS, "similar": similar, "is_fav": is_fav,
        "helpful_mine": helpful_mine, "next_slots": next_slots, "q1": quote(tutor, 60, "SINGLE"),
        "q4": quote(tutor, 60, "PACK4"), "q8": quote(tutor, 60, "PACK8"), "qt": quote(tutor, 30, trial=True),
        "tags": Review.TAGS,
    })


def tutor_quote(request, pk):
    tutor = _visible_tutor(request, pk)
    try:
        duration = int(request.GET.get("duration", 60))
    except ValueError:
        duration = 60
    trial = request.GET.get("trial") == "1" and tutor.offers_trial
    package = request.GET.get("package", "SINGLE") if tutor.offers_packages else "SINGLE"
    q = quote(tutor, duration, package, trial)
    return JsonResponse({
        "per_lesson": money(q["per_lesson"]), "lessons": q["lessons"], "subtotal": money(q["subtotal"]),
        "discount": "−" + money(q["discount"]), "discount_pct": str(q["discount_pct"]), "total": money(q["total"]),
        "duration": q["duration"],
    })


@student_required
def book(request, pk):
    tutor = _visible_tutor(request, pk)
    if tutor.approval_status != TutorProfile.APPROVED:
        raise PermissionDenied
    slots = open_slots(tutor, days=14)
    tutor_subjects = ([tutor.subject] if tutor.subject else []) + [x for x in tutor.extra_subjects.all() if x.pk != tutor.subject_id]
    form = BookingForm(request.POST or None, initial={"delivery": "INPERSON" if tutor.delivery == "INPERSON" else "ONLINE"})
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        start = timezone.make_aware(cd["slot"]) if timezone.is_naive(cd["slot"]) else cd["slot"]
        trial = bool(cd["trial"]) and tutor.offers_trial
        package = cd["package"] if tutor.offers_packages else "SINGLE"
        q = quote(tutor, cd["duration"], package, trial)
        if tutor.delivery == "ONLINE" and cd["delivery"] == "INPERSON":
            form.add_error("delivery", _("This tutor only teaches online."))
        elif tutor.delivery == "INPERSON" and cd["delivery"] == "ONLINE":
            form.add_error("delivery", _("This tutor only teaches in person."))
        elif start <= timezone.now():
            form.add_error("slot", _("Choose a time in the future."))
        elif not slot_is_available(tutor, start):
            form.add_error("slot", _("This time is outside the tutor's availability."))
        else:
            with transaction.atomic():
                TutorProfile.objects.select_for_update().filter(pk=tutor.pk).first()  # serialise bookings per tutor
                if has_overlap(tutor, start, q["duration"], student=request.user):
                    form.add_error("slot", _("Sorry, this slot was just booked or overlaps another of your lessons. Pick another time."))
                else:
                    subj = next((x for x in tutor_subjects if str(x.pk) == request.POST.get("subject")), tutor.subject)
                    s = Session.objects.create(
                        student=request.user, tutor=tutor, subject=subj, scheduled_at=start,
                        duration_minutes=q["duration"], package=q["package"], is_trial=trial, delivery=cd["delivery"],
                        rate=q["rate"], discount_pct=q["discount_pct"], price=q["total"], goal=cd["goal"])
                    notify(tutor.user, gettext_lazy("New booking request"),
                           (gettext_lazy("%(student)s requested a lesson on %(date)s."),
                            {"student": str(request.user), "date": timezone.localtime(start).strftime("%d.%m %H:%M")}),
                           "BOOKING", reverse("session_detail", args=[s.pk]))
            if not form.errors:
                messages.success(request, _("Request sent! You'll be notified when the tutor confirms."))
                return redirect("session_detail", pk=s.pk)
    return render(request, "core/book.html", {"tutor": tutor, "form": form, "slots": slots, "tutor_subjects": tutor_subjects,
                                              "pre": request.GET.get("slot", ""), "trial": request.GET.get("trial") == "1"})


@login_required
@require_POST
def review_helpful(request, pk):
    r = get_object_or_404(Review, pk=pk, is_hidden=False)
    if r.session.student_id == request.user.id:
        return JsonResponse({"on": False, "count": r.helpful_by.count()})
    on = not r.helpful_by.filter(pk=request.user.pk).exists()
    if on:
        r.helpful_by.add(request.user)
    else:
        r.helpful_by.remove(request.user)
    return JsonResponse({"on": on, "count": r.helpful_by.count()})


@login_required
@require_POST
def review_report(request, pk):
    r = get_object_or_404(Review, pk=pk)
    r.is_reported = True
    r.report_reason = request.POST.get("reason", "")[:200]
    r.save(update_fields=["is_reported", "report_reason"])
    messages.success(request, _("Thanks — our team will review this."))
    return redirect("tutor_detail", pk=r.session.tutor_id)


@login_required
def certificate(request, pk):
    """Only the tutor themself and admins can open a tutor's certificate."""
    tutor = get_object_or_404(TutorProfile, pk=pk)
    if not (request.user.id == tutor.user_id or request.user.is_admin_role):
        raise PermissionDenied
    return serve_private(tutor.certificate, inline=True)
