from datetime import timedelta
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw

from core.models import Message, Notification, Review, Role, Session, Subject, TutorProfile, User

PASSWORD = "demo1234"


def make_avatar(letter, color):
    img = Image.new("RGB", (200, 200), color)
    d = ImageDraw.Draw(img)
    d.ellipse((60, 40, 140, 120), fill=(255, 255, 255))
    d.ellipse((30, 120, 170, 260), fill=(255, 255, 255))
    buf = BytesIO()
    img.save(buf, "PNG")
    return ContentFile(buf.getvalue(), name=f"{letter}.png")


def make_pdf(title):
    # minimal valid one-page PDF
    text = f"Certificate of Qualification - {title}"
    stream = f"BT /F1 20 Tf 60 700 Td ({text}) Tj ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n"
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
    return ContentFile(out.encode("latin-1"), name="certificate.pdf")


class Command(BaseCommand):
    help = "Fill the database with demo data for the exam presentation."

    def handle(self, *args, **opts):
        self.stdout.write("Clearing old data...")
        for m in (Notification, Message, Review, Session, TutorProfile, Subject):
            m.objects.all().delete()
        User.objects.all().delete()

        roles = {}
        for name in (Role.STUDENT, Role.TUTOR, Role.ADMIN):
            roles[name], _ = Role.objects.get_or_create(name=name)

        def mk(username, full_name, role, **kw):
            u = User(username=username, full_name=full_name, email=f"{username}@tutorfind.kz", role=roles[role], **kw)
            u.set_password(PASSWORD)
            u.save()
            return u

        admin = mk("admin", "Site Administrator", Role.ADMIN, is_staff=True, is_superuser=True)
        aigerim = mk("aigerim", "Aigerim Nurlanovna", Role.TUTOR)
        daniyar = mk("daniyar", "Daniyar Seitkali", Role.TUTOR)
        marat = mk("marat", "Marat Ospanov", Role.TUTOR)
        alikhan = mk("alikhan", "Alikhan Bekov", Role.STUDENT)
        dana = mk("dana", "Dana Serikkyzy", Role.STUDENT)

        subjects = {}
        for code, en, kk, ru in [
            ("CS101", "Introduction to Programming", "Бағдарламалауға кіріспе", "Введение в программирование"),
            ("MATH201", "Calculus II", "Математикалық талдау II", "Математический анализ II"),
            ("DB301", "Database Systems", "Деректер қоры жүйелері", "Системы баз данных"),
            ("ENG102", "Academic English", "Академиялық ағылшын тілі", "Академический английский"),
        ]:
            subjects[code] = Subject.objects.create(code=code, name_en=en, name_kk=kk, name_ru=ru)

        def tutor(user, subj, rate, bio, status, color):
            tp = TutorProfile(user=user, subject=subjects[subj], hourly_rate=rate, bio=bio, approval_status=status)
            tp.avatar.save(f"{user.username}.png", make_avatar(user.username[0], color), save=False)
            tp.certificate.save(f"{user.username}_cert.pdf", make_pdf(user.full_name), save=False)
            tp.save()
            return tp

        t1 = tutor(aigerim, "CS101", 6000, "Python and C# tutor, 4 years of experience. Patient and practical — we write real code every lesson.", TutorProfile.APPROVED, (47, 91, 234))
        t2 = tutor(daniyar, "MATH201", 5000, "Calculus and linear algebra. I explain from zero with lots of examples.", TutorProfile.APPROVED, (31, 157, 85))
        tutor(marat, "DB301", 7000, "SQL, PostgreSQL and database design. Former backend developer.", TutorProfile.PENDING, (217, 130, 0))

        now = timezone.now()
        s1 = Session.objects.create(student=alikhan, tutor=t1, subject=t1.subject, scheduled_at=now - timedelta(days=7), duration_minutes=90, status=Session.COMPLETED)
        Session.objects.create(student=alikhan, tutor=t2, subject=t2.subject, scheduled_at=now - timedelta(days=3), duration_minutes=60, status=Session.COMPLETED)
        Session.objects.create(student=alikhan, tutor=t1, subject=t1.subject, scheduled_at=now + timedelta(days=2), duration_minutes=60, status=Session.PENDING)
        Review.objects.create(session=s1, rating=5, comment="Very patient tutor, explained loops and OOP clearly!")
        t1.recalc_rating()

        Message.objects.create(sender=alikhan, receiver=aigerim, body="Hello! Can we focus on classes and objects next time?")
        Message.objects.create(sender=aigerim, receiver=alikhan, body="Of course! Please bring your homework, we will go through it together.")
        Message.objects.create(sender=alikhan, receiver=aigerim, body="Great, thank you! See you on Saturday.", is_read=False)

        Notification.objects.create(user=aigerim, title="New session request", message="Alikhan Bekov booked a session.")
        Notification.objects.create(user=alikhan, title="Session status updated", message="Your Calculus II session is completed. Leave a review!")
        Notification.objects.create(user=admin, title="New tutor registered", message="Marat Ospanov is waiting for approval.")

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. All passwords: {PASSWORD}\n"
            "  admin   (ADMIN)\n  aigerim, daniyar (TUTOR, approved)  marat (TUTOR, pending)\n"
            "  alikhan (STUDENT, active)  dana (STUDENT, for ban test)"))
