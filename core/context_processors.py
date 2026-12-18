def nav_counts(request):
    if not request.user.is_authenticated:
        return {}
    return {
        "unread_notifications": request.user.notifications.filter(is_read=False).count(),
        "unread_messages": request.user.received_messages.filter(is_read=False).count(),
    }
