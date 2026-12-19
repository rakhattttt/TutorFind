from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _

from core.services import money as _money

register = template.Library()

LANG_LABEL = {"en": "EN", "kk": "KZ", "ru": "RU"}


@register.filter
def money(value):
    return _money(value)


@register.filter
def lang_label(code):
    return LANG_LABEL.get(code, code.upper())


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def split(value, sep=","):
    return [v for v in (value or "").split(sep) if v]


@register.filter
def percent(part, whole):
    try:
        return round(int(part) * 100 / int(whole)) if int(whole) else 0
    except (TypeError, ValueError):
        return 0


@register.simple_tag
def stars(rating, size=16):
    """Five Lucide stars, filled up to the rounded rating."""
    try:
        r = float(rating or 0)
    except (TypeError, ValueError):
        r = 0
    full = int(round(r))
    out = []
    for i in range(1, 6):
        cls = "star on" if i <= full else "star"
        out.append(f'<i data-lucide="star" class="{cls}" style="width:{size}px;height:{size}px"></i>')
    label = _("%(r)s out of 5") % {"r": f"{r:.1f}"}
    return format_html('<span class="stars" role="img" aria-label="{}">{}</span>', label,
                       mark_safe("".join(out)))


@register.simple_tag
def avatar(user=None, tutor=None, size="md"):
    """Photo if it exists on disk, otherwise crisp initials avatar."""
    url = ""
    if tutor is not None:
        url = tutor.photo_url
        user = tutor.user
    elif user is not None:
        url = user.avatar_url
    if user is None:
        return ""
    if url:
        return format_html('<img class="avatar avatar-{}" src="{}" alt="{}">', size, url, str(user))
    hue = (sum(ord(c) for c in user.username) * 37) % 360
    return format_html('<span class="avatar avatar-{} initials" style="--h:{}" aria-hidden="true">{}</span>',
                       size, hue, user.initials)


@register.simple_tag(takes_context=True)
def qs(context, **kwargs):
    """Current query string with some keys replaced (None/'' removes)."""
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        if v in (None, ""):
            q.pop(k, None)
        else:
            q[k] = v
    return q.urlencode()


@register.simple_tag(takes_context=True)
def qs_remove(context, key, value=None):
    q = context["request"].GET.copy()
    if value is None:
        q.pop(key, None)
    else:
        vals = [v for v in q.getlist(key) if v != str(value)]
        q.setlist(key, vals)
    q.pop("page", None)
    return q.urlencode()
