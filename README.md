# TutorFind

A tutoring marketplace for university students in Kazakhstan: verified tutors, real booking slots, lesson rooms and live messaging, in **English, Kazakh and Russian**, with prices in **₸**.

Final project for **Basics of Information Systems** (KBTU, Fall 2026).
**Team:** Zhenisbek Rakhat (24B031784), Rakhymzhan Kuanysh

---

## Quick start

```bash
python -m venv venv
venv\Scripts\activate            # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo       # safe to re-run; add --reset to wipe and recreate
python manage.py runserver
```

Open http://127.0.0.1:8000. Python 3.10+ (tested on Django 5.2 and 6.x). Works fully offline: fonts, icons and charts are in `static/`.

### Demo accounts — password `demo1234`

| Username | Role | Good for showing |
|---|---|---|
| `alikhan` | Student | dashboard, booking, lesson room, rating a lesson, inbox |
| `aigerim` | Tutor (verified) | request queue, a lesson to “wrap up”, availability editor, earnings chart |
| `admin` | Admin | KPIs + charts, verification queue, disputes, CSV export, suspend users |
| `marat` | Tutor (pending) | hidden from search until approved |
| `dana` | Student | suspend / reactivate demo |

On the sign-in page (when `DEBUG` is on) there is a **Quick demo sign-in** box with one-click Student / Tutor / Admin.

---

## Exam checklist

| Requirement | Where |
|---|---|
| **5+ functionalities** | Auth with roles, tutor verification with document upload, marketplace with filters, Smart Match quiz, compare + favourites, booking with packages and double-booking guard, lesson room (agenda, files, recap, reschedule, cancel, dispute, receipt), reviews with tags, live inbox, notification centre, role dashboards with charts, admin ops with CSV export |
| **Multilanguage** | EN / KZ / RU switcher in header and footer (keeps the current page and filters). 886 strings translated, including plurals; notifications are written in the *receiver's* language |
| **Search** | `/tutors/`: keyword + subject, category, price, rating, format, language, weekday, trial, documents checked; 6 sort orders; chips; pagination. Also sessions search and admin search |
| **Admin panel** | `/admin-panel/` (ADMIN role only): users, subjects (CRUD), verification queue (approve / request changes / reject with reason), inquiries & disputes, reported reviews, sessions, CSV exports |

---

## 6-minute live demo script

1. **Landing (EN → KZ → RU)** `/` – point at the live stats, trending chips and featured tutors. Switch to **KZ** in the header, then **RU**: same page, every label translated. Switch back to EN.
2. **Smart Match** – click *Smart match* → Python & Django → Exam cram → Online / English → 7 000 ₸ → *Show my matches*. Top 3 with match % and reasons.
3. **Marketplace** `/tutors/` – filter *Қазақша* + *4+ ★*, remove a chip, sort *Lowest price*. Tick **Compare** on 2 tutors → *Compare now* (leaders highlighted). Heart a tutor (saves without reload).
4. **Sign in as student** – *Sign in* → **Student** button. Dashboard: next lesson countdown, goal bar, charts, “Rate your recent lessons”.
5. **Profile + booking** – open *Aigerim* → verified popover, availability grid, review histogram (click 5★ to filter) → *Book a lesson* → pick a slot, choose *4-lesson pack*: price updates (−10%, computed on the server) → *Send booking request*. You land in the lesson room.
6. **Lesson room** – add an agenda item, upload a PDF, open *Receipt* (print-ready, in ₸). Back on Dashboard → *Rate* the Calculus lesson with tags.
7. **Inbox** – open Messages → Daniyar thread, send a message (live, no reload).
8. **Tutor** – log out, **Tutor** button. Tutor studio: *Lessons to wrap up* → **Mark as completed**; request queue → **Accept** one, *New time* on another; show earnings chart; *Edit availability* → click cells → save.
9. **Admin** – log out, **Admin** button. KPIs + 4 charts → *Verification*: **Preview document** for Marat → **Approve** (he now appears in `/tutors/`) → *Request changes* on Ilyas (reason required). *Inquiries & disputes*: resolve the dispute. *Users*: **Suspend** dana (she is logged out instantly), then reactivate. *Export CSV → Sessions*.

Reset the data any time: `python manage.py seed_demo --reset`.

---

## Architecture

Server-rendered Django, vanilla JS, no build step.

```
core/
  models.py        Role, User, Subject, TutorProfile, Availability, Favorite, Session, AgendaItem,
                   SessionResource, Review, Message, Notification, ContactInquiry
  services.py      pricing (packages/trial), overlap guard, open slots, Smart Match scoring, stats
  views/           public · market · account · sessions · inbox · dash (dashboards + admin ops)
  templatetags/tf.py   money (4 500 ₸), stars, initials avatars, query-string helpers
  migrations/      0001_initial (original) → 0002_marketplace_upgrade
  tests.py         45 tests
templates/         base + partials, pages/, core/, dash/, admin_ops/, 404/500
static/css/app.css design tokens + components (one file, no framework)
static/js/app.js   toasts, confirm modals, drawers, dropdowns, inline validation, favourites,
                   compare tray, live quote, quiz, inbox polling, charts
static/vendor/     Chart.js 4, Lucide icons (offline)
static/fonts/      Inter variable (Latin + Cyrillic + Kazakh letters + ₸)
locale/            kk / ru catalogs + build_translations.py
```

**Security:** role + ownership checks on every view; CSRF on every POST and `fetch`; private files (certificates, lesson files, attachments) are stored outside `MEDIA_ROOT` and served only through permission-checked views with `Content-Disposition` and `nosniff`; upload allowlist + 5 MB limit + randomised safe filenames; prices, discounts, ratings, response times and status transitions are computed on the server; open-redirect protection on language switch and notification links; logout is POST-only.

**Booking integrity:** only open weekly slots can be booked; booking runs inside `transaction.atomic()` with an overlap check for both tutor and student; accept and reschedule re-check overlaps.

---

## Translations

Strings are wrapped in `{% trans %}` / `gettext_lazy`. `locale/build_translations.py` holds the Kazakh and Russian text and compiles `.po → .mo` with `polib`, so no GNU gettext is needed:

```bash
python manage.py makemessages -l kk -l ru --no-location --no-obsolete   # only if you add strings (needs gettext)
python locale/build_translations.py                                      # fills + compiles, lists anything missing
```

---

## Tests

```bash
python manage.py test
```

Covers public routes, role guards, cross-user 403s, filters/sort/compare, Smart Match scoring, package pricing and double-booking prevention, every session transition, uploads (allowlist, size, safe names), inbox polling and escaping, favourites, contact form, CSV export, notification language, and EN/KK/RU switching.

---

## Deploy (PythonAnywhere)

Follow the usual Django steps (clone → virtualenv → `pip install -r requirements.txt` → `migrate` → `seed_demo` → `collectstatic`). In the WSGI file set:

```python
os.environ["TF_SECRET_KEY"] = "<a long random string>"
os.environ["TF_DEBUG"] = "0"
os.environ["TF_ALLOWED_HOSTS"] = "yourname.pythonanywhere.com"
```

Static mapping: `/static/` → `staticfiles/`, `/media/avatars/` → `media/avatars/`. Do **not** map `private_media/`.
