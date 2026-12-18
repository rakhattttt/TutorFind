from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from core import views as v

urlpatterns = [
    path("", v.home, name="home"),
    path("lang/", v.set_language, name="set_language"),
    path("tutors/<int:pk>/", v.tutor_detail, name="tutor_detail"),
    path("register/", v.register, name="register"),
    path("login/", v.TutorLoginView.as_view(), name="login"),
    path("logout/", v.logout_view, name="logout"),
    path("profile/", v.profile, name="profile"),
    path("sessions/", v.sessions, name="sessions"),
    path("sessions/<int:pk>/review/", v.leave_review, name="leave_review"),
    path("sessions/<int:pk>/<str:action>/", v.session_action, name="session_action"),
    path("messages/", v.inbox, name="inbox"),
    path("messages/<int:user_id>/", v.inbox, name="thread"),
    path("notifications/", v.notifications, name="notifications"),
    path("admin-panel/", v.admin_panel, name="admin_panel"),
    path("admin-panel/<str:tab>/", v.admin_panel, name="admin_tab"),
    path("admin-panel/<str:tab>/new/", v.admin_edit, name="admin_new"),
    path("admin-panel/<str:tab>/<int:pk>/edit/", v.admin_edit, name="admin_edit"),
    path("admin-panel/<str:tab>/<int:pk>/delete/", v.admin_delete, name="admin_delete"),
    path("admin-panel/tutors/<int:pk>/status/<str:status>/", v.admin_tutor_status, name="admin_tutor_status"),
    path("admin-panel/users/<int:pk>/ban/", v.admin_toggle_ban, name="admin_toggle_ban"),
    path("django-admin/", admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
