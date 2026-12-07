from __future__ import annotations

import hashlib
from contextlib import asynccontextmanager
import hmac
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("SCHOOL_DB_PATH", BASE_DIR / "school.db"))
SECRET = os.getenv("SECRET", "schoolsphere-development-secret")

def session_digest(token: str) -> str:
    return hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="SchoolSphere", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    result = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 210_000)
    return f"{salt.hex()}:{result.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, digest_hex = stored_hash.split(":", 1)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 210_000)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def init_db() -> None:
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','teacher','student','parent')),
                password_hash TEXT NOT NULL, email TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS parent_students (
                parent_id INTEGER NOT NULL REFERENCES users(id), student_id INTEGER NOT NULL REFERENCES users(id),
                PRIMARY KEY(parent_id, student_id)
            );
            CREATE TABLE IF NOT EXISTS classes (
                id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, grade_level TEXT NOT NULL,
                teacher_id INTEGER NOT NULL REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS class_students (
                class_id INTEGER NOT NULL REFERENCES classes(id), student_id INTEGER NOT NULL REFERENCES users(id),
                PRIMARY KEY(class_id, student_id)
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES users(id),
                attendance_date TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('present','absent','late')),
                note TEXT DEFAULT '', UNIQUE(student_id, attendance_date)
            );
            CREATE TABLE IF NOT EXISTS grades (
                id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES users(id),
                subject TEXT NOT NULL, assessment TEXT NOT NULL, score REAL NOT NULL, max_score REAL NOT NULL,
                graded_at TEXT NOT NULL, teacher_id INTEGER NOT NULL REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS timetable (
                id INTEGER PRIMARY KEY, day_of_week TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
                subject TEXT NOT NULL, teacher_name TEXT NOT NULL, room TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, subject TEXT NOT NULL, details TEXT NOT NULL,
                due_date TEXT NOT NULL, teacher_id INTEGER NOT NULL REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL REFERENCES assignments(id),
                student_id INTEGER NOT NULL REFERENCES users(id), response TEXT NOT NULL,
                submitted_at TEXT NOT NULL, UNIQUE(assignment_id, student_id)
            );
            CREATE TABLE IF NOT EXISTS fees (
                id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES users(id),
                description TEXT NOT NULL, amount REAL NOT NULL, due_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'unpaid' CHECK(status IN ('unpaid','paid')),
                paid_at TEXT, recorded_by INTEGER REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL,
                posted_at TEXT NOT NULL, author_id INTEGER NOT NULL REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, sender_id INTEGER NOT NULL REFERENCES users(id),
                recipient_id INTEGER NOT NULL REFERENCES users(id), subject TEXT NOT NULL, body TEXT NOT NULL,
                sent_at TEXT NOT NULL
            );
        """)
        has_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0
        if not has_users:
            users = [
            ("admin", "Morgan Ellis", "admin", "admin@cedargrove.edu"),
            ("teacher", "Ms. Olivia Chen", "teacher", "olivia.chen@cedargrove.edu"),
            ("student", "Noah Bennett", "student", "noah.bennett@cedargrove.edu"),
            ("parent", "Jamie Bennett", "parent", "jamie.bennett@example.com"),
        ]
            ids: dict[str, int] = {}
            for username, full_name, role, email in users:
                cursor = db.execute(
                    "INSERT INTO users(username,full_name,role,password_hash,email) VALUES(?,?,?,?,?)",
                    (username, full_name, role, hash_password("demo123"), email),
                )
                ids[username] = cursor.lastrowid
            db.execute("INSERT INTO parent_students(parent_id,student_id) VALUES(?,?)", (ids["parent"], ids["student"]))
            today = date.today()
            for offset, status, note in [(0, "present", "Ready for the day"), (-1, "present", ""), (-2, "late", "Arrived at 8:17 AM"), (-3, "present", ""), (-4, "absent", "Family note received")]:
                db.execute("INSERT INTO attendance(student_id,attendance_date,status,note) VALUES(?,?,?,?)",
                           (ids["student"], (today + timedelta(days=offset)).isoformat(), status, note))
            for subject, assessment, score, maximum, days_ago in [
                ("Mathematics", "Fractions quiz", 18, 20, 2), ("Science", "Ecosystems lab", 27, 30, 5),
                ("English", "Reading response", 9, 10, 8), ("History", "Local history project", 44, 50, 12),
            ]:
                db.execute("INSERT INTO grades(student_id,subject,assessment,score,max_score,graded_at,teacher_id) VALUES(?,?,?,?,?,?,?)",
                           (ids["student"], subject, assessment, score, maximum,
                            (today - timedelta(days=days_ago)).isoformat(), ids["teacher"]))
            slots = [("Monday", "08:30", "09:20", "Mathematics", "Ms. Chen", "Room 204"),
                     ("Monday", "09:30", "10:20", "Science", "Mr. Patel", "Lab 1"),
                     ("Tuesday", "08:30", "09:20", "English", "Ms. Chen", "Room 204"),
                     ("Wednesday", "10:30", "11:20", "Art Studio", "Ms. Rivera", "Art Room"),
                     ("Thursday", "09:30", "10:20", "History", "Mr. Patel", "Room 108"),
                     ("Friday", "11:30", "12:20", "Physical Education", "Coach Davis", "Gym")]
            db.executemany("INSERT INTO timetable(day_of_week,start_time,end_time,subject,teacher_name,room) VALUES(?,?,?,?,?,?)", slots)
            assignments = [("Build a food web", "Science", "Create a labeled food web for a local habitat. Include at least six organisms and show energy flow.", (today + timedelta(days=4)).isoformat()),
                           ("A letter from the past", "English", "Write a one-page letter from the perspective of a historical figure.", (today + timedelta(days=7)).isoformat())]
            for title, subject, details, due in assignments:
                db.execute("INSERT INTO assignments(title,subject,details,due_date,teacher_id) VALUES(?,?,?,?,?)",
                           (title, subject, details, due, ids["teacher"]))
            db.execute("INSERT INTO submissions(assignment_id,student_id,response,submitted_at) VALUES(?,?,?,?)",
                       (2, ids["student"], "Dear future reader, our town is changing...", (today - timedelta(days=1)).isoformat()))
            db.executemany("INSERT INTO fees(student_id,description,amount,due_date,status) VALUES(?,?,?,?,?)",
                           [(ids["student"], "Term 2 tuition", 425.00, (today + timedelta(days=12)).isoformat(), "unpaid"),
                            (ids["student"], "Arts materials", 35.00, (today - timedelta(days=15)).isoformat(), "paid")])
            now = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO announcements(title,body,posted_at,author_id) VALUES(?,?,?,?)",
                       ("Winter concert — save the date", "Join us in the auditorium on December 18 at 6:00 PM. Students should arrive by 5:30 PM.", now, ids["admin"]))
            db.execute("INSERT INTO announcements(title,body,posted_at,author_id) VALUES(?,?,?,?)",
                       ("Science fair project check-in", "Bring your project outline to class by Friday. I’m excited to see what you discover!", now, ids["teacher"]))
            db.execute("INSERT INTO messages(sender_id,recipient_id,subject,body,sent_at) VALUES(?,?,?,?,?)",
                       (ids["teacher"], ids["parent"], "Noah’s great work", "Noah has been asking thoughtful questions in science. Keep it up!", now))


        teacher_names = [
            "Avery Johnson", "Priya Sharma", "Lucas Martin", "Sofia Garcia", "Ethan Brooks"
        ]
        student_names = [
            "Mia Carter", "Liam Wilson", "Zoe Thompson", "Ethan Davis", "Ava Martinez",
            "Noah Anderson", "Isla Thomas", "Oliver Jackson", "Emma White", "Leo Harris",
            "Amelia Clark", "James Lewis", "Harper Robinson", "Benjamin Walker", "Ella Young",
            "Mason Hall", "Chloe Allen", "Elijah King", "Grace Wright", "Henry Scott",
        ]
        for index, full_name in enumerate(teacher_names, start=1):
            username = f"teacher{index}"
            if not db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                db.execute(
                    "INSERT INTO users(username,full_name,role,password_hash,email) VALUES(?,?,?,?,?)",
                    (username, full_name, "teacher", hash_password("demo123"), f"{username}@cedargrove.edu"),
                )
        for index, full_name in enumerate(student_names, start=1):
            student_username = f"student{index}"
            parent_username = f"parent{index}"
            if not db.execute("SELECT 1 FROM users WHERE username=?", (student_username,)).fetchone():
                db.execute(
                    "INSERT INTO users(username,full_name,role,password_hash,email) VALUES(?,?,?,?,?)",
                    (student_username, full_name, "student", hash_password("demo123"), f"{student_username}@cedargrove.edu"),
                )
            if not db.execute("SELECT 1 FROM users WHERE username=?", (parent_username,)).fetchone():
                db.execute(
                    "INSERT INTO users(username,full_name,role,password_hash,email) VALUES(?,?,?,?,?)",
                    (parent_username, f"{full_name.split()[0]} {full_name.split()[-1]} Family", "parent", hash_password("demo123"), f"{parent_username}@example.com"),
                )
            parent_id = db.execute("SELECT id FROM users WHERE username=?", (f"parent{index}",)).fetchone()[0]
            student_id = db.execute("SELECT id FROM users WHERE username=?", (f"student{index}",)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO parent_students(parent_id,student_id) VALUES(?,?)", (parent_id, student_id))

        class_specs = [
            ("Grade 6 - Cedar", "Grade 6", "teacher1"),
            ("Grade 6 - Maple", "Grade 6", "teacher2"),
            ("Grade 7 - Cedar", "Grade 7", "teacher3"),
            ("Grade 7 - Maple", "Grade 7", "teacher4"),
            ("Science Lab - Mixed Grades", "Grades 6-7", "teacher5"),
        ]
        for class_name, grade_level, teacher_username in class_specs:
            teacher_id = db.execute("SELECT id FROM users WHERE username=?", (teacher_username,)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO classes(name,grade_level,teacher_id) VALUES(?,?,?)", (class_name, grade_level, teacher_id))
        for index in range(1, 21):
            student_id = db.execute("SELECT id FROM users WHERE username=?", (f"student{index}",)).fetchone()[0]
            homeroom = class_specs[(index - 1) // 5][0]
            homeroom_id = db.execute("SELECT id FROM classes WHERE name=?", (homeroom,)).fetchone()[0]
            lab_id = db.execute("SELECT id FROM classes WHERE name=?", ("Science Lab - Mixed Grades",)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO class_students(class_id,student_id) VALUES(?,?)", (homeroom_id, student_id))
            db.execute("INSERT OR IGNORE INTO class_students(class_id,student_id) VALUES(?,?)", (lab_id, student_id))


def public_user(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "username": row["username"], "full_name": row["full_name"], "role": row["role"], "email": row["email"]}


def current_user(authorization: Annotated[str | None, Header()] = None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in to continue")
    token = authorization[7:]
    with connect() as db:
        row = db.execute("SELECT u.*,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",
                         (session_digest(token),)).fetchone()
        if not row or row["expires_at"] < datetime.now(timezone.utc).isoformat():
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
        return public_user(row)


def require_role(user: dict, *roles: str) -> None:
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="Your role cannot perform this action")


def visible_student_ids(db: sqlite3.Connection, user: dict) -> list[int] | None:
    if user["role"] == "admin" or user["role"] == "teacher":
        return None
    if user["role"] == "student":
        return [user["id"]]
    return [row[0] for row in db.execute("SELECT student_id FROM parent_students WHERE parent_id=?", (user["id"],))]


def ensure_student_visible(db: sqlite3.Connection, user: dict, student_id: int) -> None:
    ids = visible_student_ids(db, user)
    if ids is not None and student_id not in ids:
        raise HTTPException(status_code=403, detail="You can only access linked student records")


def row_dict(row: sqlite3.Row) -> dict:
    return dict(row)


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class AttendanceInput(BaseModel):
    student_username: str
    attendance_date: date
    status: str
    note: str = ""


class GradeInput(BaseModel):
    student_username: str
    subject: str = Field(min_length=1, max_length=80)
    assessment: str = Field(min_length=1, max_length=120)
    score: float = Field(ge=0)
    max_score: float = Field(gt=0)


class TimetableInput(BaseModel):
    day_of_week: str
    start_time: str
    end_time: str
    subject: str
    teacher_name: str
    room: str


class AssignmentInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=80)
    details: str = Field(min_length=1, max_length=2000)
    due_date: date


class SubmissionInput(BaseModel):
    response: str = Field(min_length=1, max_length=10000)


class FeeInput(BaseModel):
    student_username: str
    description: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0)
    due_date: date


class AnnouncementInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=3000)


class MessageInput(BaseModel):
    recipient_username: str
    subject: str = Field(min_length=1, max_length=150)
    body: str = Field(min_length=1, max_length=5000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "app": "SchoolSphere"}


@app.post("/api/login")
def login(payload: LoginInput) -> dict:
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE username=?", (payload.username.strip().lower(),)).fetchone()
        if not user or not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Incorrect username or password")
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
        db.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)",
                   (session_digest(token), user["id"], expires))
        return {"access_token": token, "token_type": "bearer", "user": public_user(user)}


@app.post("/api/logout")
def logout(user: Annotated[dict, Depends(current_user)], authorization: Annotated[str, Header()]) -> dict:
    token = authorization[7:]
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (session_digest(token),))
    return {"status": "signed out"}


@app.get("/api/me")
def me(user: Annotated[dict, Depends(current_user)]) -> dict:
    return user


@app.get("/api/dashboard")
def dashboard(user: Annotated[dict, Depends(current_user)]) -> dict:
    with connect() as db:
        ids = visible_student_ids(db, user)
        if ids is None:
            student_count = db.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]
            announcement_count = db.execute("SELECT COUNT(*) FROM announcements").fetchone()[0]
            return {"role": user["role"], "student_count": student_count, "announcement_count": announcement_count,
                    "attendance_today": db.execute("SELECT COUNT(*) FROM attendance WHERE attendance_date=? AND status='present'", (date.today().isoformat(),)).fetchone()[0]}
        if not ids:
            return {"role": user["role"], "student_count": 0, "attendance_rate": 0, "average_grade": 0, "pending_assignments": 0, "unpaid_fees": 0}
        placeholders = ",".join("?" for _ in ids)
        attendance = db.execute(f"SELECT COUNT(*) AS total,SUM(CASE WHEN status='present' THEN 1 ELSE 0 END) AS present FROM attendance WHERE student_id IN ({placeholders})", ids).fetchone()
        grades = db.execute(f"SELECT AVG(score * 100.0 / max_score) FROM grades WHERE student_id IN ({placeholders})", ids).fetchone()[0]
        pending = db.execute(f"SELECT COUNT(*) FROM assignments a WHERE NOT EXISTS (SELECT 1 FROM submissions s WHERE s.assignment_id=a.id AND s.student_id IN ({placeholders}))", ids).fetchone()[0]
        fees = db.execute(f"SELECT COUNT(*) FROM fees WHERE student_id IN ({placeholders}) AND status='unpaid'", ids).fetchone()[0]
        return {"role": user["role"], "student_count": len(ids), "attendance_rate": round(100 * (attendance["present"] or 0) / attendance["total"], 1) if attendance["total"] else 0,
                "average_grade": round(grades or 0, 1), "pending_assignments": pending, "unpaid_fees": fees}


@app.get("/api/users")
def users(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    with connect() as db:
        return [public_user(row) for row in db.execute("SELECT * FROM users WHERE id<>? ORDER BY full_name", (user["id"],))]


@app.get("/api/classes")
def get_classes(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    with connect() as db:
        query = "SELECT c.id,c.name,c.grade_level,c.teacher_id,u.full_name AS teacher_name FROM classes c JOIN users u ON u.id=c.teacher_id"
        parameters: list[int] = []
        if user["role"] == "teacher":
            query += " WHERE c.teacher_id=?"
            parameters.append(user["id"])
        elif user["role"] == "student":
            query += " JOIN class_students cs ON cs.class_id=c.id WHERE cs.student_id=?"
            parameters.append(user["id"])
        elif user["role"] == "parent":
            query += " JOIN class_students cs ON cs.class_id=c.id JOIN parent_students ps ON ps.student_id=cs.student_id WHERE ps.parent_id=?"
            parameters.append(user["id"])
        return [row_dict(row) for row in db.execute(query + " ORDER BY c.grade_level,c.name", parameters)]


@app.get("/api/attendance")
def get_attendance(user: Annotated[dict, Depends(current_user)], student_username: str | None = None) -> list[dict]:
    with connect() as db:
        ids = visible_student_ids(db, user)
        if student_username:
            student = db.execute("SELECT id FROM users WHERE username=? AND role='student'", (student_username,)).fetchone()
            if not student:
                raise HTTPException(status_code=404, detail="Student not found")
            ensure_student_visible(db, user, student["id"])
            ids = [student["id"]]
        if ids is None:
            rows = db.execute("SELECT a.*,u.full_name AS student_name,u.username AS student_username FROM attendance a JOIN users u ON u.id=a.student_id ORDER BY attendance_date DESC")
        elif ids:
            marks = ",".join("?" for _ in ids)
            rows = db.execute(f"SELECT a.*,u.full_name AS student_name,u.username AS student_username FROM attendance a JOIN users u ON u.id=a.student_id WHERE student_id IN ({marks}) ORDER BY attendance_date DESC", ids)
        else:
            return []
        return [row_dict(row) for row in rows]


@app.post("/api/attendance")
def mark_attendance(payload: AttendanceInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "teacher")
    if payload.status not in {"present", "absent", "late"}:
        raise HTTPException(status_code=422, detail="Status must be present, absent, or late")
    with connect() as db:
        student = db.execute("SELECT id FROM users WHERE username=? AND role='student'", (payload.student_username,)).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail="Student not found")
        db.execute("INSERT INTO attendance(student_id,attendance_date,status,note) VALUES(?,?,?,?) ON CONFLICT(student_id,attendance_date) DO UPDATE SET status=excluded.status,note=excluded.note",
                   (student["id"], payload.attendance_date.isoformat(), payload.status, payload.note))
        return {"status": "saved", "student_username": payload.student_username, "attendance_date": payload.attendance_date.isoformat(), "mark": payload.status}


@app.get("/api/grades")
def get_grades(user: Annotated[dict, Depends(current_user)], student_username: str | None = None) -> list[dict]:
    with connect() as db:
        ids = visible_student_ids(db, user)
        if student_username:
            student = db.execute("SELECT id FROM users WHERE username=? AND role='student'", (student_username,)).fetchone()
            if not student:
                raise HTTPException(status_code=404, detail="Student not found")
            ensure_student_visible(db, user, student["id"])
            ids = [student["id"]]
        query = "SELECT g.*,u.full_name AS student_name,u.username AS student_username FROM grades g JOIN users u ON u.id=g.student_id"
        if ids is not None:
            if not ids:
                return []
            query += f" WHERE g.student_id IN ({','.join('?' for _ in ids)})"
            rows = db.execute(query + " ORDER BY graded_at DESC", ids)
        else:
            rows = db.execute(query + " ORDER BY graded_at DESC")
        return [row_dict(row) for row in rows]


@app.post("/api/grades")
def add_grade(payload: GradeInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "teacher")
    if payload.score > payload.max_score:
        raise HTTPException(status_code=422, detail="Score cannot exceed maximum score")
    with connect() as db:
        student = db.execute("SELECT id FROM users WHERE username=? AND role='student'", (payload.student_username,)).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail="Student not found")
        cursor = db.execute("INSERT INTO grades(student_id,subject,assessment,score,max_score,graded_at,teacher_id) VALUES(?,?,?,?,?,?,?)",
                            (student["id"], payload.subject, payload.assessment, payload.score, payload.max_score, date.today().isoformat(), user["id"]))
        return {"id": cursor.lastrowid, "status": "saved"}


@app.get("/api/timetable")
def get_timetable(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    with connect() as db:
        return [row_dict(row) for row in db.execute("SELECT * FROM timetable ORDER BY CASE day_of_week WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 ELSE 6 END,start_time")]


@app.post("/api/timetable")
def add_timetable(payload: TimetableInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "admin")
    with connect() as db:
        cursor = db.execute("INSERT INTO timetable(day_of_week,start_time,end_time,subject,teacher_name,room) VALUES(?,?,?,?,?,?)",
                            tuple(payload.model_dump().values()))
        return {"id": cursor.lastrowid, "status": "saved"}


@app.put("/api/timetable/{slot_id}")
def update_timetable(slot_id: int, payload: TimetableInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "admin")
    with connect() as db:
        cursor = db.execute(
            "UPDATE timetable SET day_of_week=?,start_time=?,end_time=?,subject=?,teacher_name=?,room=? WHERE id=?",
            (*payload.model_dump().values(), slot_id),
        )
        if not cursor.rowcount:
            raise HTTPException(status_code=404, detail="Timetable slot not found")
        return {"id": slot_id, "status": "updated"}


@app.get("/api/assignments")
def get_assignments(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    with connect() as db:
        ids = visible_student_ids(db, user)
        rows = db.execute("SELECT a.*,u.full_name AS teacher_name FROM assignments a JOIN users u ON u.id=a.teacher_id ORDER BY due_date")
        results = []
        for row in rows:
            item = row_dict(row)
            if ids is not None and ids:
                marks = ",".join("?" for _ in ids)
                item["submissions"] = [row_dict(s) for s in db.execute(f"SELECT s.*,u.full_name AS student_name FROM submissions s JOIN users u ON u.id=s.student_id WHERE assignment_id=? AND student_id IN ({marks})", [row["id"], *ids])]
            else:
                item["submissions"] = [row_dict(s) for s in db.execute("SELECT s.*,u.full_name AS student_name FROM submissions s JOIN users u ON u.id=s.student_id WHERE assignment_id=?", (row["id"],))]
            results.append(item)
        return results


@app.post("/api/assignments")
def create_assignment(payload: AssignmentInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "teacher")
    with connect() as db:
        cursor = db.execute("INSERT INTO assignments(title,subject,details,due_date,teacher_id) VALUES(?,?,?,?,?)",
                            (payload.title, payload.subject, payload.details, payload.due_date.isoformat(), user["id"]))
        return {"id": cursor.lastrowid, "status": "created"}


@app.post("/api/assignments/{assignment_id}/submit")
def submit_assignment(assignment_id: int, payload: SubmissionInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "student")
    with connect() as db:
        if not db.execute("SELECT 1 FROM assignments WHERE id=?", (assignment_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Assignment not found")
        db.execute("INSERT INTO submissions(assignment_id,student_id,response,submitted_at) VALUES(?,?,?,?) ON CONFLICT(assignment_id,student_id) DO UPDATE SET response=excluded.response,submitted_at=excluded.submitted_at",
                   (assignment_id, user["id"], payload.response, datetime.now(timezone.utc).isoformat()))
        return {"status": "submitted", "assignment_id": assignment_id}


@app.get("/api/fees")
def get_fees(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    with connect() as db:
        ids = visible_student_ids(db, user)
        query = "SELECT f.*,u.full_name AS student_name,u.username AS student_username FROM fees f JOIN users u ON u.id=f.student_id"
        if ids is not None:
            if not ids:
                return []
            query += f" WHERE f.student_id IN ({','.join('?' for _ in ids)})"
            rows = db.execute(query + " ORDER BY due_date", ids)
        else:
            rows = db.execute(query + " ORDER BY due_date")
        return [row_dict(row) for row in rows]


@app.post("/api/fees")
def create_fee(payload: FeeInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "admin")
    with connect() as db:
        student = db.execute("SELECT id FROM users WHERE username=? AND role='student'", (payload.student_username,)).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail="Student not found")
        cursor = db.execute("INSERT INTO fees(student_id,description,amount,due_date) VALUES(?,?,?,?)",
                            (student["id"], payload.description, payload.amount, payload.due_date.isoformat()))
        return {"id": cursor.lastrowid, "status": "created"}


@app.post("/api/fees/{fee_id}/pay")
def pay_fee(fee_id: int, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "parent")
    with connect() as db:
        fee = db.execute("SELECT * FROM fees WHERE id=?", (fee_id,)).fetchone()
        if not fee:
            raise HTTPException(status_code=404, detail="Fee not found")
        ensure_student_visible(db, user, fee["student_id"])
        if fee["status"] == "paid":
            return {"status": "already paid", "fee_id": fee_id}
        db.execute("UPDATE fees SET status='paid',paid_at=?,recorded_by=? WHERE id=?",
                   (datetime.now(timezone.utc).isoformat(), user["id"], fee_id))
        return {"status": "paid", "fee_id": fee_id, "payment_mode": "mock"}


@app.get("/api/announcements")
def get_announcements(user: Annotated[dict, Depends(current_user)]) -> list[dict]:
    with connect() as db:
        return [row_dict(row) for row in db.execute("SELECT a.*,u.full_name AS author_name,u.role AS author_role FROM announcements a JOIN users u ON u.id=a.author_id ORDER BY posted_at DESC")]


@app.post("/api/announcements")
def create_announcement(payload: AnnouncementInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    require_role(user, "admin", "teacher")
    with connect() as db:
        cursor = db.execute("INSERT INTO announcements(title,body,posted_at,author_id) VALUES(?,?,?,?)",
                            (payload.title, payload.body, datetime.now(timezone.utc).isoformat(), user["id"]))
        return {"id": cursor.lastrowid, "status": "posted"}


@app.get("/api/messages")
def get_messages(user: Annotated[dict, Depends(current_user)], folder: str = Query(default="inbox", pattern="^(inbox|sent)$")) -> list[dict]:
    with connect() as db:
        if folder == "sent":
            rows = db.execute("SELECT m.*,s.full_name AS sender_name,s.username AS sender_username,r.full_name AS recipient_name,r.username AS recipient_username FROM messages m JOIN users s ON s.id=m.sender_id JOIN users r ON r.id=m.recipient_id WHERE sender_id=? ORDER BY sent_at DESC", (user["id"],))
        else:
            rows = db.execute("SELECT m.*,s.full_name AS sender_name,s.username AS sender_username,r.full_name AS recipient_name,r.username AS recipient_username FROM messages m JOIN users s ON s.id=m.sender_id JOIN users r ON r.id=m.recipient_id WHERE recipient_id=? ORDER BY sent_at DESC", (user["id"],))
        return [row_dict(row) for row in rows]


@app.post("/api/messages")
def send_message(payload: MessageInput, user: Annotated[dict, Depends(current_user)]) -> dict:
    with connect() as db:
        recipient = db.execute("SELECT id FROM users WHERE username=?", (payload.recipient_username.strip().lower(),)).fetchone()
        if not recipient:
            raise HTTPException(status_code=404, detail="Recipient not found")
        cursor = db.execute("INSERT INTO messages(sender_id,recipient_id,subject,body,sent_at) VALUES(?,?,?,?,?)",
                            (user["id"], recipient["id"], payload.subject, payload.body, datetime.now(timezone.utc).isoformat()))
        return {"id": cursor.lastrowid, "status": "sent"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
