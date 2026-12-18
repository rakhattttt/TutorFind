from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg
from django.utils.translation import get_language, gettext_lazy as _


class Role(models.Model):
    STUDENT, TUTOR, ADMIN = "STUDENT", "TUTOR", "ADMIN"
    NAMES = [(STUDENT, _("Student")), (TUTOR, _("Tutor")), (ADMIN, _("Admin"))]

    name = models.CharField(max_length=20, choices=NAMES, unique=True)

    class Meta:
        db_table = "role"

    def __str__(self):
        return self.get_name_display()


class User(AbstractUser):
    role = models.ForeignKey(Role, on_delete=models.PROTECT, null=True, blank=True, related_name="users")
    full_name = models.CharField(_("Full name"), max_length=150, blank=True)
    email = models.EmailField(_("Email"), unique=True)
    preferred_lang = models.CharField(max_length=5, default="en")
    is_banned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user"

    def __str__(self):
        return self.full_name or self.username

    @property
    def role_name(self):
        if self.is_superuser:
            return Role.ADMIN
        return self.role.name if self.role else Role.STUDENT

    @property
    def is_student(self):
        return self.role_name == Role.STUDENT

    @property
    def is_tutor(self):
        return self.role_name == Role.TUTOR

    @property
    def is_admin_role(self):
        return self.role_name == Role.ADMIN


class Subject(models.Model):
    code = models.CharField(_("Code"), max_length=20, unique=True)
    name_en = models.CharField(_("Name (EN)"), max_length=120)
    name_kk = models.CharField(_("Name (KZ)"), max_length=120)
    name_ru = models.CharField(_("Name (RU)"), max_length=120)

    class Meta:
        db_table = "subject"
        ordering = ["code"]

    @property
    def name(self):
        lang = (get_language() or "en")[:2]
        return getattr(self, f"name_{lang}", None) or self.name_en

    def __str__(self):
        return f"{self.code} — {self.name}"


class TutorProfile(models.Model):
    PENDING, APPROVED, REJECTED = "PENDING", "APPROVED", "REJECTED"
    STATUSES = [(PENDING, _("Pending")), (APPROVED, _("Approved")), (REJECTED, _("Rejected"))]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="tutor_profile")
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, related_name="tutors", verbose_name=_("Subject"))
    bio = models.TextField(_("Bio"), blank=True)
    hourly_rate = models.DecimalField(_("Hourly rate (₸)"), max_digits=8, decimal_places=0, default=5000)
    avg_rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    avatar = models.ImageField(_("Avatar"), upload_to="avatars/", blank=True,
                               validators=[FileExtensionValidator(["jpg", "jpeg", "png", "gif", "webp"])])
    certificate = models.FileField(_("Certificate"), upload_to="certificates/", blank=True,
                                   validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])])
    approval_status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)

    class Meta:
        db_table = "tutor_profile"

    def __str__(self):
        return str(self.user)

    def recalc_rating(self):
        avg = Review.objects.filter(session__tutor=self).aggregate(a=Avg("rating"))["a"] or 0
        self.avg_rating = round(avg, 2)
        self.save(update_fields=["avg_rating"])


class Session(models.Model):
    PENDING, CONFIRMED, COMPLETED, CANCELLED = "PENDING", "CONFIRMED", "COMPLETED", "CANCELLED"
    STATUSES = [(PENDING, _("Pending")), (CONFIRMED, _("Confirmed")),
                (COMPLETED, _("Completed")), (CANCELLED, _("Cancelled"))]

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="student_sessions")
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="sessions")
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True)
    scheduled_at = models.DateTimeField(_("Date and time"))
    duration_minutes = models.PositiveIntegerField(_("Duration (minutes)"), default=60,
                                                   validators=[MinValueValidator(30), MaxValueValidator(240)])
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)

    class Meta:
        db_table = "session"
        ordering = ["-scheduled_at"]

    def __str__(self):
        return f"{self.student} → {self.tutor} ({self.scheduled_at:%d.%m.%Y %H:%M})"


class Review(models.Model):
    session = models.OneToOneField(Session, on_delete=models.CASCADE, related_name="review")
    rating = models.PositiveSmallIntegerField(_("Rating"), validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(_("Comment"), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "review"
        ordering = ["-created_at"]


class Message(models.Model):
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_messages")
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_messages")
    body = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        db_table = "message"
        ordering = ["sent_at"]


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    message = models.TextField(blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notification"
        ordering = ["-created_at"]


def notify(user, title, message=""):
    Notification.objects.create(user=user, title=str(title), message=str(message))
