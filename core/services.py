"""Business rules kept on the server: pricing, overlap guard, smart match scoring, stats."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg, Count, F, Q, Sum
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from .models import Availability, Review, Session, TutorProfile

PACKAGE_DISCOUNT = {"SINGLE": 0, "PACK4": 10, "PACK8": 15}
PACKAGE_LESSONS = {"SINGLE": 1, "PACK4": 4, "PACK8": 8}
ALLOWED_DURATIONS = (30, 60, 90)


def quote(tutor, duration, package="SINGLE", trial=False):
    """Return a price breakdown dict. Everything computed here, never trusted from the client."""
    if package not in PACKAGE_DISCOUNT:
        package = "SINGLE"
    if trial:
        duration, package = 30, "SINGLE"
    if duration not in ALLOWED_DURATIONS:
        duration = 60
    rate = Decimal(tutor.hourly_rate)
    lessons = PACKAGE_LESSONS[package]
    per_lesson = (rate * duration / 60).quantize(Decimal("1"))
    if trial:
        per_lesson = (per_lesson / 2).quantize(Decimal("1"))  # 50% off a 30-min trial
    subtotal = per_lesson * lessons
    discount_pct = PACKAGE_DISCOUNT[package]
    discount = (subtotal * discount_pct / 100).quantize(Decimal("1"))
    return {
        "rate": rate, "duration": duration, "package": package, "lessons": lessons, "trial": trial,
        "per_lesson": per_lesson, "subtotal": subtotal, "discount_pct": discount_pct,
        "discount": discount, "total": subtotal - discount,
    }


ACTIVE = (Session.PENDING, Session.CONFIRMED, Session.RESCHEDULED)


def has_overlap(tutor, start, minutes, exclude_id=None, student=None):
    """True if the tutor (or the student) already has an active session overlapping [start, start+minutes)."""
    end = start + timedelta(minutes=minutes)
    qs = Session.objects.filter(status__in=ACTIVE, scheduled_at__lt=end,
                                scheduled_at__gt=start - timedelta(minutes=240))
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    who = Q(tutor=tutor)
    if student is not None:
        who |= Q(student=student)
    for s in qs.filter(who):
        if s.scheduled_at + timedelta(minutes=s.duration_minutes) > start:
            return True
    return False


def slot_is_available(tutor, start):
    local = timezone.localtime(start)
    return Availability.objects.filter(tutor=tutor, weekday=local.weekday(), hour=local.hour).exists() \
        and local.minute == 0


def open_slots(tutor, days=14, limit=None):
    """Real bookable datetimes for the next `days` days, from the weekly grid minus busy times."""
    now = timezone.localtime()
    weekly = {}
    for a in tutor.slots.all():
        weekly.setdefault(a.weekday, []).append(a.hour)
    busy = list(Session.objects.filter(tutor=tutor, status__in=ACTIVE,
                                       scheduled_at__gte=now - timedelta(hours=4),
                                       scheduled_at__lte=now + timedelta(days=days + 1))
                .values_list("scheduled_at", "duration_minutes"))
    out = []
    for d in range(1, days + 1):
        day = (now + timedelta(days=d)).replace(minute=0, second=0, microsecond=0)
        for h in sorted(weekly.get(day.weekday(), [])):
            start = day.replace(hour=h)
            clash = False
            for b_start, b_min in busy:
                if b_start < start + timedelta(minutes=60) and b_start + timedelta(minutes=b_min) > start:
                    clash = True
                    break
            if not clash:
                out.append(start)
    return out[:limit] if limit else out


def tutor_stats(tutor):
    """Acceptance rate, median-ish response time (hours) and completed count, computed from sessions."""
    qs = Session.objects.filter(tutor=tutor)
    answered = qs.exclude(responded_at=None)
    decided = qs.filter(status__in=[Session.CONFIRMED, Session.COMPLETED, Session.RESCHEDULED, Session.DISPUTED]).count()
    declined = qs.filter(status=Session.CANCELLED, status_note__startswith="DECLINED").count()
    total_decided = decided + declined
    acceptance = round(decided * 100 / total_decided) if total_decided else 100
    hours = []
    for created, responded in answered.values_list("created_at", "responded_at")[:50]:
        hours.append(max((responded - created).total_seconds() / 3600, 0.1))
    hours.sort()
    response = hours[len(hours) // 2] if hours else None
    return {"acceptance": acceptance, "response_hours": round(response, 1) if response else None,
            "completed": qs.filter(status=Session.COMPLETED).count()}


GOALS = [("EXAM", gettext_lazy("Exam cram")), ("HOMEWORK", gettext_lazy("Homework help")),
         ("MASTERY", gettext_lazy("Deep mastery")), ("LANGUAGE", gettext_lazy("Language practice"))]
GOAL_LEVEL = {"EXAM": "EXAM", "HOMEWORK": "MIDTERM", "MASTERY": "ADVANCED", "LANGUAGE": "BEGINNER"}


def smart_match(subject_id, goal, delivery, language, max_rate, limit=3):
    """Deterministic scoring. Returns [(tutor, score 0-100, [reasons])]."""
    tutors = (TutorProfile.objects.filter(approval_status=TutorProfile.APPROVED, user__is_banned=False)
              .select_related("user", "subject").prefetch_related("extra_subjects")
              .annotate(done=Count("sessions", filter=Q(sessions__status=Session.COMPLETED))))
    results = []
    for t in tutors:
        score, why = 0, []
        extra_ids = [s.id for s in t.extra_subjects.all()]
        if subject_id and t.subject_id == subject_id:
            score += 35
            why.append(_("Teaches %(s)s as their main subject") % {"s": t.subject.name})
        elif subject_id and subject_id in extra_ids:
            score += 22
            why.append(_("Also teaches this subject"))
        elif subject_id:
            continue
        if max_rate:
            if t.hourly_rate <= max_rate:
                score += 20
                why.append(_("Fits your budget (%(r)s ₸/hr)") % {"r": f"{int(t.hourly_rate):,}".replace(",", " ")})
            elif t.hourly_rate <= max_rate * Decimal("1.2"):
                score += 8
            else:
                score -= 10
        if language and language in t.lang_list:
            score += 15
            why.append(_("Teaches in your language"))
        if delivery and (t.delivery == delivery or t.delivery == "HYBRID"):
            score += 10
            why.append(_("Offers your preferred format"))
        level = GOAL_LEVEL.get(goal)
        if level and level in t.levels.split(","):
            score += 10
            why.append(_("Specialises in your goal"))
        score += float(t.avg_rating) * 2  # up to +10
        if t.avg_rating >= 4.5:
            why.append(_("Rated %(r)s by students") % {"r": f"{t.avg_rating:.1f}"})
        score += min(t.done, 10) * 0.5  # experience on platform up to +5
        results.append((t, max(0, min(100, round(score))), why[:4]))
    results.sort(key=lambda r: (-r[1], -float(r[0].avg_rating)))
    return results[:limit]


def platform_stats():
    tutors = TutorProfile.objects.filter(approval_status=TutorProfile.APPROVED, user__is_banned=False)
    reviews = Review.objects.filter(is_hidden=False)
    return {
        "tutors": tutors.count(),
        "completed": Session.objects.filter(status=Session.COMPLETED).count(),
        "rating": round(reviews.aggregate(a=Avg("rating"))["a"] or 0, 1),
        "subjects": tutors.exclude(subject=None).values("subject").distinct().count(),
    }


def money(value):
    try:
        return f"{int(round(float(value))):,}".replace(",", "\u202f") + "\u00a0₸"
    except (TypeError, ValueError):
        return "—"
