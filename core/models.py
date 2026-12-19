import os
import secrets

from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg
from django.utils import timezone, translation
from django.utils.translation import get_language, gettext_lazy as _

MAX_UPLOAD_MB = 5
LANG_CHOICES = [("en", "English"), ("kk", "Қазақша"), ("ru", "Русский")]


def validate_size(f):
    from django.core.exceptions import ValidationError
    if f and f.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(_("File is too large (max %(mb)s MB).") % {"mb": MAX_UPLOAD_MB})


def _safe_name(folder, filename):
    base, ext = os.path.splitext(filename)
    clean = "".join(ch for ch in base if ch.isalnum() or ch in "-_")[:40] or "file"
    return f"{folder}/{secrets.token_hex(6)}_{clean}{ext.lower()}"


def upload_avatar(instance, filename):
    return _safe_name("avatars", filename)


def upload_cert(instance, filename):
    return _safe_name("certificates", filename)


def upload_resource(instance, filename):
    return _safe_name("resources", filename)


def upload_attachment(instance, filename):
    return _safe_name("attachments", filename)


def private_storage():
    """Private files live outside MEDIA_ROOT and are only served through permission-checked views."""
    from django.conf import settings
    from django.core.files.storage import FileSystemStorage
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


class Role(models.Model):
    STUDENT, TUTOR, ADMIN = "STUDENT", "TUTOR", "ADMIN"
    NAMES = [(STUDENT, _("Student")), (TUTOR, _("Tutor")), (ADMIN, _("Admin"))]

    name = models.CharField(max_length=20, choices=NAMES, unique=True)

    class Meta:
        db_table = "role"

    def __str__(self):
        return str(self.get_name_display())


class User(AbstractUser):
    role = models.ForeignKey(Role, on_delete=models.PROTECT, null=True, blank=True, related_name="users")
    full_name = models.CharField(_("Full name"), max_length=150, blank=True)
    email = models.EmailField(_("Email"), unique=True)
    preferred_lang = models.CharField(max_length=5, default="en")
    is_banned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    avatar = models.ImageField(_("Avatar"), upload_to=upload_avatar, blank=True,
                               validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validate_size])
    university = models.CharField(_("University"), max_length=120, blank=True)
    monthly_goal_hours = models.PositiveIntegerField(_("Monthly learning goal (hours)"), default=10)
    notify_bookings = models.BooleanField(_("Booking updates"), default=True)
    notify_messages = models.BooleanField(_("New messages"), default=True)
    notify_reviews = models.BooleanField(_("Reviews"), default=True)
    notify_system = models.BooleanField(_("Verification and system"), default=True)

    class Meta:
        db_table = "user"

    def __str__(self):
        return self.full_name or self.username

    @property
    def role_name(self):
        if self.is_superuser:
            return Role.ADMIN
        return self.role.name if self.role_id else Role.STUDENT

    @property
    def is_student(self):
        return self.role_name == Role.STUDENT

    @property
    def is_tutor(self):
        return self.role_name == Role.TUTOR

    @property
    def is_admin_role(self):
        return self.role_name == Role.ADMIN

    @property
    def initials(self):
        parts = (self.full_name or self.username).split()
        return "".join(p[0] for p in parts[:2]).upper()

    @property
    def avatar_url(self):
        if self.avatar:
            try:
                if self.avatar.storage.exists(self.avatar.name):
                    return self.avatar.url
            except Exception:
                return ""
        return ""


class Subject(models.Model):
    CATEGORIES = [
        ("MATH", _("Mathematics")), ("CS", _("Computer Science")), ("DATA", _("Data & AI")),
        ("SCI", _("Sciences")), ("LANG", _("Languages")), ("BIZ", _("Business & Economics")),
    ]
    code = models.CharField(_("Code"), max_length=20, unique=True)
    name_en = models.CharField(_("Name (EN)"), max_length=120)
    name_kk = models.CharField(_("Name (KZ)"), max_length=120)
    name_ru = models.CharField(_("Name (RU)"), max_length=120)
    category = models.CharField(_("Category"), max_length=10, choices=CATEGORIES, default="CS")
    icon = models.CharField(_("Icon (Lucide name)"), max_length=40, default="book-open")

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
    PENDING, APPROVED, REJECTED, CHANGES = "PENDING", "APPROVED", "REJECTED", "CHANGES"
    STATUSES = [(PENDING, _("Pending")), (APPROVED, _("Verified")), (REJECTED, _("Rejected")),
                (CHANGES, _("Changes requested"))]
    FORMATS = [("ONLINE", _("Online")), ("INPERSON", _("In-person")), ("HYBRID", _("Hybrid"))]
    LEVELS = [("BEGINNER", _("Beginner")), ("MIDTERM", _("Midterm prep")),
              ("EXAM", _("Exam cram")), ("ADVANCED", _("Advanced"))]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="tutor_profile")
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="tutors", verbose_name=_("Main subject"))
    extra_subjects = models.ManyToManyField(Subject, blank=True, related_name="extra_tutors",
                                            verbose_name=_("Other subjects"))
    bio = models.TextField(_("About me"), blank=True)
    teaching_style = models.TextField(_("Teaching style"), blank=True)
    major = models.CharField(_("Major"), max_length=120, blank=True)
    experience_years = models.PositiveIntegerField(_("Years of experience"), default=1)
    hourly_rate = models.DecimalField(_("Hourly rate (₸)"), max_digits=8, decimal_places=0, default=5000,
                                      validators=[MinValueValidator(1000), MaxValueValidator(50000)])
    avg_rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    review_count = models.PositiveIntegerField(default=0)
    avatar = models.ImageField(_("Avatar"), upload_to=upload_avatar, blank=True,
                               validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validate_size])
    certificate = models.FileField(_("Certificate"), upload_to=upload_cert, storage=private_storage, blank=True,
                                   validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"]), validate_size])
    approval_status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)
    admin_feedback = models.TextField(blank=True)
    languages = models.CharField(_("Teaching languages"), max_length=20, default="en")  # "en,kk,ru"
    delivery = models.CharField(_("Format"), max_length=10, choices=FORMATS, default="ONLINE")
    levels = models.CharField(max_length=60, blank=True)  # "BEGINNER,EXAM"
    offers_trial = models.BooleanField(_("Offer 30-min trial lesson"), default=True)
    offers_packages = models.BooleanField(_("Offer 4/8-lesson packages"), default=True)
    meeting_location = models.CharField(_("Campus meeting place"), max_length=160, blank=True)
    meeting_link = models.URLField(_("Online meeting link"), blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tutor_profile"

    def __str__(self):
        return str(self.user)

    @property
    def is_verified(self):
        return self.approval_status == self.APPROVED

    @property
    def lang_list(self):
        return [l for l in self.languages.split(",") if l]

    @property
    def level_list(self):
        names = dict(self.LEVELS)
        return [(l, names.get(l, l)) for l in self.levels.split(",") if l]

    @property
    def photo_url(self):
        for f in (self.avatar, self.user.avatar):
            if f:
                try:
                    if f.storage.exists(f.name):
                        return f.url
                except Exception:
                    pass
        return ""

    def recalc_rating(self):
        agg = Review.objects.filter(session__tutor=self).aggregate(a=Avg("rating"), n=models.Count("id"))
        self.avg_rating = round(agg["a"] or 0, 2)
        self.review_count = agg["n"] or 0
        self.save(update_fields=["avg_rating", "review_count"])

    def completion(self):
        """Profile completion checklist: list of (key, label, done)."""
        items = [
            ("photo", _("Upload a profile photo"), bool(self.avatar or self.user.avatar)),
            ("bio", _("Write an About me section (80+ characters)"), len(self.bio) >= 80),
            ("style", _("Describe your teaching style"), bool(self.teaching_style)),
            ("subject", _("Choose your main subject"), bool(self.subject_id)),
            ("cert", _("Upload a certificate"), bool(self.certificate)),
            ("avail", _("Add at least 3 weekly time slots"), self.slots.count() >= 3),
            ("major", _("Add your major"), bool(self.major)),
        ]
        done = sum(1 for i in items if i[2])
        return items, round(done * 100 / len(items))


class Availability(models.Model):
    DAYS = [(0, _("Mon")), (1, _("Tue")), (2, _("Wed")), (3, _("Thu")), (4, _("Fri")), (5, _("Sat")), (6, _("Sun"))]
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="slots")
    weekday = models.PositiveSmallIntegerField(choices=DAYS)
    hour = models.PositiveSmallIntegerField(validators=[MinValueValidator(7), MaxValueValidator(22)])

    class Meta:
        db_table = "availability"
        unique_together = ("tutor", "weekday", "hour")
        ordering = ["weekday", "hour"]


class Favorite(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="favorites")
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="favorited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "favorite"
        unique_together = ("user", "tutor")


class Session(models.Model):
    PENDING, CONFIRMED, RESCHEDULED, COMPLETED, CANCELLED, DISPUTED = (
        "PENDING", "CONFIRMED", "RESCHEDULED", "COMPLETED", "CANCELLED", "DISPUTED")
    STATUSES = [(PENDING, _("Pending")), (CONFIRMED, _("Confirmed")), (RESCHEDULED, _("Reschedule proposed")),
                (COMPLETED, _("Completed")), (CANCELLED, _("Cancelled")), (DISPUTED, _("Disputed"))]
    PACKAGES = [("SINGLE", _("Single session")), ("PACK4", _("4-lesson pack (−10%)")),
                ("PACK8", _("8-lesson pack (−15%)"))]
    FORMATS = [("ONLINE", _("Online")), ("INPERSON", _("In-person"))]

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="student_sessions")
    tutor = models.ForeignKey(TutorProfile, on_delete=models.CASCADE, related_name="sessions")
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True)
    scheduled_at = models.DateTimeField(_("Date and time"))
    duration_minutes = models.PositiveIntegerField(_("Duration (minutes)"), default=60,
                                                   validators=[MinValueValidator(30), MaxValueValidator(240)])
    status = models.CharField(max_length=12, choices=STATUSES, default=PENDING)
    package = models.CharField(max_length=6, choices=PACKAGES, default="SINGLE")
    delivery = models.CharField(max_length=10, choices=FORMATS, default="ONLINE")
    is_trial = models.BooleanField(default=False)
    rate = models.DecimalField(max_digits=8, decimal_places=0, default=0)
    discount_pct = models.PositiveSmallIntegerField(default=0)
    price = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    goal = models.TextField(_("What do you want to work on?"), blank=True)
    recap = models.TextField(blank=True)
    code = models.CharField(max_length=12, unique=True, null=True, blank=True)
    proposed_at = models.DateTimeField(null=True, blank=True)
    proposed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    previous_status = models.CharField(max_length=12, blank=True)
    status_note = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "session"
        ordering = ["-scheduled_at"]

    def __str__(self):
        return f"{self.code or self.pk}: {self.student} → {self.tutor}"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = "TF-" + secrets.token_hex(3).upper()
        super().save(*args, **kwargs)

    @property
    def ends_at(self):
        return self.scheduled_at + timezone.timedelta(minutes=self.duration_minutes)

    @property
    def is_upcoming(self):
        return self.status in (self.PENDING, self.CONFIRMED, self.RESCHEDULED) and self.scheduled_at > timezone.now()

    def is_party(self, user):
        return user.is_authenticated and (user.id == self.student_id or user.id == self.tutor.user_id or user.is_admin_role)


class AgendaItem(models.Model):
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="agenda")
    author = models.ForeignKey(User, on_delete=models.CASCADE)
    text = models.CharField(max_length=300)
    done = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "agenda_item"
        ordering = ["created_at"]


class SessionResource(models.Model):
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="resources")
    uploader = models.ForeignKey(User, on_delete=models.CASCADE)
    file = models.FileField(upload_to=upload_resource, storage=private_storage, validators=[
        FileExtensionValidator(["pdf", "png", "jpg", "jpeg", "docx", "zip"]), validate_size])
    name = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "session_resource"
        ordering = ["-created_at"]


class Review(models.Model):
    TAGS = [("clear", _("Explains clearly")), ("patient", _("Patient")), ("exam", _("Exam-focused")),
            ("punctual", _("Punctual")), ("prepared", _("Well prepared")), ("friendly", _("Friendly"))]
    session = models.OneToOneField(Session, on_delete=models.CASCADE, related_name="review")
    rating = models.PositiveSmallIntegerField(_("Rating"), validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(_("Comment"), blank=True)
    tags = models.CharField(max_length=80, blank=True)
    helpful_by = models.ManyToManyField(User, blank=True, related_name="helpful_reviews")
    is_reported = models.BooleanField(default=False)
    report_reason = models.CharField(max_length=200, blank=True)
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "review"
        ordering = ["-created_at"]

    @property
    def tag_list(self):
        names = dict(self.TAGS)
        return [(t, names[t]) for t in self.tags.split(",") if t in names]


class Message(models.Model):
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_messages")
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_messages")
    body = models.TextField(blank=True)
    attachment = models.FileField(upload_to=upload_attachment, storage=private_storage, blank=True, validators=[
        FileExtensionValidator(["pdf", "png", "jpg", "jpeg"]), validate_size])
    sent_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        db_table = "message"
        ordering = ["sent_at"]

    @property
    def attachment_name(self):
        return os.path.basename(self.attachment.name).split("_", 1)[-1] if self.attachment else ""


class Notification(models.Model):
    CATEGORIES = [("BOOKING", _("Bookings")), ("MESSAGE", _("Messages")), ("REVIEW", _("Reviews")),
                  ("VERIFY", _("Verification")), ("SYSTEM", _("System"))]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    category = models.CharField(max_length=10, choices=CATEGORIES, default="SYSTEM")
    title = models.CharField(max_length=200)
    message = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notification"
        ordering = ["-created_at"]


class ContactInquiry(models.Model):
    KINDS = [("GENERAL", _("General question")), ("DISPUTE", _("Session dispute")),
             ("TUTOR", _("Becoming a tutor")), ("BUG", _("Report a problem"))]
    STATUSES = [("OPEN", _("Open")), ("PROGRESS", _("In progress")), ("RESOLVED", _("Resolved"))]
    name = models.CharField(_("Your name"), max_length=120)
    email = models.EmailField(_("Email"))
    kind = models.CharField(_("Topic"), max_length=10, choices=KINDS, default="GENERAL")
    session_code = models.CharField(_("Session code (optional)"), max_length=12, blank=True)
    message = models.TextField(_("Message"))
    status = models.CharField(max_length=10, choices=STATUSES, default="OPEN")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contact_inquiry"
        ordering = ["-created_at"]


PREF_FIELD = {"BOOKING": "notify_bookings", "MESSAGE": "notify_messages", "REVIEW": "notify_reviews",
              "VERIFY": "notify_system", "SYSTEM": "notify_system"}


def notify(user, title, message="", category="SYSTEM", link=""):
    """Create a notification written in the receiver's language; respects their preferences."""
    if not getattr(user, PREF_FIELD.get(category, "notify_system"), True):
        return None
    def render(x):
        # x is a lazy string, or (lazy_template, params) so it is translated in the receiver's language
        if isinstance(x, tuple):
            return str(x[0]) % x[1]
        return str(x)

    with translation.override(user.preferred_lang or "en"):
        return Notification.objects.create(user=user, category=category, title=render(title),
                                           message=render(message), link=link)
