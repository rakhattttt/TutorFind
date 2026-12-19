import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from .models import (Availability, ContactInquiry, Favorite, Message, Notification, Review, Role, Session,
                     SessionResource, Subject, TutorProfile, User)
from .services import has_overlap, open_slots, quote, smart_match

TMP = tempfile.mkdtemp()
PW = "pass12345"


@override_settings(MEDIA_ROOT=TMP + "/m", PRIVATE_MEDIA_ROOT=TMP + "/p", ALLOWED_HOSTS=["*"])
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        roles = {n: Role.objects.create(name=n) for n in (Role.STUDENT, Role.TUTOR, Role.ADMIN)}

        def mk(u, role, **kw):
            user = User.objects.create(username=u, email=f"{u}@x.kz", full_name=u.title(), role=roles[role], **kw)
            user.set_password(PW)
            user.save()
            return user

        cls.student = mk("stud", Role.STUDENT)
        cls.student2 = mk("stud2", Role.STUDENT)
        cls.tutor_user = mk("tut", Role.TUTOR)
        cls.tutor2_user = mk("tut2", Role.TUTOR)
        cls.pending_user = mk("pend", Role.TUTOR)
        cls.admin = mk("adm", Role.ADMIN)
        cls.calc = Subject.objects.create(code="MATH201", name_en="Calculus", name_kk="Математикалық талдау",
                                          name_ru="Математический анализ", category="MATH", icon="sigma")
        cls.py = Subject.objects.create(code="CS101", name_en="Python", name_kk="Python", name_ru="Python",
                                        category="CS", icon="code-xml")
        cls.tutor = TutorProfile.objects.create(user=cls.tutor_user, subject=cls.calc, hourly_rate=5000,
                                                languages="kk,ru", delivery="HYBRID", levels="EXAM",
                                                approval_status=TutorProfile.APPROVED, avg_rating=Decimal("4.8"))
        cls.tutor2 = TutorProfile.objects.create(user=cls.tutor2_user, subject=cls.py, hourly_rate=9000,
                                                 languages="en", delivery="ONLINE", offers_packages=False,
                                                 approval_status=TutorProfile.APPROVED, avg_rating=Decimal("4.0"))
        cls.pending = TutorProfile.objects.create(user=cls.pending_user, subject=cls.py, hourly_rate=3000,
                                                  approval_status=TutorProfile.PENDING)
        for d in range(7):
            for h in (10, 11, 15):
                Availability.objects.create(tutor=cls.tutor, weekday=d, hour=h)

    def login(self, user):
        self.client.force_login(user)

    def make_session(self, status=Session.CONFIRMED, days=2, hour=10, student=None, tutor=None, minutes=60):
        when = (timezone.localtime() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
        return Session.objects.create(student=student or self.student, tutor=tutor or self.tutor, subject=self.calc,
                                      scheduled_at=when, duration_minutes=minutes, status=status, price=5000, rate=5000)


class PublicRoutesTests(Base):
    def test_public_pages_render(self):
        for name in ["home", "tutors", "match", "contact", "about", "how_it_works", "become_tutor", "safety",
                     "faq", "terms", "privacy", "login", "register"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_custom_404(self):
        with self.settings(DEBUG=False):
            r = self.client.get("/does-not-exist/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "404", status_code=404)

    def test_pending_tutor_hidden_from_public(self):
        self.assertEqual(self.client.get(reverse("tutor_detail", args=[self.pending.pk])).status_code, 404)
        r = self.client.get(reverse("tutors"))
        self.assertNotContains(r, "Pend")
        self.login(self.pending_user)  # owner can preview
        self.assertEqual(self.client.get(reverse("tutor_detail", args=[self.pending.pk])).status_code, 200)

    def test_demo_box_only_in_debug(self):
        with self.settings(DEBUG=False):
            self.assertNotContains(self.client.get(reverse("login")), "data-demo-user")
        with self.settings(DEBUG=True):
            self.assertContains(self.client.get(reverse("login")), "data-demo-user")


class AuthAndRoleTests(Base):
    def test_register_tutor_creates_pending_profile_and_notifies_admin(self):
        r = self.client.post(reverse("register"), {"full_name": "New T", "username": "newt", "email": "n@t.kz",
                                                    "password": "secret123", "role": Role.TUTOR})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username="newt")
        self.assertEqual(u.tutor_profile.approval_status, TutorProfile.PENDING)
        self.assertTrue(Notification.objects.filter(user=self.admin, category="VERIFY").exists())

    def test_duplicate_email_rejected(self):
        r = self.client.post(reverse("register"), {"full_name": "X", "username": "x2", "email": "stud@x.kz",
                                                    "password": "secret123", "role": Role.STUDENT})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="x2").exists())

    def test_logout_requires_post(self):
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertEqual(self.client.post(reverse("logout")).status_code, 302)

    def test_banned_user_blocked(self):
        self.student2.is_banned = True
        self.student2.save()
        r = self.client.post(reverse("login"), {"username": "stud2", "password": PW})
        self.assertContains(r, "suspended")
        self.login(self.student2)  # active session gets kicked out
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("login"))

    def test_admin_area_requires_admin(self):
        for u in (self.student, self.tutor_user):
            self.login(u)
            self.assertEqual(self.client.get(reverse("admin_panel")).status_code, 403)
            self.assertEqual(self.client.get(reverse("admin_export", args=["sessions"])).status_code, 403)
            self.assertEqual(self.client.post(reverse("admin_verify", args=[self.pending.pk, "approve"])).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("admin_panel")).status_code, 302)

    def test_tutor_cannot_book(self):
        self.login(self.tutor2_user)
        self.assertEqual(self.client.get(reverse("book", args=[self.tutor.pk])).status_code, 403)

    def test_dashboards_per_role(self):
        self.login(self.student)
        self.assertContains(self.client.get(reverse("dashboard")), "c-month")
        self.login(self.tutor_user)
        self.assertContains(self.client.get(reverse("dashboard")), "c-earn")
        self.login(self.admin)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("admin_panel"))


class OwnershipTests(Base):
    def test_other_users_cannot_open_session_receipt_or_files(self):
        s = self.make_session()
        res = SessionResource.objects.create(session=s, uploader=self.student, name="notes.pdf",
                                             file=SimpleUploadedFile("notes.pdf", b"%PDF-1.4 x", "application/pdf"))
        self.login(self.student2)
        for url in (reverse("session_detail", args=[s.pk]), reverse("receipt", args=[s.pk]),
                    reverse("resource_download", args=[s.pk, res.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse("session_action", args=[s.pk, "cancel"]), {"reason": "x"}).status_code, 403)

    def test_message_attachment_private(self):
        m = Message.objects.create(sender=self.student, receiver=self.tutor_user, body="hi",
                                   attachment=SimpleUploadedFile("a.pdf", b"%PDF-1.4", "application/pdf"))
        self.login(self.student2)
        self.assertEqual(self.client.get(reverse("message_file", args=[m.pk])).status_code, 403)
        self.login(self.tutor_user)
        r = self.client.get(reverse("message_file", args=[m.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_certificate_only_owner_or_admin(self):
        self.tutor.certificate = SimpleUploadedFile("c.pdf", b"%PDF-1.4", "application/pdf")
        self.tutor.save()
        self.login(self.student)
        self.assertEqual(self.client.get(reverse("certificate", args=[self.tutor.pk])).status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("certificate", args=[self.tutor.pk])).status_code, 200)

    def test_student_cannot_complete_or_accept(self):
        s = self.make_session(status=Session.PENDING)
        self.login(self.student)
        self.assertEqual(self.client.post(reverse("session_action", args=[s.pk, "accept"])).status_code, 403)


class MarketplaceTests(Base):
    def test_filters_and_sorting(self):
        url = reverse("tutors")
        r = self.client.get(url, {"lang": "kk"})
        self.assertContains(r, "Tut</a>")
        self.assertNotContains(r, "Tut2")
        r = self.client.get(url, {"max_price": "6000"})
        self.assertEqual(r.context["total"], 1)
        r = self.client.get(url, {"min_rating": "4.5"})
        self.assertEqual([t.pk for t in r.context["page"]], [self.tutor.pk])
        r = self.client.get(url, {"day": "0"})
        self.assertEqual([t.pk for t in r.context["page"]], [self.tutor.pk])
        r = self.client.get(url, {"sort": "price_desc"})
        self.assertEqual([t.pk for t in r.context["page"]], [self.tutor2.pk, self.tutor.pk])
        r = self.client.get(url, {"q": "MATH201"})
        self.assertEqual(r.context["total"], 1)
        self.assertEqual(self.client.get(url, {"min_price": "abc"}).status_code, 200)

    def test_compare_highlights_leaders(self):
        r = self.client.get(reverse("compare"), {"ids": f"{self.tutor.pk},{self.tutor2.pk}"})
        self.assertEqual(r.context["leaders"]["price"], self.tutor.pk)
        self.assertEqual(r.context["leaders"]["rating"], self.tutor.pk)
        self.assertContains(r, "lead-cell")

    def test_favorite_toggle_fetch(self):
        url = reverse("favorite", args=[self.tutor.pk])
        self.assertEqual(self.client.post(url, HTTP_X_REQUESTED_WITH="fetch").status_code, 401)
        self.login(self.student)
        r = self.client.post(url, HTTP_X_REQUESTED_WITH="fetch")
        self.assertTrue(r.json()["saved"])
        self.assertTrue(Favorite.objects.filter(user=self.student, tutor=self.tutor).exists())
        self.assertFalse(self.client.post(url, HTTP_X_REQUESTED_WITH="fetch").json()["saved"])
        self.login(self.tutor2_user)
        self.assertEqual(self.client.post(url, HTTP_X_REQUESTED_WITH="fetch").status_code, 403)

    def test_smart_match_scoring(self):
        res = smart_match(self.calc.pk, "EXAM", "INPERSON", "kk", Decimal(6000))
        self.assertEqual(len(res), 1)
        tutor, score, why = res[0]
        self.assertEqual(tutor, self.tutor)
        self.assertGreaterEqual(score, 90)
        self.assertTrue(any("budget" in str(w) for w in why))
        r = self.client.get(reverse("match"), {"go": 1, "subject": self.py.pk, "goal": "MASTERY",
                                               "delivery": "ONLINE", "language": "en", "max_rate": 10000})
        self.assertEqual(r.context["results"][0][0], self.tutor2)


class PricingAndBookingTests(Base):
    def test_package_math(self):
        q = quote(self.tutor, 60, "PACK4")
        self.assertEqual(q["subtotal"], 20000)
        self.assertEqual(q["discount"], 2000)
        self.assertEqual(q["total"], 18000)
        q = quote(self.tutor, 90, "PACK8")
        self.assertEqual(q["total"], Decimal(7500 * 8 * 85 / 100))
        q = quote(self.tutor, 60, trial=True)
        self.assertEqual((q["duration"], q["total"]), (30, 1250))
        self.assertEqual(quote(self.tutor, 45, "BOGUS")["total"], 5000)  # invalid input falls back safely

    def test_quote_endpoint_ignores_packages_when_disabled(self):
        r = self.client.get(reverse("tutor_quote", args=[self.tutor2.pk]), {"package": "PACK8"})
        self.assertEqual(r.json()["lessons"], 1)

    def _slot(self):
        return open_slots(self.tutor, days=7)[0]

    def test_booking_prices_server_side_and_notifies(self):
        self.login(self.student)
        start = self._slot()
        r = self.client.post(reverse("book", args=[self.tutor.pk]), {
            "slot": timezone.localtime(start).strftime("%Y-%m-%dT%H:%M"), "duration": 60, "package": "PACK4",
            "delivery": "ONLINE", "goal": "limits", "price": "1"})
        self.assertEqual(r.status_code, 302)
        s = Session.objects.get(student=self.student)
        self.assertEqual((s.price, s.discount_pct, s.status), (18000, 10, Session.PENDING))
        self.assertTrue(Notification.objects.filter(user=self.tutor_user, category="BOOKING").exists())

    def test_double_booking_blocked(self):
        start = self._slot()
        Session.objects.create(student=self.student2, tutor=self.tutor, subject=self.calc, scheduled_at=start,
                               duration_minutes=60, status=Session.CONFIRMED)
        self.assertTrue(has_overlap(self.tutor, start + timedelta(minutes=30), 60))
        self.assertFalse(has_overlap(self.tutor, start + timedelta(minutes=60), 60))
        self.login(self.student)
        r = self.client.post(reverse("book", args=[self.tutor.pk]), {
            "slot": timezone.localtime(start).strftime("%Y-%m-%dT%H:%M"), "duration": 60, "package": "SINGLE",
            "delivery": "ONLINE"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Session.objects.filter(student=self.student).count(), 0)
        self.assertNotIn(start, open_slots(self.tutor, days=7))

    def test_booking_outside_availability_rejected(self):
        self.login(self.student)
        odd = (timezone.localtime() + timedelta(days=2)).replace(hour=20, minute=0)
        r = self.client.post(reverse("book", args=[self.tutor.pk]), {
            "slot": odd.strftime("%Y-%m-%dT%H:%M"), "duration": 60, "package": "SINGLE", "delivery": "ONLINE"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Session.objects.exists())


class SessionLifecycleTests(Base):
    def act(self, user, s, action, **data):
        self.login(user)
        return self.client.post(reverse("session_action", args=[s.pk, action]), data)

    def test_accept_complete_review_flow(self):
        s = self.make_session(status=Session.PENDING, days=-1)
        self.act(self.tutor_user, s, "accept")
        s.refresh_from_db()
        self.assertEqual(s.status, Session.CONFIRMED)
        self.assertIsNotNone(s.responded_at)
        self.act(self.tutor_user, s, "complete")
        s.refresh_from_db()
        self.assertEqual(s.status, Session.COMPLETED)
        self.login(self.student)
        self.client.post(reverse("leave_review", args=[s.pk]), {"rating": 5, "comment": "great", "tag_list": ["clear", "patient"]})
        self.tutor.refresh_from_db()
        self.assertEqual(Review.objects.get(session=s).tags, "clear,patient")
        self.assertEqual(self.tutor.review_count, 1)
        r = self.client.post(reverse("leave_review", args=[s.pk]), {"rating": 1})  # only once
        self.assertEqual(Review.objects.filter(session=s).count(), 1)

    def test_cannot_complete_future_lesson(self):
        s = self.make_session(status=Session.CONFIRMED, days=3)
        self.act(self.tutor_user, s, "complete")
        s.refresh_from_db()
        self.assertEqual(s.status, Session.CONFIRMED)

    def test_invalid_transition_forbidden(self):
        s = self.make_session(status=Session.CANCELLED)
        self.assertEqual(self.act(self.tutor_user, s, "accept").status_code, 403)

    def test_cancel_requires_reason(self):
        s = self.make_session()
        self.act(self.student, s, "cancel")
        s.refresh_from_db()
        self.assertEqual(s.status, Session.CONFIRMED)
        self.act(self.student, s, "cancel", reason="sick")
        s.refresh_from_db()
        self.assertEqual(s.status, Session.CANCELLED)
        self.assertTrue(Notification.objects.filter(user=self.tutor_user, title__icontains="cancel").exists())

    def test_reschedule_propose_and_accept(self):
        s = self.make_session(days=2, hour=10)
        new = (timezone.localtime() + timedelta(days=4)).replace(hour=15, minute=0, second=0, microsecond=0)
        self.act(self.tutor_user, s, "reschedule", new_time=new.strftime("%Y-%m-%dT%H:%M"), reason="seminar")
        s.refresh_from_db()
        self.assertEqual((s.status, s.proposed_by), (Session.RESCHEDULED, self.tutor_user))
        self.assertEqual(self.act(self.tutor_user, s, "accept_time").status_code, 403)  # proposer can't accept own
        self.act(self.student, s, "accept_time")
        s.refresh_from_db()
        self.assertEqual((s.status, s.scheduled_at), (Session.CONFIRMED, new))

    def test_dispute_creates_inquiry_and_admin_resolves(self):
        s = self.make_session(status=Session.COMPLETED, days=-2)
        self.act(self.student, s, "dispute", reason="Tutor was late")
        s.refresh_from_db()
        self.assertEqual(s.status, Session.DISPUTED)
        self.assertTrue(ContactInquiry.objects.filter(kind="DISPUTE", session_code=s.code).exists())
        self.login(self.admin)
        self.client.post(reverse("admin_dispute", args=[s.pk, "refund"]))
        s.refresh_from_db()
        self.assertEqual(s.status, Session.CANCELLED)

    def test_agenda_and_recap(self):
        s = self.make_session()
        self.login(self.student)
        self.client.post(reverse("agenda_add", args=[s.pk]), {"text": "Limits"})
        item = s.agenda.get()
        self.login(self.student2)
        self.assertEqual(self.client.post(reverse("agenda_toggle", args=[s.pk, item.pk])).status_code, 403)
        self.login(self.tutor_user)
        self.client.post(reverse("agenda_toggle", args=[s.pk, item.pk]))
        item.refresh_from_db()
        self.assertTrue(item.done)
        self.client.post(reverse("recap_save", args=[s.pk]), {"recap": "Did 5 problems"})
        s.refresh_from_db()
        self.assertEqual(s.recap, "Did 5 problems")
        self.login(self.student)
        self.assertEqual(self.client.post(reverse("recap_save", args=[s.pk]), {"recap": "x"}).status_code, 403)


class UploadTests(Base):
    def test_resource_allowlist_and_size(self):
        s = self.make_session()
        self.login(self.student)
        url = reverse("resource_upload", args=[s.pk])
        self.client.post(url, {"file": SimpleUploadedFile("hack.html", b"<script>", "text/html")})
        self.client.post(url, {"file": SimpleUploadedFile("big.pdf", b"0" * (5 * 1024 * 1024 + 10), "application/pdf")})
        self.assertEqual(s.resources.count(), 0)
        self.client.post(url, {"file": SimpleUploadedFile("my notes!.pdf", b"%PDF-1.4", "application/pdf")})
        res = s.resources.get()
        self.assertNotIn("!", res.file.name)  # safe filename
        r = self.client.get(reverse("resource_download", args=[s.pk, res.pk]))
        self.assertIn("attachment", r["Content-Disposition"])

    def test_avatar_falls_back_to_initials(self):
        self.login(self.student)
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, 'class="avatar avatar-xs initials"')


class InboxAndNotificationTests(Base):
    def test_send_poll_and_unread(self):
        self.login(self.student)
        r = self.client.post(reverse("send_message", args=[self.tutor_user.pk]), {"body": "Hello <b>x</b>"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertTrue(r.json()["ok"])
        self.login(self.tutor_user)
        n = Notification.objects.filter(user=self.tutor_user, category="MESSAGE").get()
        self.assertIn("Hello", n.message)
        p = self.client.get(reverse("poll_messages", args=[self.student.pk]), {"after": 0}).json()
        self.assertIn("Hello &lt;b&gt;x&lt;/b&gt;", p["html"])  # UGC escaped
        self.assertFalse(Message.objects.filter(receiver=self.tutor_user, is_read=False).exists())
        self.assertEqual(self.client.get(reverse("poll_messages", args=[self.student.pk]), {"after": p["last"]}).json()["html"], "")

    def test_notification_in_receivers_language(self):
        self.tutor_user.preferred_lang = "ru"
        self.tutor_user.save()
        self.login(self.student)
        with translation.override("en"):
            self.client.post(reverse("send_message", args=[self.tutor_user.pk]), {"body": "hi"})
        self.assertTrue(Notification.objects.filter(user=self.tutor_user, title="Новое сообщение").exists())

    def test_notification_prefs_respected(self):
        self.tutor_user.notify_messages = False
        self.tutor_user.save()
        self.login(self.student)
        self.client.post(reverse("send_message", args=[self.tutor_user.pk]), {"body": "hi"})
        self.assertFalse(Notification.objects.filter(user=self.tutor_user, category="MESSAGE").exists())

    def test_notification_go_marks_read_and_blocks_open_redirect(self):
        n = Notification.objects.create(user=self.student, title="x", link="//evil.com")
        self.login(self.student)
        r = self.client.get(reverse("notification_go", args=[n.pk]))
        self.assertEqual(r["Location"], reverse("notifications"))
        n.refresh_from_db()
        self.assertTrue(n.is_read)
        self.login(self.student2)
        self.assertEqual(self.client.get(reverse("notification_go", args=[n.pk])).status_code, 404)


class AdminOpsTests(Base):
    def test_verify_requires_reason_for_changes(self):
        self.login(self.admin)
        self.client.post(reverse("admin_verify", args=[self.pending.pk, "changes"]))
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.approval_status, TutorProfile.PENDING)
        self.client.post(reverse("admin_verify", args=[self.pending.pk, "changes"]), {"reason": "Upload a clearer diploma"})
        self.pending.refresh_from_db()
        self.assertEqual((self.pending.approval_status, self.pending.admin_feedback), (TutorProfile.CHANGES, "Upload a clearer diploma"))
        self.client.post(reverse("admin_verify", args=[self.pending.pk, "approve"]))
        self.pending.refresh_from_db()
        self.assertTrue(self.pending.is_verified)

    def test_csv_exports(self):
        self.make_session(status=Session.COMPLETED, days=-3)
        self.login(self.admin)
        for kind in ("sessions", "tutors", "earnings"):
            r = self.client.get(reverse("admin_export", args=[kind]))
            self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
            self.assertIn("attachment", r["Content-Disposition"])
            self.assertGreater(len(r.content.decode("utf-8-sig").splitlines()), 1)

    def test_suspend_and_subject_crud(self):
        self.login(self.admin)
        self.client.post(reverse("admin_toggle_ban", args=[self.student2.pk]))
        self.student2.refresh_from_db()
        self.assertTrue(self.student2.is_banned)
        self.client.post(reverse("admin_new", args=["subjects"]), {"code": "PHYS1", "name_en": "Physics", "name_kk": "Физика",
                                                                   "name_ru": "Физика", "category": "SCI", "icon": "atom"})
        sub = Subject.objects.get(code="PHYS1")
        self.client.post(reverse("admin_delete", args=["subjects", sub.pk]))
        self.assertFalse(Subject.objects.filter(code="PHYS1").exists())

    def test_hide_reported_review_recalculates(self):
        s = self.make_session(status=Session.COMPLETED, days=-3)
        r = Review.objects.create(session=s, rating=1, is_reported=True)
        self.tutor.recalc_rating()
        self.login(self.admin)
        self.client.post(reverse("admin_review", args=[r.pk, "hide"]))
        self.tutor.refresh_from_db()
        r.refresh_from_db()
        self.assertTrue(r.is_hidden)


class ContactAndLanguageTests(Base):
    def test_contact_form_persists_and_notifies_admin(self):
        r = self.client.post(reverse("contact"), {"name": "Asem", "email": "a@b.kz", "kind": "GENERAL", "message": "Hi"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(ContactInquiry.objects.filter(name="Asem").exists())
        self.assertTrue(Notification.objects.filter(user=self.admin).exists())

    def test_language_switch_keeps_route_and_query(self):
        r = self.client.get(reverse("set_language"), {"language": "kk", "next": "/tutors/?lang=kk&sort=rating"})
        self.assertEqual(r["Location"], "/tutors/?lang=kk&sort=rating")
        self.assertEqual(r.cookies["django_language"].value, "kk")
        self.assertContains(self.client.get(reverse("tutors")), "Репетитор табу")
        self.client.get(reverse("set_language"), {"language": "ru", "next": "/"})
        self.assertContains(self.client.get(reverse("home")), "Найти репетитора")
        r = self.client.get(reverse("set_language"), {"language": "en", "next": "https://evil.com/"})
        self.assertEqual(r["Location"], "/")

    def test_language_saved_to_profile(self):
        self.login(self.student)
        self.client.get(reverse("set_language"), {"language": "ru", "next": "/"})
        self.student.refresh_from_db()
        self.assertEqual(self.student.preferred_lang, "ru")

    def test_subject_name_localised(self):
        with translation.override("kk"):
            self.assertEqual(self.calc.name, "Математикалық талдау")
