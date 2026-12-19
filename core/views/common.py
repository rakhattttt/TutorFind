import mimetypes
import os
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse, Http404

from ..models import Role, User


def is_fetch(request):
    return request.headers.get("X-Requested-With") == "fetch"


def role_required(*roles):
    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role_name not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return deco


admin_required = role_required(Role.ADMIN)
tutor_required = role_required(Role.TUTOR)
student_required = role_required(Role.STUDENT)


def admins():
    return User.objects.filter(Q(role__name=Role.ADMIN) | Q(is_superuser=True), is_banned=False)


def serve_private(fieldfile, download_name=None, inline=False):
    """Stream a private file with safe headers (never executed inline as HTML)."""
    if not fieldfile:
        raise Http404
    try:
        fh = fieldfile.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404
    name = download_name or os.path.basename(fieldfile.name).split("_", 1)[-1]
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    safe_inline = inline and ctype in ("application/pdf", "image/png", "image/jpeg")
    resp = FileResponse(fh, as_attachment=not safe_inline, filename=name, content_type=ctype)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return resp
