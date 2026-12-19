from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.http import require_POST

from ..models import Message, Notification, Session, User, notify
from .common import is_fetch, serve_private

STARTERS = [gettext_lazy("Hi! Are you free before Friday's midterm?"), gettext_lazy("Could we go over last week's homework?"),
            gettext_lazy("Can we switch this lesson to online?"), gettext_lazy("Thank you for the lesson!")]


def _threads(me):
    msgs = (Message.objects.filter(Q(sender=me) | Q(receiver=me)).select_related("sender__role", "receiver__role")
            .order_by("-sent_at")[:500])
    unread = dict(Message.objects.filter(receiver=me, is_read=False).values("sender").annotate(n=Count("id"))
                  .values_list("sender", "n"))
    seen, out = set(), []
    for m in msgs:
        other = m.receiver if m.sender_id == me.id else m.sender
        if other.id in seen:
            continue
        seen.add(other.id)
        out.append({"user": other, "last": m, "unread": unread.get(other.id, 0)})
    return out


def _bubbles(me, qs, prev_day=None):
    return render_to_string("partials/bubbles.html", {"msgs": qs, "me": me, "prev_day": prev_day})


@login_required
def inbox(request, user_id=None):
    me = request.user
    threads = _threads(me)
    other, thread, rail_session, rail_tutor = None, [], None, None
    if user_id:
        other = get_object_or_404(User.objects.select_related("role"), pk=user_id, is_banned=False)
        if other.id == me.id:
            return redirect("inbox")
        Message.objects.filter(sender=other, receiver=me, is_read=False).update(is_read=True)
        thread = list(Message.objects.filter(Q(sender=me, receiver=other) | Q(sender=other, receiver=me))
                      .select_related("sender").order_by("sent_at")[:300])
        for th in threads:
            if th["user"].id == other.id:
                th["unread"] = 0
        if other.id not in {t["user"].id for t in threads}:
            threads.insert(0, {"user": other, "last": None, "unread": 0})
        rail_session = (Session.objects.filter(Q(student=me, tutor__user=other) | Q(student=other, tutor__user=me))
                        .select_related("tutor__user", "subject").order_by("-scheduled_at").first())
        rail_tutor = getattr(other, "tutor_profile", None) if other.is_tutor else (
            getattr(me, "tutor_profile", None) if me.is_tutor else None)
    return render(request, "core/inbox.html", {
        "threads": threads, "other": other, "thread_html": _bubbles(me, thread) if other else "",
        "last_id": thread[-1].id if thread else 0, "rail_session": rail_session, "rail_tutor": rail_tutor,
        "starters": STARTERS,
    })


@login_required
@require_POST
def send_message(request, user_id):
    me = request.user
    other = get_object_or_404(User, pk=user_id, is_banned=False)
    if other.id == me.id:
        raise PermissionDenied
    body = request.POST.get("body", "").strip()[:4000]
    f = request.FILES.get("attachment")
    if not body and not f:
        if is_fetch(request):
            return JsonResponse({"error": "empty"}, status=400)
        return redirect("thread", user_id=user_id)
    m = Message(sender=me, receiver=other, body=body)
    if f:
        m.attachment = f
        try:
            m.full_clean(exclude=["sender", "receiver"])
        except Exception as e:
            msg = "; ".join(sum(getattr(e, "message_dict", {}).values(), [])) or _("This file type is not allowed.")
            messages.error(request, msg)
            return redirect("thread", user_id=user_id)
    m.save()
    notify(other, gettext_lazy("New message"), (gettext_lazy("%(name)s: %(text)s"), {"name": str(me), "text": (body or m.attachment_name)[:80]}),
           "MESSAGE", reverse("thread", args=[me.id]))
    if is_fetch(request):
        return JsonResponse({"ok": True, "id": m.id})
    return redirect("thread", user_id=user_id)


@login_required
def poll_messages(request, user_id):
    me = request.user
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0
    qs = list(Message.objects.filter(Q(sender=me, receiver_id=user_id) | Q(sender_id=user_id, receiver=me), id__gt=after)
              .select_related("sender").order_by("sent_at"))
    if not qs:
        return JsonResponse({"html": "", "last": after})
    Message.objects.filter(sender_id=user_id, receiver=me, is_read=False).update(is_read=True)
    prev = Message.objects.filter(Q(sender=me, receiver_id=user_id) | Q(sender_id=user_id, receiver=me),
                                  id__lte=after).order_by("-sent_at").first()
    return JsonResponse({"html": _bubbles(me, qs, prev.sent_at.date() if prev else None), "last": qs[-1].id})


@login_required
def message_file(request, mid):
    m = get_object_or_404(Message, pk=mid)
    if request.user.id not in (m.sender_id, m.receiver_id):
        raise PermissionDenied
    return serve_private(m.attachment, m.attachment_name, inline=True)


@login_required
def notifications(request):
    me = request.user
    if request.method == "POST":
        qs = me.notifications.filter(is_read=False)
        if request.POST.get("id"):
            qs = qs.filter(pk=request.POST["id"])
        qs.update(is_read=True)
        if is_fetch(request):
            return JsonResponse({"ok": True})
        messages.success(request, _("Marked as read."))
        nxt = request.POST.get("next") or request.META.get("HTTP_REFERER") or reverse("notifications")
        return redirect(nxt if nxt.startswith("/") or request.get_host() in nxt else reverse("notifications"))
    cat = request.GET.get("cat", "")
    only_unread = request.GET.get("unread") == "1"
    qs = me.notifications.all()
    counts = dict(qs.filter(is_read=False).values("category").annotate(n=Count("id")).values_list("category", "n"))
    if cat in dict(Notification.CATEGORIES):
        qs = qs.filter(category=cat)
    if only_unread:
        qs = qs.filter(is_read=False)
    return render(request, "core/notifications.html", {"items": qs[:100], "cat": cat, "only_unread": only_unread,
                                                       "cats": Notification.CATEGORIES, "counts": counts})


@login_required
def notification_go(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    n.is_read = True
    n.save(update_fields=["is_read"])
    link = n.link if n.link.startswith("/") and not n.link.startswith("//") else reverse("notifications")
    return redirect(link)


@login_required
def notifications_feed(request):
    items = request.user.notifications.all()[:8]
    return JsonResponse({"html": render_to_string("partials/notif_items.html", {"items": items}, request=request)})
