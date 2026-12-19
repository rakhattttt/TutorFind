from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils.translation import gettext as _


class BanMiddleware:
    """Logs out a suspended user on their next request (blocks active sessions immediately)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated and user.is_banned:
            logout(request)
            messages.error(request, _("Your account has been suspended. Contact support."))
            return redirect("login")
        return self.get_response(request)
