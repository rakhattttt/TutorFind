import csv
import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth, TruncWeek
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from ..forms import AdminSubjectForm, AdminUserForm
from ..models import ContactInquiry, Review, Session, Subject, TutorProfile, User, notify
from ..services import tutor_stats
from .common import admin_required, serve_private, tutor_required

TEAL = "#0F766E"
PALETTE = ["#0F766E", "#2563EB", "#D97706", "#7C3AED", "#DB2777", "#64748B", "#059669", "#0891B2"]


def _months(n=6):
    now = timezone.localtime()
    out, y, m = [], now.year, now.month
    for _i in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def _month_label(y, m):
    from datetime import date
    from django.utils.formats import date_format
    return date_format(date(y, m, 1), "M")


@login_required
def dashboard(request):
    u = request.user
    if u.is_admin_role:
        return redirect("admin_panel")
    if u.is_tutor:
        return tutor_studio(request)
    return student_dashboard(request)


def student_dashboard(request):
    me = request.user
    now = timezone.now()
    qs = Session.objects.filter(student=me).select_related("tutor__user", "subject")
    upcoming = qs.filter(status__in=[Session.PENDING, Session.CONFIRMED, Session.RESCHEDULED], scheduled_at__gte=now).order_by("scheduled_at")
    completed = qs.filter(status=Session.COMPLETED)
    minutes = completed.aggregate(m=Sum("duration_minutes"))["m"] or 0
    month_start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_min = completed.filter(scheduled_at__gte=month_start).aggregate(m=Sum("duration_minutes"))["m"] or 0
    by_month = {(d["m"].year, d["m"].month): d["mins"] for d in
                completed.annotate(m=TruncMonth("scheduled_at")).values("m").annotate(mins=Sum("duration_minutes"))}
    months = _months(6)
    by_subject = list(completed.values("subject__code").annotate(mins=Sum("duration_minutes")).order_by("-mins")[:6])
    chart_month = {"type": "bar", "data": {"labels": [_month_label(y, m) for y, m in months], "datasets": [{
        "label": str(_("Hours")), "data": [round(by_month.get(k, 0) / 60, 1) for k in months],
        "backgroundColor": TEAL, "borderRadius": 6, "maxBarThickness": 34}]},
        "options": {"plugins": {"legend": {"display": False}}, "scales": {"y": {"beginAtZero": True, "ticks": {"precision": 0}}, "x": {"grid": {"display": False}}}}}
    chart_subject = {"type": "doughnut", "data": {"labels": [d["subject__code"] or "—" for d in by_subject], "datasets": [{
        "data": [round(d["mins"] / 60, 1) for d in by_subject], "backgroundColor": PALETTE, "borderWidth": 0}]},
        "options": {"cutout": "62%", "plugins": {"legend": {"position": "bottom"}}}}
    to_review = completed.filter(review__isnull=True).order_by("-scheduled_at")[:3]
    seen, book_again = set(), []
    for s in completed.order_by("-scheduled_at"):
        if s.tutor_id not in seen and s.tutor.approval_status == TutorProfile.APPROVED:
            seen.add(s.tutor_id)
            book_again.append(s.tutor)
        if len(book_again) == 3:
            break
    saved = [f.tutor for f in me.favorites.select_related("tutor__user", "tutor__subject")[:6]]
    goal = me.monthly_goal_hours or 10
    return render(request, "dash/student.html", {
        "next": upcoming.first(), "upcoming": upcoming[:5], "kpi": {
            "upcoming": upcoming.count(), "hours": round(minutes / 60, 1), "saved": me.favorites.count(),
            "unread": me.received_messages.filter(is_read=False).count()},
        "chart_month": chart_month, "chart_subject": chart_subject,
        "has_hours": bool(minutes), "goal": goal, "goal_done": round(month_min / 60, 1),
        "goal_pct": min(100, round(month_min / 60 * 100 / goal)) if goal else 0,
        "to_review": to_review, "book_again": book_again, "saved": saved, "saved_ids": {t.pk for t in saved},
    })


def tutor_studio(request):
    me = request.user
    tp, _c = TutorProfile.objects.get_or_create(user=me)
    now = timezone.now()
    qs = Session.objects.filter(tutor=tp).select_related("student", "subject")
    pending = qs.filter(status=Session.PENDING).order_by("scheduled_at")
    proposals = qs.filter(status=Session.RESCHEDULED).exclude(proposed_by=me)
    upcoming = qs.filter(status=Session.CONFIRMED, scheduled_at__gte=now).order_by("scheduled_at")
    in_progress = qs.filter(status=Session.CONFIRMED, scheduled_at__lt=now).order_by("scheduled_at")
    month_start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    earnings = qs.filter(status__in=[Session.CONFIRMED, Session.COMPLETED], scheduled_at__gte=month_start,
                         scheduled_at__lt=(month_start + timedelta(days=32)).replace(day=1)).aggregate(s=Sum("price"))["s"] or 0
    months = _months(6)
    by_month = {(d["m"].year, d["m"].month): float(d["s"]) for d in
                qs.filter(status=Session.COMPLETED).annotate(m=TruncMonth("scheduled_at")).values("m").annotate(s=Sum("price"))}
    top = list(qs.exclude(status=Session.CANCELLED).values("subject__code").annotate(n=Count("id")).order_by("-n")[:5])
    chart_earn = {"type": "line", "data": {"labels": [_month_label(y, m) for y, m in months], "datasets": [{
        "label": "₸", "data": [by_month.get(k, 0) for k in months], "borderColor": TEAL, "backgroundColor": "rgba(15,118,110,.10)",
        "fill": True, "tension": .35, "pointRadius": 3}]},
        "options": {"plugins": {"legend": {"display": False}}, "scales": {"y": {"beginAtZero": True}, "x": {"grid": {"display": False}}}}}
    chart_top = {"type": "bar", "data": {"labels": [d["subject__code"] or "—" for d in top], "datasets": [{
        "label": str(_("Requests")), "data": [d["n"] for d in top], "backgroundColor": "#2563EB", "borderRadius": 6, "maxBarThickness": 28}]},
        "options": {"indexAxis": "y", "plugins": {"legend": {"display": False}}, "scales": {"x": {"beginAtZero": True, "ticks": {"precision": 0}}, "y": {"grid": {"display": False}}}}}
    checklist, completion = tp.completion()
    return render(request, "dash/tutor.html", {
        "tp": tp, "pending": pending, "proposals": proposals, "in_progress": in_progress, "upcoming": upcoming[:5], "stats": tutor_stats(tp),
        "kpi": {"pending": pending.count(), "upcoming": upcoming.count(), "earnings": earnings},
        "chart_earn": chart_earn, "chart_top": chart_top, "has_top": bool(top),
        "checklist": checklist, "completion": completion, "slot_count": tp.slots.count(),
    })


@tutor_required
@require_POST
def tutor_pricing(request):
    tp = request.user.tutor_profile
    tp.offers_trial = request.POST.get("offers_trial") == "on"
    tp.offers_packages = request.POST.get("offers_packages") == "on"
    tp.save(update_fields=["offers_trial", "offers_packages"])
    messages.success(request, _("Pricing options updated."))
    return redirect("dashboard")


# ------------------------------------------------------------------ Admin ops
ADMIN_TABS = ["overview", "verification", "inquiries", "reviews", "users", "subjects", "sessions"]


@admin_required
def admin_panel(request, tab="overview"):
    if tab not in ADMIN_TABS:
        tab = "overview"
    ctx = {"tab": tab, "counts": {
        "verification": TutorProfile.objects.filter(approval_status=TutorProfile.PENDING).count(),
        "inquiries": ContactInquiry.objects.exclude(status="RESOLVED").count(),
        "reviews": Review.objects.filter(is_reported=True, is_hidden=False).count(),
        "disputes": Session.objects.filter(status=Session.DISPUTED).count(),
    }}
    q = request.GET.get("q", "").strip()
    ctx["q"] = q
    if tab == "overview":
        completed = Session.objects.filter(status=Session.COMPLETED)
        ctx["kpi"] = {
            "users": User.objects.count(),
            "tutors": TutorProfile.objects.filter(approval_status=TutorProfile.APPROVED, user__is_banned=False).count(),
            "pending": ctx["counts"]["verification"], "completed": completed.count(),
            "gmv": completed.aggregate(s=Sum("price"))["s"] or 0,
            "rating": round(Review.objects.filter(is_hidden=False).aggregate(a=Avg("rating"))["a"] or 0, 2),
            "open": ctx["counts"]["inquiries"],
        }
        since = timezone.now() - timedelta(weeks=8)
        weekly = {d["w"].date(): d["n"] for d in Session.objects.filter(created_at__gte=since)
                  .annotate(w=TruncWeek("created_at")).values("w").annotate(n=Count("id"))}
        start = (timezone.localtime() - timedelta(weeks=7)).date()
        start = start - timedelta(days=start.weekday())
        weeks = [start + timedelta(weeks=i) for i in range(8)]
        status = dict(Session.objects.values("status").annotate(n=Count("id")).values_list("status", "n"))
        top = list(Session.objects.exclude(status=Session.CANCELLED).values("subject__code").annotate(n=Count("id")).order_by("-n")[:6])
        langs = dict(User.objects.values("preferred_lang").annotate(n=Count("id")).values_list("preferred_lang", "n"))
        st_colors = {"PENDING": "#D97706", "CONFIRMED": "#0F766E", "RESCHEDULED": "#2563EB", "COMPLETED": "#34D399",
                     "CANCELLED": "#E11D48", "DISPUTED": "#7C3AED"}
        ctx["charts"] = {
            "weekly": ({"type": "line", "data": {"labels": [w.strftime("%d.%m") for w in weeks], "datasets": [{
                "label": str(_("Bookings")), "data": [weekly.get(w, 0) for w in weeks], "borderColor": TEAL,
                "backgroundColor": "rgba(15,118,110,.10)", "fill": True, "tension": .35}]},
                "options": {"plugins": {"legend": {"display": False}}, "scales": {"y": {"beginAtZero": True, "ticks": {"precision": 0}}, "x": {"grid": {"display": False}}}}}),
            "status": ({"type": "doughnut", "data": {"labels": [str(dict(Session.STATUSES)[k]) for k in st_colors if status.get(k)],
                "datasets": [{"data": [status[k] for k in st_colors if status.get(k)], "backgroundColor": [c for k, c in st_colors.items() if status.get(k)], "borderWidth": 0}]},
                "options": {"cutout": "62%", "plugins": {"legend": {"position": "bottom"}}}}),
            "subjects": ({"type": "bar", "data": {"labels": [d["subject__code"] or "—" for d in top], "datasets": [{
                "label": str(_("Sessions")), "data": [d["n"] for d in top], "backgroundColor": "#2563EB", "borderRadius": 6, "maxBarThickness": 34}]},
                "options": {"plugins": {"legend": {"display": False}}, "scales": {"y": {"beginAtZero": True, "ticks": {"precision": 0}}, "x": {"grid": {"display": False}}}}}),
            "langs": ({"type": "pie", "data": {"labels": ["English", "Қазақша", "Русский"], "datasets": [{
                "data": [langs.get("en", 0), langs.get("kk", 0), langs.get("ru", 0)], "backgroundColor": ["#0F766E", "#D97706", "#2563EB"], "borderWidth": 0}]},
                "options": {"plugins": {"legend": {"position": "bottom"}}}}),
        }
        ctx["recent"] = Session.objects.select_related("student", "tutor__user", "subject").order_by("-created_at")[:6]
    elif tab == "verification":
        status = request.GET.get("status", "PENDING")
        qs = TutorProfile.objects.select_related("user", "subject")
        if status in dict(TutorProfile.STATUSES):
            qs = qs.filter(approval_status=status)
        ctx["items"], ctx["status"], ctx["statuses"] = qs.order_by("created_at"), status, TutorProfile.STATUSES
    elif tab == "inquiries":
        ctx["items"] = ContactInquiry.objects.select_related("user").order_by("status", "-created_at")
        ctx["disputes"] = Session.objects.filter(status=Session.DISPUTED).select_related("student", "tutor__user")
    elif tab == "reviews":
        ctx["items"] = (Review.objects.filter(Q(is_reported=True) | Q(is_hidden=True))
                        .select_related("session__student", "session__tutor__user").order_by("is_hidden", "-created_at"))
    elif tab == "users":
        qs = User.objects.select_related("role").order_by("-date_joined")
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(full_name__icontains=q) | Q(email__icontains=q))
        ctx["items"] = qs[:200]
    elif tab == "subjects":
        qs = Subject.objects.annotate(n=Count("tutors"))
        if q:
            qs = qs.filter(Q(code__icontains=q) | Q(name_en__icontains=q) | Q(name_kk__icontains=q) | Q(name_ru__icontains=q))
        ctx["items"] = qs
    elif tab == "sessions":
        qs = Session.objects.select_related("student", "tutor__user", "subject").order_by("-scheduled_at")
        if q:
            qs = qs.filter(Q(code__icontains=q) | Q(student__full_name__icontains=q) | Q(tutor__user__full_name__icontains=q))
        ctx["items"] = qs[:200]
    return render(request, "admin_ops/panel.html", ctx)


@admin_required
@require_POST
def admin_verify(request, pk, decision):
    tp = get_object_or_404(TutorProfile, pk=pk)
    reason = request.POST.get("reason", "").strip()[:800]
    if decision == "approve":
        tp.approval_status, tp.admin_feedback = TutorProfile.APPROVED, ""
        notify(tp.user, gettext_lazy("You're verified!"), gettext_lazy("Your tutor profile is now live in search."), "VERIFY", f"/tutors/{tp.pk}/")
    elif decision in ("changes", "reject"):
        if not reason:
            messages.error(request, _("A reason is required."))
            return redirect("admin_tab", tab="verification")
        tp.approval_status = TutorProfile.CHANGES if decision == "changes" else TutorProfile.REJECTED
        tp.admin_feedback = reason
        title = gettext_lazy("Changes requested on your profile") if decision == "changes" else gettext_lazy("Tutor application rejected")
        notify(tp.user, title, reason, "VERIFY", "/dashboard/")
    else:
        return redirect("admin_tab", tab="verification")
    tp.save(update_fields=["approval_status", "admin_feedback"])
    messages.success(request, _("Decision saved and the tutor was notified."))
    return redirect("admin_tab", tab="verification")


@admin_required
def admin_certificate(request, pk):
    tp = get_object_or_404(TutorProfile, pk=pk)
    return serve_private(tp.certificate, inline=True)


@admin_required
@require_POST
def admin_inquiry(request, pk):
    inq = get_object_or_404(ContactInquiry, pk=pk)
    st = request.POST.get("status")
    if st in dict(ContactInquiry.STATUSES):
        inq.status = st
        inq.save(update_fields=["status"])
        messages.success(request, _("Inquiry updated."))
    return redirect("admin_tab", tab="inquiries")


@admin_required
@require_POST
def admin_dispute(request, pk, outcome):
    s = get_object_or_404(Session, pk=pk, status=Session.DISPUTED)
    if outcome == "refund":
        s.status, s.status_note = Session.CANCELLED, "REFUNDED after dispute"
    else:
        s.status = Session.COMPLETED
    s.save(update_fields=["status", "status_note"])
    for u in (s.student, s.tutor.user):
        notify(u, gettext_lazy("Dispute resolved"), (gettext_lazy("Session %(c)s: %(o)s"), {"c": s.code, "o": str(s.get_status_display())}),
               "SYSTEM", f"/sessions/{s.pk}/")
    ContactInquiry.objects.filter(kind="DISPUTE", session_code=s.code).update(status="RESOLVED")
    messages.success(request, _("Dispute resolved."))
    return redirect("admin_tab", tab="inquiries")


@admin_required
@require_POST
def admin_review(request, pk, action):
    r = get_object_or_404(Review, pk=pk)
    if action == "hide":
        r.is_hidden = True
    elif action == "keep":
        r.is_reported, r.is_hidden = False, False
    r.save(update_fields=["is_hidden", "is_reported"])
    r.session.tutor.recalc_rating()
    messages.success(request, _("Review updated."))
    return redirect("admin_tab", tab="reviews")


@admin_required
@require_POST
def admin_toggle_ban(request, pk):
    u = get_object_or_404(User, pk=pk)
    if u == request.user:
        messages.error(request, _("You cannot suspend yourself."))
    else:
        u.is_banned = not u.is_banned
        u.save(update_fields=["is_banned"])
        messages.success(request, _("User suspended.") if u.is_banned else _("User reactivated."))
    return redirect("admin_tab", tab="users")


CRUD = {"users": (User, AdminUserForm), "subjects": (Subject, AdminSubjectForm)}


@admin_required
def admin_edit(request, tab, pk=None):
    if tab not in CRUD:
        return redirect("admin_panel")
    model, form_cls = CRUD[tab]
    obj = get_object_or_404(model, pk=pk) if pk else None
    form = form_cls(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Saved."))
        return redirect("admin_tab", tab=tab)
    return render(request, "admin_ops/form.html", {"form": form, "tab": tab, "obj": obj})


@admin_required
@require_POST
def admin_delete(request, tab, pk):
    if tab not in CRUD:
        return redirect("admin_panel")
    obj = get_object_or_404(CRUD[tab][0], pk=pk)
    if obj == request.user:
        messages.error(request, _("You cannot delete yourself."))
    else:
        obj.delete()
        messages.success(request, _("Deleted."))
    return redirect("admin_tab", tab=tab)


@admin_required
def admin_export(request, kind):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="tutorfind_{kind}_{timezone.localdate():%Y%m%d}.csv"'
    resp.write("\ufeff")  # Excel-friendly UTF-8 (Kazakh/Russian names)
    w = csv.writer(resp)
    if kind == "sessions":
        w.writerow(["code", "scheduled_at", "status", "student", "tutor", "subject", "minutes", "package", "price_kzt"])
        for s in Session.objects.select_related("student", "tutor__user", "subject").order_by("-scheduled_at"):
            w.writerow([s.code, timezone.localtime(s.scheduled_at).strftime("%Y-%m-%d %H:%M"), s.status, s.student,
                        s.tutor.user, s.subject.code if s.subject else "", s.duration_minutes, s.package, s.price])
    elif kind == "tutors":
        w.writerow(["id", "name", "email", "subject", "rate_kzt", "rating", "reviews", "status", "languages", "format"])
        for t in TutorProfile.objects.select_related("user", "subject"):
            w.writerow([t.pk, t.user, t.user.email, t.subject.code if t.subject else "", t.hourly_rate, t.avg_rating,
                        t.review_count, t.approval_status, t.languages, t.delivery])
    elif kind == "earnings":
        w.writerow(["tutor", "completed_sessions", "hours", "gross_kzt"])
        rows = (Session.objects.filter(status=Session.COMPLETED).values("tutor__user__full_name")
                .annotate(n=Count("id"), m=Sum("duration_minutes"), s=Sum("price")).order_by("-s"))
        for r in rows:
            w.writerow([r["tutor__user__full_name"], r["n"], round((r["m"] or 0) / 60, 1), r["s"]])
    else:
        return redirect("admin_panel")
    return resp
