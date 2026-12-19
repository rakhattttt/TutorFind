"""Demo data for the TutorFind presentation.

    python manage.py seed_demo           # creates data once; safe to re-run (keeps existing data)
    python manage.py seed_demo --reset   # wipes ALL data and recreates the demo
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import (AgendaItem, Availability, ContactInquiry, Favorite, Message, Notification, Review, Role,
                         Session, SessionResource, Subject, TutorProfile, User)
from core.services import quote

PASSWORD = "demo1234"

SUBJECTS = [
    # code, en, kk, ru, category, icon
    ("MATH201", "Calculus", "Математикалық талдау", "Математический анализ", "MATH", "sigma"),
    ("MATH210", "Linear Algebra", "Сызықтық алгебра", "Линейная алгебра", "MATH", "grid-3x3"),
    ("MATH220", "Discrete Math", "Дискретті математика", "Дискретная математика", "MATH", "binary"),
    ("CS201", "Algorithms & Data Structures", "Алгоритмдер және деректер құрылымы", "Алгоритмы и структуры данных", "CS", "git-branch"),
    ("CS101", "Python & Django", "Python және Django", "Python и Django", "CS", "code-xml"),
    ("CS350", "Machine Learning", "Машиналық оқыту", "Машинное обучение", "DATA", "brain-circuit"),
    ("CS230", "Databases / SQL", "Деректер қоры / SQL", "Базы данных / SQL", "DATA", "database"),
    ("CS310", "Computer Networks", "Компьютерлік желілер", "Компьютерные сети", "CS", "network"),
    ("SEC300", "Cybersecurity", "Киберқауіпсіздік", "Кибербезопасность", "CS", "shield"),
    ("ENG150", "English / IELTS", "Ағылшын тілі / IELTS", "Английский / IELTS", "LANG", "languages"),
    ("KAZ101", "Kazakh Language", "Қазақ тілі", "Казахский язык", "LANG", "book-open-text"),
    ("PHYS101", "Physics", "Физика", "Физика", "SCI", "atom"),
    ("ECON101", "Economics", "Экономика", "Экономика", "BIZ", "trending-up"),
]

# username, full name, main subject, extra subjects, rate, langs, delivery, levels, years, major, university, status, cert
TUTORS = [
    ("aigerim", "Aigerim Nurlanovna", "CS101", ["CS230", "CS201"], 6000, "en,kk,ru", "HYBRID", "BEGINNER,MIDTERM,EXAM", 4, "MSc Software Engineering", "KBTU", "APPROVED", True),
    ("daniyar", "Daniyar Seitkali", "MATH201", ["MATH210"], 5000, "kk,ru", "INPERSON", "MIDTERM,EXAM", 3, "Applied Mathematics", "KBTU", "APPROVED", True),
    ("madina", "Madina Zhaksylykova", "MATH210", ["MATH201", "MATH220"], 5500, "en,kk", "ONLINE", "BEGINNER,ADVANCED", 5, "Mathematics, PhD candidate", "Nazarbayev University", "APPROVED", True),
    ("arman", "Arman Bekturov", "CS201", ["CS101"], 8000, "en,ru", "ONLINE", "EXAM,ADVANCED", 6, "Software Engineer at Kaspi.kz", "KBTU", "APPROVED", True),
    ("elena", "Elena Kovalenko", "PHYS101", ["MATH201"], 4500, "ru", "INPERSON", "BEGINNER,MIDTERM", 9, "Physics teacher", "KazNU", "APPROVED", False),
    ("timur", "Timur Ismailov", "CS350", ["CS101", "CS201"], 12000, "en,ru", "ONLINE", "ADVANCED", 7, "Data Scientist", "Nazarbayev University", "APPROVED", True),
    ("aruzhan", "Aruzhan Serikbayeva", "ENG150", ["KAZ101"], 7000, "en,kk", "HYBRID", "BEGINNER,EXAM", 4, "IELTS 8.5, Linguistics", "KIMEP", "APPROVED", True),
    ("nurlan", "Nurlan Abenov", "CS230", ["CS101"], 6500, "kk,ru,en", "ONLINE", "MIDTERM,ADVANCED", 5, "Backend developer", "AITU", "APPROVED", True),
    ("sofia", "Sofia Lee", "ENG150", [], 9000, "en", "ONLINE", "EXAM,ADVANCED", 8, "CELTA, IELTS examiner", "KIMEP", "APPROVED", True),
    ("yerlan", "Yerlan Mukhamedzhanov", "CS310", ["SEC300"], 5000, "kk,ru", "INPERSON", "MIDTERM,EXAM", 3, "Network engineer, CCNA", "AITU", "APPROVED", False),
    ("kamila", "Kamila Akhmetova", "ECON101", [], 4000, "ru,kk", "HYBRID", "BEGINNER,MIDTERM", 2, "Economics, 4th year", "Narxoz", "APPROVED", True),
    ("dmitry", "Dmitry Volkov", "SEC300", ["CS310"], 10000, "ru,en", "ONLINE", "ADVANCED", 8, "Pentester, OSCP", "KBTU", "APPROVED", True),
    ("zarina", "Zarina Tulegenova", "KAZ101", [], 3000, "kk,ru", "HYBRID", "BEGINNER", 6, "Kazakh philology", "KazNU", "APPROVED", True),
    ("bekzat", "Bekzat Ospanov", "MATH220", ["CS201"], 3500, "kk,en", "ONLINE", "MIDTERM,EXAM", 2, "Computer Science, 4th year", "KBTU", "APPROVED", False),
    ("alina", "Alina Pak", "CS101", ["CS230"], 4500, "ru,en", "ONLINE", "BEGINNER,MIDTERM", 3, "Frontend developer", "SDU", "APPROVED", True),
    ("askar", "Askar Zhumabayev", "MATH201", ["PHYS101"], 2500, "kk", "INPERSON", "BEGINNER", 1, "Mathematics, 3rd year", "KazNU", "APPROVED", False),
    ("james", "James Carter", "ENG150", [], 11000, "en", "ONLINE", "EXAM,ADVANCED", 10, "Native speaker, DELTA", "Nazarbayev University", "APPROVED", True),
    ("marat", "Marat Ospanov", "CS230", ["CS101"], 7000, "ru,kk", "ONLINE", "MIDTERM", 4, "Database administrator", "KBTU", "PENDING", True),
    ("gulnara", "Gulnara Ismagulova", "ECON101", [], 5000, "kk,ru", "INPERSON", "BEGINNER", 3, "Finance graduate", "Narxoz", "PENDING", True),
    ("ilyas", "Ilyas Karimov", "CS350", ["CS201"], 9000, "en,ru", "ONLINE", "ADVANCED", 2, "ML engineer", "Nazarbayev University", "PENDING", True),
]

STUDENTS = [
    ("alikhan", "Alikhan Bekov", "KBTU", "en"), ("dana", "Dana Serikkyzy", "KBTU", "kk"),
    ("aisulu", "Aisulu Kenzhebek", "Nazarbayev University", "kk"), ("ruslan", "Ruslan Petrov", "AITU", "ru"),
    ("assel", "Assel Nurmukhamed", "KIMEP", "en"), ("nikita", "Nikita Smirnov", "KBTU", "ru"),
    ("zhanel", "Zhanel Abdrakhmanova", "SDU", "kk"), ("sanzhar", "Sanzhar Tokhtarov", "KBTU", "ru"),
    ("maria", "Maria Ivanova", "KazNU", "ru"), ("yerassyl", "Yerassyl Bolat", "Narxoz", "kk"),
]

BIOS = {
    "aigerim": ("I help first- and second-year students go from “I'm lost” to writing clean Python and their first Django apps. "
                "We always code together, and I explain every line in plain words. 4 years of tutoring, 120+ students.",
                "Short theory, then live coding on your own assignment. You leave each lesson with working code and a mini checklist."),
    "daniyar": ("Calculus without fear. I explain limits, derivatives and integrals from zero with lots of worked examples. "
                "Lessons in Kazakh or Russian at the KBTU library.", "We solve past midterm problems together, then you try similar ones while I watch."),
    "madina": ("PhD candidate in mathematics. I love making linear algebra visual: vectors, matrices and eigenvalues you can actually picture.",
               "Concept first, then proofs and exam-style problems. I send a summary sheet after every lesson."),
    "arman": ("Senior engineer who has interviewed 200+ candidates. Algorithms, data structures and LeetCode-style practice for exams and internships.",
              "Pattern-based: we learn 15 core patterns and drill them with timed problems."),
}
GENERIC_BIO = ("{name} teaches {subject} to university students. Clear explanations, practical examples and "
               "exam-focused practice, at your own pace.")
GENERIC_STYLE = "Structured lessons: quick review, guided practice, then independent problems with feedback."

COMMENTS_5 = [
    "Explained everything so clearly, I finally understood it. Passed my midterm!",
    "Very patient tutor, never made me feel stupid for asking basic questions.",
    "Best tutor I've had. Lessons are structured and super efficient.",
    "We went through all past exam problems. Got an A on the final!",
    "Always on time and well prepared. Highly recommend.",
    "Түсінікті түсіндіреді, өте рахмет! Емтиханнан жақсы баға алдым.",
    "Объясняет очень понятно, после трёх занятий всё встало на свои места.",
    "Great energy and real examples from industry. Worth every tenge.",
    "Helped me fix my Django project the night before the deadline.",
]
COMMENTS_4 = [
    "Good lessons, sometimes a bit fast but always answers questions.",
    "Very knowledgeable. Would like more homework between lessons.",
    "Helpful and friendly. The online room link was late once.",
    "Хорошо объясняет, но иногда занятие затягивается.",
    "Жақсы мұғалім, бірақ кейде тым жылдам түсіндіреді.",
]
COMMENTS_3 = [
    "Knows the subject well, but the lesson felt a bit unstructured.",
    "Okay overall. Expected more exam-style practice for the price.",
]


def make_pdf(title):
    text = f"TutorFind sample document - {title}"
    stream = f"BT /F1 18 Tf 60 720 Td ({text}) Tj ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF"
    return out.encode("latin-1")


class Command(BaseCommand):
    help = "Create realistic demo data (idempotent). Use --reset to wipe and recreate."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete ALL data first")

    def handle(self, *args, **opts):
        if not opts["reset"] and User.objects.filter(username="aigerim").exists():
            self.stdout.write(self.style.WARNING("Demo data already present — nothing changed. Use --reset to recreate."))
            self.print_creds()
            return
        with transaction.atomic():  # reset + rebuild succeed or fail together
            if opts["reset"]:
                self.stdout.write("Resetting database…")
                for m in (Notification, Message, AgendaItem, SessionResource, Review, Session, Favorite, Availability,
                          ContactInquiry, TutorProfile, Subject):
                    m.objects.all().delete()
                User.objects.all().delete()
            self.build()
        self.print_creds()

    def print_creds(self):
        self.stdout.write(self.style.SUCCESS(
            f"\nDemo accounts (password for all: {PASSWORD})\n"
            "  ADMIN    admin\n"
            "  TUTOR    aigerim  (approved, has pending requests + a lesson to complete)\n"
            "  TUTOR    marat    (pending verification)\n"
            "  STUDENT  alikhan  (upcoming lessons, a lesson to rate, saved tutors)\n"
            "  STUDENT  dana     (use for suspend / reactivate demo)\n"))

    # ------------------------------------------------------------------
    def build(self):
        rnd = random.Random(2026)
        now = timezone.localtime().replace(second=0, microsecond=0)
        roles = {n: Role.objects.get_or_create(name=n)[0] for n in (Role.STUDENT, Role.TUTOR, Role.ADMIN)}

        def mk(username, full, role, lang="en", university="", **kw):
            u, created = User.objects.get_or_create(username=username, defaults={
                "full_name": full, "email": f"{username}@tutorfind.kz", "role": roles[role],
                "preferred_lang": lang, "university": university, **kw})
            if created:
                u.set_password(PASSWORD)
                u.save()
            return u

        admin = mk("admin", "Site Administrator", Role.ADMIN, is_staff=True, is_superuser=True)
        subjects = {}
        for code, en, kk, ru, cat, icon in SUBJECTS:
            subjects[code], _c = Subject.objects.update_or_create(code=code, defaults={
                "name_en": en, "name_kk": kk, "name_ru": ru, "category": cat, "icon": icon})

        students = {u: mk(u, n, Role.STUDENT, lang, uni) for u, n, uni, lang in STUDENTS}
        students["alikhan"].monthly_goal_hours = 12
        students["alikhan"].save()

        tutors = {}
        for i, (un, full, main, extra, rate, langs, delivery, levels, years, major, uni, status, cert) in enumerate(TUTORS):
            u = mk(un, full, Role.TUTOR, langs.split(",")[0], uni)
            bio, style = BIOS.get(un, (GENERIC_BIO.format(name=full.split()[0], subject=subjects[main].name_en), GENERIC_STYLE))
            tp, _c = TutorProfile.objects.get_or_create(user=u)
            tp.subject, tp.hourly_rate, tp.languages, tp.delivery, tp.levels = subjects[main], rate, langs, delivery, levels
            tp.experience_years, tp.major, tp.bio, tp.teaching_style, tp.approval_status = years, major, bio, style, status
            tp.offers_trial = i % 4 != 3
            tp.offers_packages = i % 5 != 4
            tp.meeting_location = f"{uni} library, 2nd floor study room" if delivery != "ONLINE" else ""
            tp.meeting_link = f"https://meet.google.com/tf-{un}-room" if delivery != "INPERSON" else ""
            tp.created_at = now - timedelta(days=200 - i * 7)
            if cert:
                tp.certificate.save(f"{un}_diploma.pdf", ContentFile(make_pdf(f"{full} diploma")), save=False)
            tp.save()
            tp.extra_subjects.set([subjects[c] for c in extra])
            # weekly availability
            pattern = [(d, h) for d in range(5) for h in (10, 11, 15, 16, 17)] if i % 2 == 0 else \
                      [(d, h) for d in (0, 2, 4) for h in (9, 13, 14, 18, 19)] + [(5, 11), (5, 12), (5, 13)]
            if un == "aigerim":
                pattern = [(d, h) for d in range(5) for h in (10, 11, 12, 15, 16, 17, 18)] + [(5, h) for h in (11, 12, 13)]
            Availability.objects.bulk_create([Availability(tutor=tp, weekday=d, hour=h) for d, h in pattern], ignore_conflicts=True)
            tutors[un] = tp

        approved = [t for t in tutors.values() if t.approval_status == TutorProfile.APPROVED]
        stu_list = list(students.values())

        def at(days, hour, minute=0):
            return (now + timedelta(days=days)).replace(hour=hour, minute=minute)

        def session(student, tutor, when, status, minutes=60, package="SINGLE", trial=False, goal="", delivery=None,
                    created_days_before=3, responded_hours=None, subject=None):
            q = quote(tutor, minutes, package, trial)
            s = Session.objects.create(
                student=student, tutor=tutor, subject=subject or tutor.subject, scheduled_at=when,
                duration_minutes=q["duration"], status=status, package=q["package"], is_trial=trial,
                delivery=delivery or ("INPERSON" if tutor.delivery == "INPERSON" else "ONLINE"),
                rate=q["rate"], discount_pct=q["discount_pct"], price=q["total"], goal=goal,
                created_at=when - timedelta(days=created_days_before))
            if status != Session.PENDING:
                s.responded_at = s.created_at + timedelta(hours=responded_hours or rnd.choice([1, 2, 3, 5, 8, 12]))
                s.save(update_fields=["responded_at"])
            return s

        # ---- Completed history with reviews (spread over 6 months) ----
        review_count = 0
        for t in approved:
            n = rnd.randint(2, 4) if t.user.username not in ("aigerim", "daniyar", "madina", "arman") else 5
            for k in range(n):
                st = rnd.choice(stu_list)
                when = at(-rnd.randint(8, 170), rnd.choice([10, 11, 15, 16, 17]))
                pkg = rnd.choice(["SINGLE", "SINGLE", "PACK4", "PACK8"]) if t.offers_packages else "SINGLE"
                subj = rnd.choice([t.subject, t.subject] + list(t.extra_subjects.all()))
                s = session(st, t, when, Session.COMPLETED, minutes=rnd.choice([60, 60, 90]), package=pkg, subject=subj)
                r = rnd.random()
                rating = 5 if r < .62 else (4 if r < .9 else 3)
                if t.user.username == "askar" and k == 0:
                    rating = 3
                comment = rnd.choice(COMMENTS_5 if rating == 5 else COMMENTS_4 if rating == 4 else COMMENTS_3)
                tags = rnd.sample([k_ for k_, _l in Review.TAGS], rnd.randint(1, 3)) if rating >= 4 else []
                rv = Review.objects.create(session=s, rating=rating, comment=comment, tags=",".join(tags))
                Review.objects.filter(pk=rv.pk).update(created_at=when + timedelta(hours=3))
                review_count += 1
            # a couple of cancelled/declined for acceptance-rate realism
            if rnd.random() < .35:
                c = session(rnd.choice(stu_list), t, at(-rnd.randint(5, 60), 9), Session.CANCELLED)
                c.status_note = "DECLINED: Not available at this time"
                c.save(update_fields=["status_note"])
        # some helpful votes
        for rv in Review.objects.all()[:30]:
            rv.helpful_by.add(*rnd.sample(stu_list, rnd.randint(0, 3)))
        # one reported review for moderation
        rep = Review.objects.filter(rating=3).first()
        if rep:
            rep.is_reported, rep.report_reason = True, "Looks like it's about a different tutor."
            rep.save(update_fields=["is_reported", "report_reason"])

        A, D, M, AR = tutors["aigerim"], tutors["daniyar"], tutors["madina"], tutors["arman"]
        ali, dana = students["alikhan"], students["dana"]

        # ---- Alikhan's live demo state ----
        up = session(ali, A, at(2, 15), Session.CONFIRMED, goal="Django models and the admin panel for my SIS project.")
        AgendaItem.objects.create(session=up, author=ali, text="ForeignKey vs ManyToMany: when to use which?")
        AgendaItem.objects.create(session=up, author=ali, text="Why does my migration fail with 'no such column'?")
        session(ali, D, at(3, 11), Session.PENDING, goal="Integration by parts before Friday's midterm.", created_days_before=0)
        rs = session(ali, M, at(4, 10), Session.CONFIRMED, package="PACK4", goal="Eigenvalues and diagonalisation.")
        rs.previous_status, rs.status, rs.proposed_at, rs.proposed_by = rs.status, Session.RESCHEDULED, at(5, 15), M.user
        rs.status_note = "RESCHEDULE: I have a seminar at that time, can we move to Thursday afternoon?"
        rs.save()
        done = session(ali, D, at(-2, 16), Session.COMPLETED, minutes=90, goal="Limits and L'Hôpital's rule.")
        done.recap = "Covered limits, L'Hôpital and 6 practice problems.\nHomework: problems 3, 5, 8 from the sheet."
        done.save(update_fields=["recap"])
        AgendaItem.objects.create(session=done, author=ali, text="L'Hôpital's rule: when can I use it?", done=True)
        AgendaItem.objects.create(session=done, author=D.user, text="Practice sheet problems 1–6", done=True)
        SessionResource.objects.create(session=done, uploader=D.user, name="limits_practice_sheet.pdf",
                                       file=ContentFile(make_pdf("Limits practice sheet"), name="limits_practice_sheet.pdf"))
        SessionResource.objects.create(session=done, uploader=ali, name="my_homework_attempt.pdf",
                                       file=ContentFile(make_pdf("Homework attempt"), name="my_homework_attempt.pdf"))
        c = session(ali, AR, at(-6, 18), Session.CANCELLED)
        c.status_note = "CANCELLED: I got sick, sorry!"
        c.save(update_fields=["status_note"])
        # completed this month for the goal bar
        session(ali, A, (now - timedelta(days=min(now.day - 1, 3))).replace(hour=10) if now.day > 1 else at(-1, 10),
                Session.COMPLETED, minutes=90)

        # ---- Aigerim's tutor-studio state ----
        live = session(students["nikita"], A, now - timedelta(minutes=40), Session.CONFIRMED,
                       goal="Debugging my Django views (500 error).")
        AgendaItem.objects.create(session=live, author=students["nikita"], text="500 error on form submit")
        session(students["aisulu"], A, at(1, 16), Session.PENDING, trial=True, goal="Trial: I'm new to Python.", created_days_before=0)
        session(students["sanzhar"], A, at(3, 17), Session.PENDING, package="PACK4", subject=subjects["CS201"],
                goal="Prepare for the OOP final: classes, inheritance, testing.", created_days_before=0)
        session(students["maria"], A, at(6, 12), Session.CONFIRMED)

        # ---- Disputed lesson ----
        disp = session(dana, tutors["yerlan"], at(-4, 14), Session.COMPLETED)
        disp.previous_status, disp.status = Session.COMPLETED, Session.DISPUTED
        disp.status_note = "DISPUTE: The tutor arrived 30 minutes late and ended early."
        disp.save()
        ContactInquiry.objects.create(name=str(dana), email=dana.email, kind="DISPUTE", session_code=disp.code,
                                      message="The tutor arrived 30 minutes late and ended early. I'd like a refund.", user=dana)
        ContactInquiry.objects.create(name="Asem Kairat", email="asem.k@gmail.com", kind="TUTOR",
                                      message="Hello! I'm a 4th-year chemistry student. Can I teach Chemistry? I don't see it in the list.")
        ContactInquiry.objects.create(name="Ruslan Petrov", email="ruslan@tutorfind.kz", kind="BUG", status="PROGRESS",
                                      message="On my phone the calendar on the booking page scrolls sideways.", user=students["ruslan"])

        # ---- Favorites ----
        for t in (A, M, AR, tutors["timur"]):
            Favorite.objects.get_or_create(user=ali, tutor=t)
        for st in stu_list[2:]:
            Favorite.objects.get_or_create(user=st, tutor=rnd.choice(approved))

        # ---- Messages ----
        def thread(a, b, lines, start):
            t0 = start
            for i, (who, text) in enumerate(lines):
                t0 += timedelta(minutes=rnd.randint(3, 50))
                m = Message.objects.create(sender=a if who == 0 else b, receiver=b if who == 0 else a, body=text,
                                           is_read=True)
                Message.objects.filter(pk=m.pk).update(sent_at=t0)
            return m
        thread(ali, A.user, [
            (0, "Hi Aigerim! I'm building a Django project for my Basics of IS course. Can you help with models?"),
            (1, "Hi Alikhan! Of course. Send me your models.py and the error you see."),
            (0, "Sent it in the lesson room. The migration fails with 'no such column'."),
            (1, "Got it — you added a field without a default. We'll fix it on Wednesday, it takes 5 minutes."),
            (0, "Great, thank you! 🙏"),
        ], now - timedelta(days=2))
        last = thread(ali, D.user, [
            (0, "Сәлеметсіз бе! Can we do integration by parts on Friday before the midterm?"),
            (1, "Сәлем! Yes, I sent you a request time. Bring last year's midterm if you have it."),
        ], now - timedelta(hours=5))
        Message.objects.filter(pk=last.pk).update(is_read=False)
        thread(ali, M.user, [
            (1, "Hi! I proposed moving our lesson to Thursday 15:00 — is that OK?"),
        ], now - timedelta(hours=2))
        Message.objects.filter(sender=M.user, receiver=ali).update(is_read=False)
        thread(students["nikita"], A.user, [(0, "Joining the room now!"), (1, "Great, link is in the lesson page.")], now - timedelta(hours=1))

        # ---- Notifications ----
        N = Notification.objects.create
        N(user=ali, category="BOOKING", title="Lesson confirmed", message=f"Your lesson with {A.user} is confirmed.", link=f"/sessions/{up.pk}/")
        N(user=ali, category="BOOKING", title="New time proposed", message=f"{M.user} proposed moving the lesson.", link=f"/sessions/{rs.pk}/")
        N(user=ali, category="MESSAGE", title="New message", message=f"{D.user}: Bring last year's midterm…", link=f"/messages/{D.user.pk}/")
        N(user=ali, category="REVIEW", title="Lesson completed", message="How did it go? Leave a quick review.", link=f"/sessions/{done.pk}/review/", is_read=False)
        N(user=ali, category="SYSTEM", title="Welcome to TutorFind!", message="Try Smart match to find your tutor in 4 questions.", link="/match/", is_read=True)
        N(user=A.user, category="BOOKING", title="New booking request", message=f"{students['aisulu']} requested a trial lesson.", link="/dashboard/")
        N(user=A.user, category="BOOKING", title="New booking request", message=f"{students['sanzhar']} requested a 4-lesson pack.", link="/dashboard/")
        N(user=A.user, category="REVIEW", title="New review", message="You received a 5★ review.", link=f"/tutors/{A.pk}/#reviews", is_read=True)
        N(user=A.user, category="VERIFY", title="You're verified!", message="Your profile is live in search.", link=f"/tutors/{A.pk}/", is_read=True)
        N(user=admin, category="VERIFY", title="3 tutors waiting for verification", message="Marat, Gulnara and Ilyas uploaded documents.", link="/admin-panel/verification/")
        N(user=admin, category="SYSTEM", title="New dispute opened", message=f"Session {disp.code}: tutor arrived late.", link="/admin-panel/inquiries/")
        tutors["marat"].user.notifications.create(category="VERIFY", title="Application received",
                                                  message="We'll review your documents within 48 hours.", link="/dashboard/")

        for t in tutors.values():
            t.recalc_rating()

        self.stdout.write(self.style.SUCCESS(
            f"Created {len(SUBJECTS)} subjects, {len(tutors)} tutors ({len(approved)} approved, "
            f"{len(tutors) - len(approved)} pending), {len(students)} students, {Session.objects.count()} sessions, "
            f"{review_count} reviews, {Message.objects.count()} messages."))
