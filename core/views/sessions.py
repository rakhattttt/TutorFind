from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from ..forms import RescheduleForm, ResourceForm, ReviewForm
from ..models import AgendaItem, ContactInquiry, Review, Session, SessionResource, notify
from .common import admins, serve_private

TABS = [("all", gettext_lazy("All")), ("PENDING", gettext_lazy("Pending")), ("CONFIRMED", gettext_lazy("Confirmed")),
        ("RESCHEDULED", gettext_lazy("Rescheduled")), ("COMPLETED", gettext_lazy("Completed")), ("CANCELLED", gettext_lazy("Cancelled")),
        ("DISPUTED", gettext_lazy("Disputed"))]


def _base_qs(user):
    qs = Session.objects.select_related("student", "tutor__user", "subject").prefetch_related("review")
    if user.is_admin_role:
        return qs
    if user.is_tutor:
        return qs.filter(tutor__user=user)
    return qs.filter(student=user)


@login_required
def session_list(request):
    qs = _base_qs(request.user)
    tab = request.GET.get("status", "all")
    counts = {k: 0 for k, _l in TABS}
    for st in qs.values_list("status", flat=True):
        counts[st] = counts.get(st, 0) + 1
        counts["all"] += 1
    if tab != "all" and tab in counts:
        qs = qs.filter(status=tab)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(student__full_name__icontains=q) |
                       Q(tutor__user__full_name__icontains=q) | Q(subject__code__icontains=q) |
                       Q(subject__name_en__icontains=q) | Q(goal__icontains=q))
    upcoming_first = tab in ("all", "PENDING", "CONFIRMED", "RESCHEDULED")
    qs = qs.order_by("scheduled_at" if upcoming_first and tab != "all" else "-scheduled_at")
    return render(request, "core/sessions.html", {"items": qs[:100], "tabs": TABS, "tab": tab, "counts": counts, "q": q})


def _get_session(request, pk):
    s = get_object_or_404(Session.objects.select_related("student", "tutor__user", "subject"), pk=pk)
    if not s.is_party(request.user):
        raise PermissionDenied
    return s


STEPS = [("PENDING", gettext_lazy("Requested")), ("CONFIRMED", gettext_lazy("Confirmed")), ("COMPLETED", gettext_lazy("Completed")), ("REVIEWED", gettext_lazy("Reviewed"))]


@login_required
def session_detail(request, pk):
    s = _get_session(request, pk)
    me = request.user
    is_student, is_tutor = me.id == s.student_id, me.id == s.tutor.user_id
    reviewed = hasattr(s, "review")
    order = ["PENDING", "CONFIRMED", "COMPLETED", "REVIEWED"]
    cur = {"PENDING": 0, "RESCHEDULED": 1, "CONFIRMED": 1, "COMPLETED": 3 if reviewed else 2,
           "DISPUTED": 2, "CANCELLED": -1}[s.status]
    steps = []
    for i, (k, label) in enumerate(STEPS):
        state = "done" if i < cur or (i == cur and k == "REVIEWED") else ("cur" if i == cur else "")
        steps.append((label, state))
    other = s.tutor.user if is_student else s.student
    show_location = s.status in (Session.CONFIRMED, Session.COMPLETED, Session.DISPUTED) or (
        s.status == Session.RESCHEDULED and s.previous_status == Session.CONFIRMED)
    ctx = {
        "s": s, "is_student": is_student, "is_tutor": is_tutor, "steps": steps, "other": other,
        "agenda": s.agenda.select_related("author"), "resources": s.resources.select_related("uploader"),
        "reschedule_form": RescheduleForm(), "resource_form": ResourceForm(), "review_form": ReviewForm(),
        "show_location": show_location, "reviewed": reviewed,
        "can_complete": is_tutor and s.status == Session.CONFIRMED and s.scheduled_at <= timezone.now(),
        "can_review": is_student and s.status == Session.COMPLETED and not reviewed,
        "awaiting_me": s.status == Session.RESCHEDULED and s.proposed_by_id and s.proposed_by_id != me.id and (is_student or is_tutor),
    }
    return render(request, "core/session_detail.html", ctx)


def _tell_other(s, actor, title, body):
    for u in (s.student, s.tutor.user):
        if u.id != actor.id:
            notify(u, title, body, "BOOKING", reverse("session_detail", args=[s.pk]))


def _when(s, dt=None):
    return timezone.localtime(dt or s.scheduled_at).strftime("%d.%m.%Y %H:%M")


@login_required
@require_POST
def session_action(request, pk, action):
    s = _get_session(request, pk)
    me = request.user
    is_student, is_tutor, is_admin = me.id == s.student_id, me.id == s.tutor.user_id, me.is_admin_role
    reason = request.POST.get("reason", "").strip()[:500]
    now = timezone.now()

    if action == "accept" and (is_tutor or is_admin) and s.status == Session.PENDING:
        with transaction.atomic():
            from ..services import has_overlap
            if has_overlap(s.tutor, s.scheduled_at, s.duration_minutes, exclude_id=s.pk):
                messages.error(request, _("You already have a lesson at this time. Propose a new time instead."))
                return redirect("session_detail", pk=pk)
            s.status, s.responded_at = Session.CONFIRMED, s.responded_at or now
            s.save(update_fields=["status", "responded_at"])
        _tell_other(s, me, gettext_lazy("Lesson confirmed"), (gettext_lazy("Your lesson on %(d)s is confirmed."), {"d": _when(s)}))
        messages.success(request, _("Lesson confirmed. The student has been notified."))
    elif action == "decline" and (is_tutor or is_admin) and s.status == Session.PENDING:
        s.status, s.responded_at, s.status_note = Session.CANCELLED, now, "DECLINED: " + reason
        s.save(update_fields=["status", "responded_at", "status_note"])
        _tell_other(s, me, gettext_lazy("Request declined"), (gettext_lazy("The tutor could not take the lesson on %(d)s. Reason: %(r)s"),
                                                   {"d": _when(s), "r": reason or "—"}))
        messages.success(request, _("Request declined."))
    elif action == "cancel" and (is_student or is_tutor or is_admin) and s.status in (Session.PENDING, Session.CONFIRMED, Session.RESCHEDULED):
        if not reason:
            messages.error(request, _("Please give a reason for cancelling."))
            return redirect("session_detail", pk=pk)
        s.status, s.status_note = Session.CANCELLED, "CANCELLED: " + reason
        s.proposed_at = None
        s.save(update_fields=["status", "status_note", "proposed_at"])
        _tell_other(s, me, gettext_lazy("Lesson cancelled"), (gettext_lazy("%(who)s cancelled the lesson on %(d)s. Reason: %(r)s"),
                                                   {"who": str(me), "d": _when(s), "r": reason}))
        messages.success(request, _("Lesson cancelled."))
    elif action == "complete" and (is_tutor or is_admin) and s.status == Session.CONFIRMED:
        if s.scheduled_at > now:
            messages.error(request, _("You can mark a lesson completed only after it has started."))
            return redirect("session_detail", pk=pk)
        s.status = Session.COMPLETED
        s.save(update_fields=["status"])
        _tell_other(s, me, gettext_lazy("Lesson completed"), gettext_lazy("How did it go? Leave a quick review to help other students."))
        messages.success(request, _("Marked as completed."))
    elif action == "dispute" and is_student and s.status == Session.COMPLETED:
        if not reason:
            messages.error(request, _("Please describe the problem."))
            return redirect("session_detail", pk=pk)
        s.previous_status, s.status, s.status_note = s.status, Session.DISPUTED, "DISPUTE: " + reason
        s.save(update_fields=["status", "previous_status", "status_note"])
        ContactInquiry.objects.create(name=str(me), email=me.email, kind="DISPUTE", session_code=s.code,
                                      message=reason, user=me)
        for a in admins():
            notify(a, gettext_lazy("New dispute opened"), (gettext_lazy("Session %(c)s: %(r)s"), {"c": s.code, "r": reason[:100]}),
                   "SYSTEM", "/admin-panel/inquiries/")
        _tell_other(s, me, gettext_lazy("A dispute was opened"), (gettext_lazy("Session %(c)s is under review by our team."), {"c": s.code}))
        messages.success(request, _("Dispute opened. Our team will contact you within 1 business day."))
    elif action == "reschedule" and (is_student or is_tutor) and s.status in (Session.PENDING, Session.CONFIRMED):
        form = RescheduleForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Choose a new date and time and give a reason."))
            return redirect("session_detail", pk=pk)
        new = form.cleaned_data["new_time"]
        new = timezone.make_aware(new) if timezone.is_naive(new) else new
        from ..services import has_overlap
        if new <= now:
            messages.error(request, _("Choose a time in the future."))
        elif has_overlap(s.tutor, new, s.duration_minutes, exclude_id=s.pk):
            messages.error(request, _("The tutor already has a lesson at that time."))
        else:
            s.previous_status, s.status = s.status, Session.RESCHEDULED
            s.proposed_at, s.proposed_by, s.status_note = new, me, "RESCHEDULE: " + form.cleaned_data["reason"]
            s.save(update_fields=["previous_status", "status", "proposed_at", "proposed_by", "status_note"])
            _tell_other(s, me, gettext_lazy("New time proposed"), (gettext_lazy("%(who)s proposed moving the lesson to %(d)s."),
                                                        {"who": str(me), "d": _when(s, new)}))
            messages.success(request, _("New time proposed. Waiting for the other person to respond."))
    elif action in ("accept_time", "decline_time") and s.status == Session.RESCHEDULED and \
            (is_student or is_tutor) and s.proposed_by_id != me.id:
        if action == "accept_time":
            from ..services import has_overlap
            if has_overlap(s.tutor, s.proposed_at, s.duration_minutes, exclude_id=s.pk):
                messages.error(request, _("That time is no longer free."))
                return redirect("session_detail", pk=pk)
            s.scheduled_at, s.status = s.proposed_at, Session.CONFIRMED
            s.responded_at = s.responded_at or now
            _tell_other(s, me, gettext_lazy("New time accepted"), (gettext_lazy("Your lesson is now on %(d)s."), {"d": _when(s, s.proposed_at)}))
            messages.success(request, _("New time accepted. The lesson is confirmed."))
        else:
            s.status = s.previous_status or Session.PENDING
            _tell_other(s, me, gettext_lazy("New time declined"), (gettext_lazy("The original time %(d)s stays."), {"d": _when(s)}))
            messages.success(request, _("Proposal declined. The original time stays."))
        s.proposed_at, s.proposed_by = None, None
        s.save(update_fields=["scheduled_at", "status", "proposed_at", "proposed_by", "responded_at"])
    else:
        raise PermissionDenied
    return redirect("session_detail", pk=pk)


@login_required
@require_POST
def agenda_add(request, pk):
    s = _get_session(request, pk)
    text = request.POST.get("text", "").strip()[:300]
    if text and s.status != Session.CANCELLED:
        AgendaItem.objects.create(session=s, author=request.user, text=text)
        messages.success(request, _("Added to the agenda."))
    return redirect(reverse("session_detail", args=[pk]) + "#agenda")


@login_required
@require_POST
def agenda_toggle(request, pk, item):
    s = _get_session(request, pk)
    a = get_object_or_404(AgendaItem, pk=item, session=s)
    if request.user.id not in (s.tutor.user_id, a.author_id):
        raise PermissionDenied
    a.done = not a.done
    a.save(update_fields=["done"])
    return redirect(reverse("session_detail", args=[pk]) + "#agenda")


@login_required
@require_POST
def recap_save(request, pk):
    s = _get_session(request, pk)
    if request.user.id != s.tutor.user_id:
        raise PermissionDenied
    s.recap = request.POST.get("recap", "").strip()[:3000]
    s.save(update_fields=["recap"])
    notify(s.student, gettext_lazy("Lesson notes added"), gettext_lazy("Your tutor added a recap to your lesson."), "BOOKING",
           reverse("session_detail", args=[s.pk]))
    messages.success(request, _("Recap saved and shared with the student."))
    return redirect(reverse("session_detail", args=[pk]) + "#agenda")


@login_required
@require_POST
def resource_upload(request, pk):
    s = _get_session(request, pk)
    if request.user.id not in (s.student_id, s.tutor.user_id) or s.status == Session.CANCELLED:
        raise PermissionDenied
    res = SessionResource(session=s, uploader=request.user)
    f = request.FILES.get("file")
    if not f:
        messages.error(request, _("Choose a file first."))
        return redirect(reverse("session_detail", args=[pk]) + "#files")
    res.file = f
    res.name = f.name[:120]
    try:
        res.full_clean(exclude=["session", "uploader"])
    except Exception as e:  # ValidationError with messages
        msg = "; ".join(sum(getattr(e, "message_dict", {}).values(), [])) or _("This file type is not allowed.")
        messages.error(request, msg)
        return redirect(reverse("session_detail", args=[pk]) + "#files")
    res.save()
    other = s.tutor.user if request.user.id == s.student_id else s.student
    notify(other, gettext_lazy("New file shared"), (gettext_lazy("%(who)s shared %(f)s."), {"who": str(request.user), "f": res.name}),
           "BOOKING", reverse("session_detail", args=[s.pk]) + "#files")
    messages.success(request, _("File uploaded."))
    return redirect(reverse("session_detail", args=[pk]) + "#files")


@login_required
def resource_download(request, pk, rid):
    s = _get_session(request, pk)
    r = get_object_or_404(SessionResource, pk=rid, session=s)
    return serve_private(r.file, r.name)


@login_required
@require_POST
def resource_delete(request, pk, rid):
    s = _get_session(request, pk)
    r = get_object_or_404(SessionResource, pk=rid, session=s)
    if r.uploader_id != request.user.id:
        raise PermissionDenied
    r.file.delete(save=False)
    r.delete()
    messages.success(request, _("File removed."))
    return redirect(reverse("session_detail", args=[pk]) + "#files")


@login_required
def receipt(request, pk):
    s = _get_session(request, pk)
    from ..services import PACKAGE_LESSONS
    lessons = PACKAGE_LESSONS.get(s.package, 1)
    subtotal = s.price * 100 / (100 - s.discount_pct) if s.discount_pct else s.price
    return render(request, "core/receipt.html", {"s": s, "lessons": lessons, "subtotal": round(subtotal),
                                                 "discount": round(subtotal - s.price), "per_lesson": round(subtotal / lessons)})


@login_required
def leave_review(request, pk):
    s = _get_session(request, pk)
    if request.user.id != s.student_id or s.status != Session.COMPLETED:
        raise PermissionDenied
    if hasattr(s, "review"):
        messages.info(request, _("You already reviewed this lesson."))
        return redirect("session_detail", pk=pk)
    form = ReviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        r = form.save(commit=False)
        r.session = s
        r.tags = ",".join(form.cleaned_data.get("tag_list") or [])
        r.save()
        s.tutor.recalc_rating()
        notify(s.tutor.user, gettext_lazy("New review"), (gettext_lazy("%(who)s rated your lesson %(n)s/5."), {"who": str(request.user), "n": r.rating}),
               "REVIEW", reverse("tutor_detail", args=[s.tutor_id]) + "#reviews")
        messages.success(request, _("Thanks for your review!"))
        return redirect(reverse("session_detail", args=[pk]) + "?reviewed=1")
    return render(request, "core/review_form.html", {"s": s, "form": form, "tags": Review.TAGS})
