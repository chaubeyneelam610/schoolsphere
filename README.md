# SchoolSphere — School Management

SchoolSphere is a responsive school portal prototype built with FastAPI, SQLite, and vanilla HTML/CSS/JavaScript. It includes role-aware dashboards and APIs for attendance, grades, classes and class rosters, timetable, assignments/submissions, mock fee payments, announcements, and inbox/sent messaging.

## Run locally

Python 3.10+ is recommended.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" python app.py
```

The app listens on `PORT` (default `8000`). Set `SCHOOL_DB_PATH` to select a different SQLite file. On first startup the database is initialized and seeded automatically. Seed setup is additive and safe to rerun. For a fresh demo database, stop the app and remove the configured database file before restarting.

## Demo accounts

All demo accounts use password `demo123`. The original accounts remain available:

| Role | Username | Name |
| --- | --- | --- |
| Admin | `admin` | Morgan Ellis |
| Teacher | `teacher` | Ms. Olivia Chen |
| Student | `student` | Noah Bennett |
| Parent | `parent` | Jamie Bennett |

Additional accounts are `teacher1`–`teacher5`, `student1`–`student20`, and `parent1`–`parent20`. Each numbered parent is linked to the student with the matching number. The five seeded classes have teacher assignments, student rosters, and a mixed-grade science lab. Use `/api/classes` with a bearer token to view classes available to your role.

Teachers can mark attendance, enter grades, and create assignments. Admin can manage timetable entries and fees. Admin and teachers can post announcements. Students can submit assignment text. Parents can record mock fee payments (no payment processor is connected). Every signed-in user can message other demo users.

## API and tests

Interactive API docs are available at `/docs`. `POST /api/login` returns a bearer session token; provide it as `Authorization: Bearer <token>` to access protected endpoints. Sessions expire after 12 hours. Passwords use salted PBKDF2-HMAC-SHA256 hashes; session tokens are stored as HMAC-SHA256 hashes using `SECRET`.

```sh
python -m pytest tests/test_app.py -x -q
```

See [DEPLOY.md](DEPLOY.md) for Render, Railway, and Docker setup.
