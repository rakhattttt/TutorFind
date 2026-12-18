# TutorFind

Tutor search and booking platform — final project for **Basics of Information Systems** (KBTU, Fall 2026).

Students find approved tutors, book sessions, track progress, leave reviews and chat with tutors. Admins approve tutors, ban users and manage all data.

**Team:** Zhenisbek Rakhat (24B031784), Rakhymzhan Kuanysh

## Features (exam checklist)

| Requirement | Where |
|---|---|
| 5+ functionalities | Authentication (register/login/logout, ban check), user & tutor profiles, file upload (avatar + certificate), session booking & lifecycle, progress tracking (Sessions Completed + study hours), reviews & ratings (1–5), direct messaging, in-app notifications |
| Multilanguage | EN / KZ / RU switcher in the navbar; all UI text + subject names translated |
| Search | `/` — keyword search over **Tutors, Subjects, Reviews** + filters: subject, min/max price, min rating |
| Admin panel | `/admin-panel/` — ADMIN role only; CRUD for Users, Subjects, Tutors; Approve/Reject tutors; Ban/Unban users |

## Run it

```bash
python -m venv venv
venv\Scripts\activate          # Windows   (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo      # demo data
python manage.py runserver
```

Open http://127.0.0.1:8000

## Demo accounts (password for all: `demo1234`)

| Username | Role | Use it to show |
|---|---|---|
| `admin` | Admin | Admin panel, approve `marat`, ban/unban `dana` |
| `aigerim` | Tutor (approved) | Confirm/complete sessions, messages, notifications |
| `daniyar` | Tutor (approved) | Receives a new review |
| `marat` | Tutor (pending) | Hidden from search until admin approves |
| `alikhan` | Student | Search, book, leave review on Daniyar's completed session, chat |
| `dana` | Student | Ban → login blocked → unban |

## Demo script (≈5 min)

1. Guest: search `patient` → tutor + review found; try price/rating filters; switch EN → KZ → RU.
2. Log in as **alikhan** → open Aigerim → book a session → Sessions page (progress: completed count + hours) → leave review for Daniyar.
3. Log in as **aigerim** → notification badge → confirm & complete the session → reply in Messages.
4. Log in as **admin** → Admin Panel → approve Marat (now visible in search) → ban Dana → try logging in as Dana → unban → add/edit/delete a subject.

## Tech

Django · SQLite · plain HTML/CSS templates · Django i18n (`locale/kk`, `locale/ru`).
8 entities: Role, User, Subject, TutorProfile, Session, Review, Message, Notification.

Translations are already compiled. After editing texts in `locale/build_translations.py`, run `python locale/build_translations.py` (needs `pip install polib`).
