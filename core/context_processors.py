LANG_LINKS = [("en", "EN"), ("kk", "KZ"), ("ru", "RU")]


def nav_counts(request):
    ctx = {"lang_links": LANG_LINKS}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        ctx["unread_notifications"] = user.notifications.filter(is_read=False).count()
        ctx["unread_messages"] = user.received_messages.filter(is_read=False).count()
    return ctx
