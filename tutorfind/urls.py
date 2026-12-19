from django.conf import settings
from django.contrib import admin
from django.urls import path, re_path
from django.views.static import serve

from core.views import account, dash, inbox, market, public, sessions as sv

handler404 = "core.views.public.error_404"
handler500 = "core.views.public.error_500"

INFO_PAGES = ["about", "how_it_works", "become_tutor", "safety", "faq", "terms", "privacy"]

urlpatterns = [
    path("", public.home, name="home"),
    path("lang/", public.set_language, name="set_language"),
    path("match/", public.match, name="match"),
    path("contact/", public.contact, name="contact"),
    path("about/", public.page, {"name": "about"}, name="about"),
    path("how-it-works/", public.page, {"name": "how_it_works"}, name="how_it_works"),
    path("become-a-tutor/", public.page, {"name": "become_tutor"}, name="become_tutor"),
    path("safety/", public.page, {"name": "safety"}, name="safety"),
    path("faq/", public.page, {"name": "faq"}, name="faq"),
    path("terms/", public.page, {"name": "terms"}, name="terms"),
    path("privacy/", public.page, {"name": "privacy"}, name="privacy"),

    path("tutors/", market.tutors, name="tutors"),
    path("tutors/compare/", market.compare, name="compare"),
    path("tutors/<int:pk>/", market.tutor_detail, name="tutor_detail"),
    path("tutors/<int:pk>/quote/", market.tutor_quote, name="tutor_quote"),
    path("tutors/<int:pk>/book/", market.book, name="book"),
    path("tutors/<int:pk>/favorite/", market.favorite_toggle, name="favorite"),
    path("tutors/<int:pk>/certificate/", market.certificate, name="certificate"),
    path("reviews/<int:pk>/helpful/", market.review_helpful, name="review_helpful"),
    path("reviews/<int:pk>/report/", market.review_report, name="review_report"),

    path("register/", account.register, name="register"),
    path("login/", account.TutorLoginView.as_view(), name="login"),
    path("logout/", account.logout_view, name="logout"),
    path("settings/", account.settings_view, name="settings"),
    path("profile/", account.settings_view, name="profile"),

    path("dashboard/", dash.dashboard, name="dashboard"),
    path("dashboard/pricing/", dash.tutor_pricing, name="tutor_pricing"),

    path("sessions/", sv.session_list, name="sessions"),
    path("sessions/<int:pk>/", sv.session_detail, name="session_detail"),
    path("sessions/<int:pk>/review/", sv.leave_review, name="leave_review"),
    path("sessions/<int:pk>/receipt/", sv.receipt, name="receipt"),
    path("sessions/<int:pk>/agenda/", sv.agenda_add, name="agenda_add"),
    path("sessions/<int:pk>/agenda/<int:item>/toggle/", sv.agenda_toggle, name="agenda_toggle"),
    path("sessions/<int:pk>/recap/", sv.recap_save, name="recap_save"),
    path("sessions/<int:pk>/files/", sv.resource_upload, name="resource_upload"),
    path("sessions/<int:pk>/files/<int:rid>/", sv.resource_download, name="resource_download"),
    path("sessions/<int:pk>/files/<int:rid>/delete/", sv.resource_delete, name="resource_delete"),
    path("sessions/<int:pk>/<str:action>/", sv.session_action, name="session_action"),

    path("messages/", inbox.inbox, name="inbox"),
    path("messages/<int:user_id>/", inbox.inbox, name="thread"),
    path("messages/<int:user_id>/send/", inbox.send_message, name="send_message"),
    path("messages/<int:user_id>/poll/", inbox.poll_messages, name="poll_messages"),
    path("messages/file/<int:mid>/", inbox.message_file, name="message_file"),
    path("notifications/", inbox.notifications, name="notifications"),
    path("notifications/feed/", inbox.notifications_feed, name="notifications_feed"),
    path("notifications/<int:pk>/go/", inbox.notification_go, name="notification_go"),

    path("admin-panel/", dash.admin_panel, name="admin_panel"),
    path("admin-panel/export/<str:kind>/", dash.admin_export, name="admin_export"),
    path("admin-panel/verify/<int:pk>/<str:decision>/", dash.admin_verify, name="admin_verify"),
    path("admin-panel/certificate/<int:pk>/", dash.admin_certificate, name="admin_certificate"),
    path("admin-panel/inquiry/<int:pk>/", dash.admin_inquiry, name="admin_inquiry"),
    path("admin-panel/dispute/<int:pk>/<str:outcome>/", dash.admin_dispute, name="admin_dispute"),
    path("admin-panel/review/<int:pk>/<str:action>/", dash.admin_review, name="admin_review"),
    path("admin-panel/users/<int:pk>/ban/", dash.admin_toggle_ban, name="admin_toggle_ban"),
    path("admin-panel/<str:tab>/new/", dash.admin_edit, name="admin_new"),
    path("admin-panel/<str:tab>/<int:pk>/edit/", dash.admin_edit, name="admin_edit"),
    path("admin-panel/<str:tab>/<int:pk>/delete/", dash.admin_delete, name="admin_delete"),
    path("admin-panel/<str:tab>/", dash.admin_panel, name="admin_tab"),

    path("django-admin/", admin.site.urls),
    # public media = avatars only; private files go through permission-checked views above
    re_path(r"^media/(?P<path>avatars/.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
