"""Unified database, file storage, and real-time event layer.

Uses Railway PostgreSQL when DATABASE_URL is configured, and falls back to a
local SQLite database (edutrack.db) for local development.
"""
import io
import mimetypes
import os
import sqlite3
import threading
from datetime import datetime, timezone
from flask import send_file, session

try:
    import psycopg2
    import psycopg2.pool
    _PG_AVAILABLE = True
except ImportError:
    psycopg2 = None
    _PG_AVAILABLE = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _normalize_db_url(raw):
    url = (raw or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


DATABASE_URL = _normalize_db_url(os.environ.get("DATABASE_URL"))
USE_POSTGRES = bool(DATABASE_URL and _PG_AVAILABLE)
SQLITE_PATH = os.environ.get("SQLITE_PATH", os.path.join(BASE_DIR, "edutrack.db"))
RESET_DB_ON_START = os.environ.get("RESET_DB_ON_START", "false").lower() == "true"

if _PG_AVAILABLE:
    IntegrityError = (sqlite3.IntegrityError, psycopg2.IntegrityError)
else:
    IntegrityError = (sqlite3.IntegrityError,)

_POOL = None
_POOL_PID = None
_POOL_LOCK = threading.Lock()
_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY = False
_LOCAL_NOTIFY = threading.Condition()


class CompatRow:
    """Row wrapper supporting row['col'], row[0], tuple unpacking, and dict(row)."""

    def __init__(self, cols, vals):
        self._cols = tuple(cols)
        self._vals = tuple(vals)
        self._map = {c: i for i, c in enumerate(self._cols)}

    def __getitem__(self, key):
        if isinstance(key, (int, slice)):
            return self._vals[key]
        return self._vals[self._map[key]]

    def __iter__(self):
        return iter(self._vals)

    def __len__(self):
        return len(self._vals)

    def keys(self):
        return self._cols

    def get(self, key, default=None):
        idx = self._map.get(key)
        return self._vals[idx] if idx is not None else default

    def __repr__(self):
        return repr(dict(zip(self._cols, self._vals)))


def _adapt_sql(sql):
    """Translate SQLite '?' placeholders to PostgreSQL '%s' outside string literals."""
    if not USE_POSTGRES:
        return sql
    out = []
    in_single = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class CompatCursor:
    """Cursor wrapper providing uniform CompatRow results across SQLite and PostgreSQL."""

    def __init__(self, raw_cursor):
        self._cur = raw_cursor

    @property
    def rowcount(self):
        return self._cur.rowcount

    @property
    def lastrowid(self):
        return getattr(self._cur, "lastrowid", None)

    @property
    def description(self):
        return self._cur.description

    def _wrap(self, row):
        if row is None:
            return None
        if isinstance(row, CompatRow):
            return row
        cols = [d[0] for d in (self._cur.description or ())]
        return CompatRow(cols, row)

    def fetchone(self):
        return self._wrap(self._cur.fetchone())

    def fetchall(self):
        rows = self._cur.fetchall()
        if not rows or isinstance(rows[0], CompatRow):
            return rows
        cols = [d[0] for d in (self._cur.description or ())]
        return [CompatRow(cols, r) for r in rows]

    def __iter__(self):
        return iter(self.fetchall())

    def close(self):
        self._cur.close()


class CompatConn:
    """Connection wrapper supporting SQLite and pooled PostgreSQL uniformly."""

    def __init__(self, raw_conn, pool=None):
        self._conn = raw_conn
        self._pool = pool
        self._closed = False

    def execute(self, sql, params=()):
        adapted = _adapt_sql(sql)
        cur = self._conn.cursor()
        if params:
            cur.execute(adapted, tuple(params))
        else:
            cur.execute(adapted)
        return CompatCursor(cur)

    def executemany(self, sql, seq_of_params):
        adapted = _adapt_sql(sql)
        cur = self._conn.cursor()
        cur.executemany(adapted, seq_of_params)
        return CompatCursor(cur)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._pool is not None:
            try:
                self._conn.rollback()
            except Exception:
                pass
            self._pool.putconn(self._conn)
        else:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.rollback()
        else:
            self.commit()
        return False


def _get_pg_pool():
    global _POOL, _POOL_PID
    pid = os.getpid()
    if _POOL is None or _POOL_PID != pid:
        with _POOL_LOCK:
            if _POOL is None or _POOL_PID != pid:
                _POOL = psycopg2.pool.ThreadedConnectionPool(
                    1,
                    int(os.environ.get("DB_POOL_MAX", "15")),
                    dsn=DATABASE_URL,
                )
                _POOL_PID = pid
    return _POOL


def _borrow_pg_conn():
    pool = _get_pg_pool()
    conn = pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.close()
        conn.rollback()
        return conn, pool
    except Exception:
        try:
            pool.putconn(conn, close=True)
        except Exception:
            pass
        conn = pool.getconn()
        return conn, pool


def get_conn():
    """Return a CompatConn connected to Railway PostgreSQL or local SQLite."""
    if DATABASE_URL and not _PG_AVAILABLE:
        raise RuntimeError("DATABASE_URL is set but psycopg2 is not installed.")
    if USE_POSTGRES:
        raw, pool = _borrow_pg_conn()
        return CompatConn(raw, pool=pool)
    os.makedirs(os.path.dirname(SQLITE_PATH) or ".", exist_ok=True)
    raw = sqlite3.connect(SQLITE_PATH, timeout=30, check_same_thread=False)
    raw.execute("PRAGMA journal_mode=WAL")
    raw.row_factory = (
        lambda cur, row: CompatRow([d[0] for d in cur.description], row)
        if cur.description else row
    )
    return CompatConn(raw)


def _table_columns(conn, table):
    if USE_POSTGRES:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = ?",
            (table,),
        ).fetchall()
        return {r[0] for r in rows}
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r[1] for r in rows}


def add_missing_columns(conn, table, wanted):
    existing = _table_columns(conn, table)
    for name, col_type in wanted.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}")


DETAILS_FIELDS = [
    "name", "college_id", "email", "batch", "department", "prev_mentor", "curr_mentor",
    "dob", "gender", "community", "religion", "caste", "languages",
    "aadhaar", "pan", "passport",
    "father_name", "father_job", "father_phone", "father_address",
    "mother_name", "mother_job", "mother_phone", "mother_address",
    "reg_no", "admission_year", "admission_mode",
    "sslc_year", "sslc_percent", "hsc_year", "hsc_percent",
    "bus_address",
]

DEFAULT_TEACHERS = [
    ("Dr. Ramesh", "Data Structures"),
    ("Ms. Priya", "DBMS"),
    ("Mr. Kumar", "Operating Systems"),
    ("Dr. Lakshmi", "Networks"),
    ("Mr. Arun", "Maths"),
]


def init_all_dbs():
    """Initialize all application tables and seed essential baseline accounts."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY:
            return
        from werkzeug.security import generate_password_hash

        pk = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
        blob = "BYTEA" if USE_POSTGRES else "BLOB"
        bigint = "BIGINT" if USE_POSTGRES else "INTEGER"

        if not USE_POSTGRES and RESET_DB_ON_START:
            for suffix in ("", "-wal", "-shm"):
                path = SQLITE_PATH + suffix
                if os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

        conn = get_conn()
        locked = False
        try:
            if USE_POSTGRES:
                conn.execute("SELECT pg_advisory_lock(847291)")
                locked = True

            conn.execute(f"""CREATE TABLE IF NOT EXISTS users (
                id {pk},
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL,
                active INTEGER DEFAULT 1,
                mentor_id INTEGER
            )""")

            conn.execute(f"""CREATE TABLE IF NOT EXISTS students (
                id {pk},
                user_id INTEGER,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                department TEXT,
                year TEXT,
                phone TEXT,
                cgpa REAL,
                pgpa REAL,
                achievements REAL,
                attendance REAL,
                arrears INTEGER,
                photo TEXT
            )""")

            add_missing_columns(conn, "users", {"active": "INTEGER DEFAULT 1", "mentor_id": "INTEGER"})
            add_missing_columns(conn, "students", {
                "user_id": "INTEGER",
                "cgpa": "REAL",
                "pgpa": "REAL",
                "achievements": "REAL",
                "attendance": "REAL",
                "arrears": "INTEGER",
                "photo": "TEXT",
            })

            detail_cols = ", ".join(f"{f} TEXT" for f in DETAILS_FIELDS if f != "college_id")
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS details (college_id TEXT PRIMARY KEY, {detail_cols}, photo TEXT)"
            )

            conn.execute(
                "CREATE TABLE IF NOT EXISTS checkin(student TEXT, day TEXT, PRIMARY KEY(student, day))"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS marks("
                "student TEXT, exam TEXT, subject TEXT, mark REAL, max_mark REAL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS results("
                "student TEXT, semester INTEGER, subject TEXT, grade TEXT, points REAL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS grade_dist("
                "scope TEXT, grade TEXT, n INTEGER, PRIMARY KEY(scope, grade))"
            )
            conn.execute(f"""CREATE TABLE IF NOT EXISTS docs (
                id {pk},
                student TEXT,
                kind TEXT,
                title TEXT,
                category TEXT,
                day TEXT,
                note TEXT,
                fname TEXT,
                orig TEXT
            )""")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS idocs("
                "student TEXT, dtype TEXT, number TEXT, expiry TEXT, fname TEXT, PRIMARY KEY(student, dtype))"
            )
            conn.execute(f"""CREATE TABLE IF NOT EXISTS leaves (
                id {pk},
                student TEXT,
                kind TEXT,
                from_day TEXT,
                to_day TEXT,
                days INTEGER,
                reason TEXT,
                place TEXT,
                status TEXT,
                remark TEXT,
                fname TEXT,
                orig TEXT,
                created TEXT
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS clubs (
                id {pk},
                name TEXT,
                descr TEXT,
                coordinator TEXT
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS events (
                id {pk},
                title TEXT,
                club_id INTEGER,
                day TEXT,
                time TEXT,
                venue TEXT,
                descr TEXT,
                deadline TEXT
            )""")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS event_reg("
                "event_id INTEGER, student TEXT, created TEXT, "
                "name TEXT, regno TEXT, dept TEXT, year TEXT, phone TEXT, email TEXT, extra TEXT, "
                "PRIMARY KEY(event_id, student))"
            )
            add_missing_columns(conn, "event_reg", {
                c: "TEXT" for c in ("name", "regno", "dept", "year", "phone", "email", "extra")
            })
            conn.execute(
                "CREATE TABLE IF NOT EXISTS club_members("
                "club_id INTEGER, student TEXT, created TEXT, PRIMARY KEY(club_id, student))"
            )
            conn.execute("CREATE TABLE IF NOT EXISTS ev_meta(k TEXT PRIMARY KEY)")

            conn.execute(f"""CREATE TABLE IF NOT EXISTS exams (
                id {pk},
                code TEXT,
                subject TEXT,
                exam_date TEXT,
                session TEXT,
                time TEXT
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS hall_requests (
                id {pk},
                user_id INTEGER,
                reg_no TEXT,
                student_name TEXT,
                status TEXT,
                reason TEXT,
                requested_at TEXT
            )""")
            add_missing_columns(conn, "hall_requests", {"user_id": "INTEGER"})

            conn.execute("""CREATE TABLE IF NOT EXISTS hall_tickets (
                user_id INTEGER PRIMARY KEY,
                college_name TEXT DEFAULT '',
                exam_title TEXT DEFAULT '',
                reg_no TEXT DEFAULT '',
                hall TEXT DEFAULT '',
                seat TEXT DEFAULT '',
                instructions TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            )""")

            conn.execute(f"""CREATE TABLE IF NOT EXISTS student_fees (
                id {pk},
                student_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                total INTEGER NOT NULL DEFAULT 0,
                paid INTEGER NOT NULL DEFAULT 0,
                due_date TEXT DEFAULT ''
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS fee_payments (
                id {pk},
                student_id INTEGER NOT NULL,
                fee_id INTEGER,
                receipt TEXT NOT NULL,
                paid_date TEXT NOT NULL,
                fee_name TEXT NOT NULL,
                amount INTEGER NOT NULL,
                mode TEXT NOT NULL
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS teachers (
                id {pk},
                name TEXT NOT NULL,
                subject TEXT NOT NULL,
                staff_user_id INTEGER,
                mentor_id INTEGER
            )""")
            add_missing_columns(conn, "teachers", {
                "staff_user_id": "INTEGER",
                "mentor_id": "INTEGER",
            })
            conn.execute(f"""CREATE TABLE IF NOT EXISTS teacher_feedback (
                id {pk},
                student_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                rating INTEGER NOT NULL,
                comment TEXT DEFAULT '',
                submitted_at TEXT NOT NULL,
                staff_id INTEGER,
                teacher_label TEXT DEFAULT '',
                UNIQUE(student_id, teacher_id)
            )""")
            add_missing_columns(conn, "teacher_feedback", {
                "staff_id": "INTEGER",
                "teacher_label": "TEXT DEFAULT ''",
            })

            conn.execute(f"""CREATE TABLE IF NOT EXISTS timetable (
                id {pk},
                mentor_id INTEGER NOT NULL,
                day_num INTEGER NOT NULL,
                period_num INTEGER NOT NULL,
                subject TEXT DEFAULT '',
                cell_type TEXT DEFAULT 'normal',
                UNIQUE(mentor_id, day_num, period_num)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS timetable_slots (
                mentor_id INTEGER NOT NULL,
                period_num INTEGER NOT NULL,
                label TEXT NOT NULL,
                time_range TEXT NOT NULL,
                PRIMARY KEY(mentor_id, period_num)
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS placement_progress (
                user_id INTEGER NOT NULL,
                qid TEXT NOT NULL,
                topic TEXT NOT NULL,
                level TEXT NOT NULL,
                choice INTEGER NOT NULL,
                is_correct INTEGER NOT NULL,
                answered_at TEXT NOT NULL,
                PRIMARY KEY(user_id, qid)
            )""")

            conn.execute(f"""CREATE TABLE IF NOT EXISTS internships (
                id {pk},
                user_id INTEGER NOT NULL,
                company_name TEXT NOT NULL,
                role_title TEXT DEFAULT '',
                start_date TEXT DEFAULT '',
                end_date TEXT DEFAULT '',
                location_note TEXT DEFAULT '',
                offer_file TEXT DEFAULT '',
                offer_orig TEXT DEFAULT '',
                offer_status TEXT DEFAULT 'Pending',
                offer_remark TEXT DEFAULT '',
                geotag_file TEXT DEFAULT '',
                geotag_orig TEXT DEFAULT '',
                cert_file TEXT DEFAULT '',
                cert_orig TEXT DEFAULT '',
                cert_status TEXT DEFAULT 'Not Uploaded',
                cert_remark TEXT DEFAULT '',
                overall_status TEXT DEFAULT 'Offer Pending',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS stored_files (
                bucket TEXT NOT NULL,
                filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                data {blob} NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(bucket, filename)
            )""")
            conn.execute(f"""CREATE TABLE IF NOT EXISTS realtime_events (
                channel TEXT PRIMARY KEY,
                version {bigint} NOT NULL DEFAULT 0,
                event_type TEXT DEFAULT '',
                message TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            )""")

            default_staff_email = "staff@edutrack.com"
            default_users = [
                ("Admin Staff", default_staff_email, "staff123", "staff"),
                ("Student One", "student@edutrack.com", "student123", "student"),
            ]
            for name, email, pwd, role in default_users:
                if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone() is None:
                    conn.execute(
                        "INSERT INTO users (name, email, password, role, active) VALUES (?, ?, ?, ?, 1)",
                        (name, email, generate_password_hash(pwd), role),
                    )

            conn.execute(
                """UPDATE users SET mentor_id = (SELECT id FROM users WHERE email = ?)
                   WHERE role = 'student' AND mentor_id IS NULL""",
                (default_staff_email,),
            )
            conn.execute(
                """UPDATE students SET user_id = (SELECT id FROM users WHERE users.email = students.email)
                   WHERE user_id IS NULL"""
            )

            if conn.execute("SELECT COUNT(*) FROM teachers").fetchone()[0] == 0:
                for tname, tsubj in DEFAULT_TEACHERS:
                    conn.execute(
                        "INSERT INTO teachers (name, subject) VALUES (?, ?)",
                        (tname, tsubj),
                    )

            now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
            conn.execute(
                "INSERT INTO realtime_events(channel, version, event_type, message, updated_at) "
                "VALUES('global', 1, 'init', 'ready', ?) ON CONFLICT (channel) DO NOTHING",
                (now_iso,),
            )

            conn.commit()
            _SCHEMA_READY = True
        finally:
            if locked:
                try:
                    conn.execute("SELECT pg_advisory_unlock(847291)")
                    conn.commit()
                except Exception:
                    pass
            conn.close()


def save_stored_file(bucket, filename, data, content_type=None):
    """Persist an uploaded file inside the database so it survives container restarts."""
    if not content_type:
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw = psycopg2.Binary(data) if USE_POSTGRES else bytes(data)
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                "INSERT INTO stored_files(bucket, filename, content_type, data, created_at) "
                "VALUES(?, ?, ?, ?, ?) "
                "ON CONFLICT (bucket, filename) DO UPDATE SET "
                "content_type = EXCLUDED.content_type, data = EXCLUDED.data, created_at = EXCLUDED.created_at",
                (bucket, filename, content_type, raw, now_iso),
            )
    finally:
        conn.close()


def send_stored_file(bucket, filename, legacy_dirs=()):
    """Serve a file from the database, falling back to legacy local disk folders if present."""
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT content_type, data FROM stored_files WHERE bucket = ? AND filename = ?",
            (bucket, filename),
        ).fetchone()
    finally:
        conn.close()

    if row:
        return send_file(
            io.BytesIO(bytes(row["data"])),
            mimetype=row["content_type"] or "application/octet-stream",
            download_name=filename,
        )

    for folder in legacy_dirs:
        if folder:
            path = os.path.join(folder, filename)
            if os.path.isfile(path):
                return send_file(path, download_name=filename)
    return None


def delete_stored_file(bucket, filename, legacy_dirs=()):
    """Remove a file from database storage and any legacy disk path."""
    if not filename:
        return
    conn = get_conn()
    try:
        with conn:
            conn.execute(
                "DELETE FROM stored_files WHERE bucket = ? AND filename = ?",
                (bucket, filename),
            )
    finally:
        conn.close()
    for folder in legacy_dirs:
        if folder:
            try:
                os.remove(os.path.join(folder, filename))
            except OSError:
                pass


def publish_realtime(scope="staff", event_type="update", message="", student_id=None):
    """Bump version counters for real-time listeners across workers and wake local SSE."""
    channels = []
    if scope == "global":
        channels.extend(["global", "staff"])
    else:
        channels.append("staff")
    if student_id is not None:
        channels.append(f"student:{student_id}")

    now_iso = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    conn = get_conn()
    try:
        with conn:
            for ch in dict.fromkeys(channels):
                conn.execute(
                    "INSERT INTO realtime_events(channel, version, event_type, message, updated_at) "
                    "VALUES(?, 1, ?, ?, ?) "
                    "ON CONFLICT (channel) DO UPDATE SET "
                    "version = realtime_events.version + 1, "
                    "event_type = EXCLUDED.event_type, "
                    "message = EXCLUDED.message, "
                    "updated_at = EXCLUDED.updated_at",
                    (ch, event_type, message, now_iso),
                )
    finally:
        conn.close()

    with _LOCAL_NOTIFY:
        _LOCAL_NOTIFY.notify_all()


def get_channel_versions(channels):
    """Return latest version map and per-channel metadata for the requested channels."""
    if not channels:
        return {}, {}
    placeholders = ", ".join("?" for _ in channels)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT channel, version, event_type, message, updated_at "
            f"FROM realtime_events WHERE channel IN ({placeholders})",
            tuple(channels),
        ).fetchall()
    finally:
        conn.close()

    versions = {ch: 0 for ch in channels}
    details = {}
    for r in rows:
        ch = r["channel"]
        versions[ch] = int(r["version"] or 0)
        details[ch] = {
            "channel": ch,
            "event_type": r["event_type"],
            "message": r["message"],
            "updated_at": r["updated_at"],
        }
    return versions, details


def wait_for_realtime(timeout=1.0):
    """Sleep briefly until a local publish occurs or timeout expires."""
    with _LOCAL_NOTIFY:
        _LOCAL_NOTIFY.wait(timeout=timeout)


def is_staff_preview():
    """True when a logged-in staff member is previewing a mentee's student portal."""
    return session.get("role") == "staff" and bool(session.get("view_student_id"))


def active_student_id():
    """Return the active student user_id (either logged-in student or staff preview)."""
    if session.get("role") == "student":
        return session.get("user_id")
    if is_staff_preview():
        return session.get("view_student_id")
    return None


def active_student_key():
    """Return the active student ID as a string key for attendance/marks/docs/leaves/events."""
    sid = active_student_id()
    return str(sid) if sid is not None else None
