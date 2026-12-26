import html as _html
import os
import re
from datetime import date, datetime
from flask import Flask, render_template, request, redirect, session, abort, flash, url_for, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

import db as app_db

app = Flask(__name__, template_folder="templates")
app.secret_key = os.environ.get("SECRET_KEY", "edutrack_secret_key")

# Initialize unified DB (Railway PostgreSQL via DATABASE_URL, or local SQLite fallback)
app_db.init_all_dbs()

from edutrack_home import bp
app.register_blueprint(bp)

# Staff must type this code on the Register page to create a staff account.
# Change it to your own secret and share it only with staff.
STAFF_CODE = os.environ.get("STAFF_CODE", "EDU-STAFF-2026")

DEFAULT_STAFF_EMAIL = "staff@edutrack.com"

STUDENT_COLUMNS = {
    "user_id": "INTEGER",
    "cgpa": "REAL",
    "pgpa": "REAL",
    "achievements": "REAL",
    "attendance": "REAL",
    "arrears": "INTEGER",
}


# ---------------------------------------------------------------- database
def get_db():
    return app_db.get_conn()


def init_db():
    app_db.init_all_dbs()


# ----------------------------------------------------------------- helpers
def verify_password(stored, entered):
    if stored.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(stored, entered)
    return stored == entered


def to_number(text, cast=float):
    text = (text or "").strip()
    if text == "":
        return None
    try:
        return cast(text)
    except ValueError:
        return None


def clean_email(text):
    """Emails are saved in lower case so login never fails because of capital letters."""
    return (text or "").strip().lower()


def clean_year(text):
    """Save the year the same way every time: I, II, III, IV or V."""
    text = (text or "").strip().upper()
    table = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V",
             "I": "I", "II": "II", "III": "III", "IV": "IV", "V": "V"}
    return table.get(text, text)


def get_staff_list(conn):
    return conn.execute(
        "SELECT id, name, email FROM users WHERE role = 'staff' ORDER BY name"
    ).fetchall()


PROFILE_SQL = """
    SELECT u.id, u.name, u.email, u.active, u.mentor_id, m.name AS mentor_name,
           s.department, s.year, s.phone, s.cgpa, s.pgpa, s.achievements,
           s.attendance, s.arrears, s.photo
    FROM users u
    LEFT JOIN users m ON m.id = u.mentor_id
    LEFT JOIN students s ON s.user_id = u.id
"""


def get_profile(conn, user_id):
    return conn.execute(
        PROFILE_SQL + " WHERE u.id = ? AND u.role = 'student'", (user_id,)
    ).fetchone()


def get_my_student(conn, user_id):
    """A staff member may only touch students whose mentor is that staff member."""
    return conn.execute(
        PROFILE_SQL + " WHERE u.id = ? AND u.role = 'student' AND u.mentor_id = ?",
        (user_id, session["user_id"]),
    ).fetchone()


def ensure_student_row(conn, user_id):
    row = conn.execute("SELECT id FROM students WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        user = conn.execute("SELECT name, email FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.execute(
            "INSERT INTO students (user_id, name, email) VALUES (?, ?, ?)",
            (user_id, user["name"], user["email"]),
        )


def year_number(text):
    text = (text or "").strip().upper()
    table = {"I": 1, "1": 1, "II": 2, "2": 2, "III": 3, "3": 3, "IV": 4, "4": 4, "V": 5, "5": 5}
    return table.get(text, 0)


def build_stats(students):
    """Numbers for the cards at the top of the staff dashboard.
    Always counts ALL of this staff member's students (not only the search result)."""
    total = len(students)
    active = sum(1 for s in students if s["active"] == 1)
    inactive = total - active
    values = [s["attendance"] for s in students if s["attendance"] is not None]
    avg_att = round(sum(values) / len(values), 1) if values else 0

    dept_counts = {}
    low = []
    for s in students:
        dept = " ".join((s["department"] or "").split()).upper() or "NOT SET"
        dept_counts[dept] = dept_counts.get(dept, 0) + 1
        if s["attendance"] is not None and s["attendance"] < 75:
            low.append(s)
    return {
        "total": total,
        "active": active,
        "inactive": inactive,
        "avg_att": avg_att,
        "dept_counts": dept_counts,
        "low": low,
    }


def build_rings(p):
    def fmt(value, digits=2, suffix=""):
        return "-" if value is None else ("%." + str(digits) + "f%s") % (value, suffix)

    cgpa, pgpa = p["cgpa"], p["pgpa"]
    ach, att, arr = p["achievements"], p["attendance"], p["arrears"]
    clamp = lambda v: 0 if v is None else max(0, min(100, v))
    return [
        {"label": "CGPA", "value": fmt(cgpa), "sub": "out of 10", "pct": clamp(cgpa * 10 if cgpa is not None else None), "color": "#1D9E75"},
        {"label": "PGPA", "value": fmt(pgpa), "sub": "out of 10", "pct": clamp(pgpa * 10 if pgpa is not None else None), "color": "#534AB7"},
        {"label": "Achievements", "value": fmt(ach, 0, "%"), "sub": "completed", "pct": clamp(ach), "color": "#BA7517"},
        {"label": "Attendance", "value": fmt(att, 0, "%"), "sub": "this semester", "pct": clamp(att), "color": "#378ADD"},
        {
            "label": "Arrears",
            "value": "-" if arr is None else str(arr),
            "sub": "none pending" if arr == 0 else ("pending" if arr else "not entered"),
            "pct": 100 if arr is not None else 0,
            "color": "#639922" if not arr else "#D85A30",
        },
    ]


DEFAULT_TIMETABLE_SLOTS = [
    (1, "Period 1", "9:00 - 9:50"),
    (2, "Period 2", "9:50 - 10:40"),
    (3, "Period 3", "10:50 - 11:40"),
    (4, "Period 4", "11:40 - 12:30"),
    (5, "Period 5", "1:30 - 2:20"),
    (6, "Period 6", "2:20 - 3:10"),
]

DEFAULT_TIMETABLE_DATA = {
    1: ("Mon", [
        ("Advanced Algorithms", "normal"), ("Machine Learning", "normal"),
        ("Cloud Computing", "normal"), ("Research Methods", "normal"),
        ("ML Lab", "lab"), ("ML Lab", "lab"),
    ]),
    2: ("Tue", [
        ("Machine Learning", "normal"), ("Data Mining", "normal"),
        ("Advanced Algorithms", "normal"), ("Cloud Computing", "normal"),
        ("Research Methods", "normal"), ("Library", "free"),
    ]),
    3: ("Wed", [
        ("Cloud Computing", "normal"), ("Advanced Algorithms", "normal"),
        ("Data Mining", "normal"), ("Machine Learning", "normal"),
        ("Cloud Lab", "lab"), ("Cloud Lab", "lab"),
    ]),
    4: ("Thu", [
        ("Research Methods", "normal"), ("Cloud Computing", "normal"),
        ("Machine Learning", "normal"), ("Data Mining", "normal"),
        ("Advanced Algorithms", "normal"), ("Mentor hour", "free"),
    ]),
    5: ("Fri", [
        ("Data Mining", "normal"), ("Research Methods", "normal"),
        ("Advanced Algorithms", "normal"), ("Machine Learning", "normal"),
        ("Project Work", "lab"), ("Project Work", "lab"),
    ]),
}


def get_timetable_data(conn, mentor_id):
    """Load mentor's custom timetable, falling back to default periods & subjects."""
    slot_map = {}
    cell_map = {}
    if mentor_id:
        for r in conn.execute(
            "SELECT period_num, label, time_range FROM timetable_slots WHERE mentor_id = ?",
            (mentor_id,),
        ).fetchall():
            slot_map[int(r["period_num"])] = (r["label"], r["time_range"])
        for r in conn.execute(
            "SELECT day_num, period_num, subject, cell_type FROM timetable WHERE mentor_id = ?",
            (mentor_id,),
        ).fetchall():
            cell_map[(int(r["day_num"]), int(r["period_num"]))] = (
                r["subject"] or "",
                r["cell_type"] or "normal",
            )

    slots = []
    for pnum, dlabel, dtime in DEFAULT_TIMETABLE_SLOTS:
        label, trange = slot_map.get(pnum, (dlabel, dtime))
        slots.append({"period_num": pnum, "label": label, "time_range": trange})

    rows = []
    for day_num in range(1, 6):
        day_name, defaults = DEFAULT_TIMETABLE_DATA[day_num]
        cells = []
        for idx in range(6):
            pnum = idx + 1
            dsubj, dtype = defaults[idx]
            subj, ctype = cell_map.get((day_num, pnum), (dsubj, dtype))
            cells.append({"period_num": pnum, "subject": subj, "cell_type": ctype})
        rows.append({"day_num": day_num, "day_name": day_name, "cells": cells})
    return slots, rows


def _student_avatar_url(conn, user_id, email, student_photo=None):
    """Return URL for student's profile picture (student upload first, then Home details photo)."""
    if student_photo:
        return url_for("student_avatar", user_id=user_id)
    if email:
        drow = conn.execute(
            "SELECT college_id, photo FROM details WHERE lower(email) = ?",
            (email.lower(),),
        ).fetchone()
        if drow and drow["photo"] and drow["college_id"]:
            return url_for("edutrack_home.photo", cid=drow["college_id"])
    return None


def render_profile(p, staff_view):
    initials = "".join(part[0] for part in p["name"].split()[:2]).upper() or "?"
    conn = get_db()
    try:
        tt_slots, tt_rows = get_timetable_data(conn, p["mentor_id"])
        avatar_url = _student_avatar_url(conn, p["id"], p["email"], p.get("photo"))
    finally:
        conn.close()
    return render_template(
        "student_profile.html",
        p=p,
        rings=build_rings(p),
        year_now=year_number(p["year"]),
        initials=initials,
        staff_view=staff_view,
        staff_preview=app_db.is_staff_preview(),
        avatar_url=avatar_url,
        timetable_slots=tt_slots,
        timetable_rows=tt_rows,
    )


def do_login(role, template, dashboard):
    error = None
    info = None
    if request.args.get("registered"):
        if role == "staff":
            info = "Registration successful! You can log in now."
        else:
            info = "Registration successful! Please wait for staff to activate your account before logging in."
    if request.method == "POST":
        email = clean_email(request.form.get("email"))
        password = request.form.get("password", "")
        conn = get_db()
        # lower(email) so old accounts saved with capital letters still work
        user = conn.execute(
            "SELECT * FROM users WHERE lower(email) = ? AND role = ?", (email, role)
        ).fetchone()
        conn.close()
        if user is None:
            error = "No %s account found with this email" % role
        elif not verify_password(user["password"], password):
            error = "Wrong password"
        elif user["active"] == 0:
            error = "Your account is not activated yet. Please ask your mentor to click Activate."
        else:
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = role
            session["email"] = email
            session["name"] = user["name"]
            return redirect(dashboard)
    return render_template(template, error=error, info=info)


def staff_required():
    return session.get("role") == "staff"


# ------------------------------------------------------------------ routes
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/student-login", methods=["GET", "POST"])
def student_login():
    return do_login("student", "student_login.html", "/student-dashboard")


@app.route("/staff-login", methods=["GET", "POST"])
def staff_login():
    return do_login("staff", "staff_login.html", "/staff-dashboard")


DEFAULT_HALL_INSTRUCTIONS = [
    "Bring this hall ticket and your college ID card to every exam.",
    "Reach the exam hall 15 minutes before the start time.",
    "Mobile phones and smart watches are strictly prohibited.",
    "Malpractice will lead to disciplinary action.",
]


def _get_preview_student(conn):
    """Return the mentee row if staff is currently previewing a valid mentee, else None."""
    if not app_db.is_staff_preview():
        return None
    vid = session.get("view_student_id")
    student = get_my_student(conn, vid)
    if student is None:
        session.pop("view_student_id", None)
        session.pop("view_student_name", None)
    return student


def _active_student_id(conn):
    """Return user_id of logged-in student or verified staff-previewed mentee."""
    if session.get("role") == "student":
        return session.get("user_id")
    preview = _get_preview_student(conn)
    return preview["id"] if preview else None


def _clear_staff_preview():
    session.pop("view_student_id", None)
    session.pop("view_student_name", None)


@app.route("/register", methods=["GET", "POST"])
def register():
    conn = get_db()
    mentors = get_staff_list(conn)
    if request.method == "POST":
        name = request.form["name"].strip()
        email = clean_email(request.form["email"])
        raw_password = request.form["password"]
        role = request.form.get("role", "student")
        mentor_id = to_number(request.form.get("mentor_id"), int)
        department = request.form.get("department", "").strip()
        year = clean_year(request.form.get("year"))
        form_data = {
            "name": name,
            "email": email,
            "role": role,
            "mentor_id": "" if mentor_id is None else str(mentor_id),
            "department": department,
            "year": year,
        }

        error = None
        valid_mentor_ids = {m["id"]: m["name"] for m in mentors}
        if role == "staff":
            active, mentor_id = 1, None
        else:
            role, active = "student", 0
            if mentor_id not in valid_mentor_ids:
                mentor_id = None

        if error is None:
            password = generate_password_hash(raw_password)
            try:
                conn.execute(
                    "INSERT INTO users (name, email, password, role, active, mentor_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (name, email, password, role, active, mentor_id),
                )
                if role == "student":
                    new_user = conn.execute(
                        "SELECT id FROM users WHERE lower(email) = ? AND role = 'student'",
                        (email,),
                    ).fetchone()
                    if new_user:
                        conn.execute(
                            "INSERT INTO students (user_id, name, email, department, year) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (new_user["id"], name, email, department, year),
                        )
                conn.commit()
                conn.close()
                mentor_label = valid_mentor_ids.get(mentor_id, "")
                rt_msg = (
                    f"New student registered: {name}" + (f" (Mentor: {mentor_label})" if mentor_label else "")
                    if role == "student"
                    else f"New staff registered: {name}"
                )
                app_db.publish_realtime("staff", "user_registered", rt_msg)
                if role == "staff":
                    return redirect("/staff-login?registered=1")
                return redirect("/student-login?registered=1")
            except app_db.IntegrityError:
                error = "This email is already registered"
        conn.close()
        return render_template("register.html", mentors=mentors, error=error, form_data=form_data)
    conn.close()
    return render_template("register.html", mentors=mentors, form_data={})


@app.route("/staff-dashboard")
def staff_dashboard():
    if not staff_required():
        return redirect("/staff-login")
    _clear_staff_preview()
    q = request.args.get("q", "").strip()
    conn = get_db()

    # all students of this staff member -> used for the cards and department chart
    all_students = conn.execute(
        PROFILE_SQL + " WHERE u.role = 'student' AND u.mentor_id = ?",
        (session["user_id"],),
    ).fetchall()
    stats = build_stats(all_students)

    # the table (filtered by search box)
    sql = PROFILE_SQL + " WHERE u.role = 'student' AND u.mentor_id = ?"
    params = [session["user_id"]]
    if q:
        sql += (
            " AND (LOWER(COALESCE(u.name,'')) LIKE LOWER(?) "
            "OR LOWER(COALESCE(u.email,'')) LIKE LOWER(?) "
            "OR LOWER(COALESCE(s.department,'')) LIKE LOWER(?))"
        )
        params += ["%" + q + "%"] * 3
    sql += " ORDER BY u.id DESC"
    students = conn.execute(sql, params).fetchall()

    me = conn.execute("SELECT name FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    unassigned_count = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role = 'student' AND mentor_id IS NULL"
    ).fetchone()[0]
    conn.close()
    return render_template(
        "staff_dashboard.html",
        students=students,
        q=q,
        me=me,
        stats=stats,
        total=stats["total"],
        active=stats["active"],
        inactive=stats["inactive"],
        avg_att=stats["avg_att"],
        dept_counts=stats["dept_counts"],
        unassigned_count=unassigned_count,
    )


@app.route("/add-mentees", methods=["GET", "POST"])
def add_mentees():
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    if request.method == "POST":
        activate_now = request.form.get("action") == "add_activate"
        single_id = to_number(request.form.get("activate_one"), int)
        added_ids = []
        if single_id is not None:
            conn.execute(
                "UPDATE users SET mentor_id = ?, active = 1 "
                "WHERE id = ? AND role = 'student' AND mentor_id IS NULL",
                (session["user_id"], single_id),
            )
            added_ids.append(single_id)
        else:
            for raw_sid in request.form.getlist("student_ids"):
                sid = to_number(raw_sid, int)
                if sid is not None:
                    if activate_now:
                        conn.execute(
                            "UPDATE users SET mentor_id = ?, active = 1 "
                            "WHERE id = ? AND role = 'student' AND mentor_id IS NULL",
                            (session["user_id"], sid),
                        )
                    else:
                        conn.execute(
                            "UPDATE users SET mentor_id = ? "
                            "WHERE id = ? AND role = 'student' AND mentor_id IS NULL",
                            (session["user_id"], sid),
                        )
                    added_ids.append(sid)
        conn.commit()
        conn.close()
        for sid in added_ids:
            app_db.publish_realtime("staff", "mentee_added", "Mentor assigned", student_id=sid)
        return redirect("/staff-dashboard")
    q = request.args.get("q", "").strip()
    rows = conn.execute(
        "SELECT u.id, u.name, u.email, u.active, s.department FROM users u "
        "LEFT JOIN students s ON s.user_id = u.id "
        "WHERE u.role = 'student' AND u.mentor_id IS NULL "
        "AND (LOWER(COALESCE(u.name,'')) LIKE LOWER(?) OR LOWER(COALESCE(u.email,'')) LIKE LOWER(?)) "
        "ORDER BY u.id DESC",
        (f"%{q}%", f"%{q}%")).fetchall()
    conn.close()
    return render_template("add_mentees.html", students=rows, q=q)

@app.route("/edit-student/<int:user_id>", methods=["GET", "POST"])
def edit_student(user_id):
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    student = get_my_student(conn, user_id)
    if student is None:
        conn.close()
        abort(404)
    if request.method == "POST":
        f = request.form
        ensure_student_row(conn, user_id)
        name = f["name"].strip()
        new_mentor = to_number(f.get("mentor_id"), int)
        if new_mentor not in [m["id"] for m in get_staff_list(conn)]:
            new_mentor = session["user_id"]
        conn.execute(
            "UPDATE users SET name = ?, mentor_id = ? WHERE id = ?",
            (name, new_mentor, user_id),
        )
        conn.execute(
            """UPDATE students SET name = ?, department = ?, year = ?, phone = ?,
               cgpa = ?, pgpa = ?, achievements = ?, attendance = ?, arrears = ?
               WHERE user_id = ?""",
            (name, f.get("department", "").strip(), clean_year(f.get("year")),
             f.get("phone", "").strip(),
             to_number(f.get("cgpa")), to_number(f.get("pgpa")),
             to_number(f.get("achievements")), to_number(f.get("attendance")),
             to_number(f.get("arrears"), int), user_id),
        )
        conn.commit()
        conn.close()
        app_db.publish_realtime("staff", "student_updated", f"Updated academic profile for {name}", student_id=user_id)
        return redirect("/staff-dashboard")
    mentors = get_staff_list(conn)
    conn.close()
    return render_template(
        "student_form.html", mode="edit", s=student, p=student,
        error=None, mentors=mentors,
        year_now=year_number(student["year"]),
        rings=build_rings(student),
        initials="".join(w[0] for w in student["name"].split()[:2]).upper() or "?",
        staff_view=True,
    )
ALLOWED_PREVIEW_TARGETS = (
    "/student-home",
    "/student-dashboard",
    "/attendance",
    "/marks",
    "/certificates",
    "/fees_feedback",
    "/teacher-feedback",
    "/leave",
    "/exam_schedule",
    "/exam_schedule#hall",
    "/events",
    "/student-placement",
    "/internships",
)


@app.route("/view-student/<int:user_id>")
def view_student(user_id):
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    student = get_my_student(conn, user_id)
    conn.close()
    if student is None:
        abort(404)
    session["view_student_id"] = user_id
    session["view_student_name"] = student["name"]
    nxt = request.args.get("next", "/student-dashboard").strip()
    if nxt not in ALLOWED_PREVIEW_TARGETS:
        nxt = "/student-dashboard"
    return redirect(nxt)


@app.route("/exit-student-view")
def exit_student_view():
    if not staff_required():
        return redirect("/staff-login")
    _clear_staff_preview()
    return redirect("/staff-dashboard")


@app.route("/toggle-student/<int:user_id>", methods=["POST"])
def toggle_student(user_id):
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    conn.execute(
        "UPDATE users SET active = 1 - active "
        "WHERE id = ? AND role = 'student' AND mentor_id = ?",
        (user_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    app_db.publish_realtime("staff", "student_toggled", "Student status updated", student_id=user_id)
    return redirect(request.referrer or "/staff-dashboard")


@app.route("/delete-student/<int:user_id>", methods=["POST"])
def delete_student(user_id):
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    if get_my_student(conn, user_id) is not None:
        conn.execute("DELETE FROM students WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        conn.close()
        app_db.publish_realtime("staff", "student_deleted", "Student removed", student_id=user_id)
        return redirect("/staff-dashboard")
    conn.close()
    return redirect("/staff-dashboard")


@app.route("/student-dashboard")
def student_dashboard():
    if session.get("role") == "student":
        conn = get_db()
        me = get_profile(conn, session["user_id"])
        conn.close()
        if me is None or me["active"] == 0:
            session.clear()
            return redirect("/student-login")
        return render_profile(me, staff_view=False)
    if app_db.is_staff_preview():
        conn = get_db()
        student = _get_preview_student(conn)
        conn.close()
        if student is None:
            return redirect("/staff-dashboard")
        return render_profile(student, staff_view=False)
    return redirect("/student-login")


@app.route("/student/upload-photo", methods=["POST"])
def student_upload_photo():
    if app_db.is_staff_preview():
        flash("Read-only preview mode — cannot change photo here.", "error")
        return redirect("/student-home")
    if session.get("role") != "student" or not session.get("user_id"):
        return redirect("/student-login")
    uid = session["user_id"]
    f = request.files.get("photo")
    if not f or not f.filename:
        flash("Please choose a photo file (JPG, PNG, or WEBP).", "error")
        return redirect("/student-home")
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        flash("Only JPG, PNG, or WEBP photos are allowed.", "error")
        return redirect("/student-home")
    data = f.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        flash("Photo is too large (max 5 MB).", "error")
        return redirect("/student-home")
    if not data:
        flash("Uploaded file is empty.", "error")
        return redirect("/student-home")

    import secrets as _secrets
    new_name = _secrets.token_hex(12) + ext
    app_db.save_stored_file("photos", new_name, data, f.mimetype)
    old_photo = None
    conn = get_db()
    try:
        ensure_student_row(conn, uid)
        old_row = conn.execute("SELECT photo FROM students WHERE user_id = ?", (uid,)).fetchone()
        old_photo = old_row["photo"] if old_row else None
        with conn:
            conn.execute("UPDATE students SET photo = ? WHERE user_id = ?", (new_name, uid))
            user = conn.execute("SELECT email FROM users WHERE id = ?", (uid,)).fetchone()
            if user and user["email"]:
                conn.execute(
                    "UPDATE details SET photo = ? WHERE lower(email) = ?",
                    (new_name, user["email"].lower()),
                )
    finally:
        conn.close()
    if old_photo and old_photo != new_name:
        app_db.delete_stored_file("photos", old_photo)
    app_db.publish_realtime("staff", "profile_photo", "Student updated profile picture", student_id=uid)
    flash("Profile picture updated!", "success")
    return redirect("/student-home")


@app.route("/student-avatar/<int:user_id>")
def student_avatar(user_id):
    role = session.get("role")
    conn = get_db()
    try:
        allowed = (role == "student" and session.get("user_id") == user_id)
        if not allowed and role == "staff":
            allowed = get_my_student(conn, user_id) is not None
        if not allowed:
            abort(403)
        srow = conn.execute("SELECT photo FROM students WHERE user_id = ?", (user_id,)).fetchone()
        fname = srow["photo"] if srow and srow["photo"] else None
        if not fname:
            urow = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
            if urow and urow["email"]:
                drow = conn.execute(
                    "SELECT photo FROM details WHERE lower(email) = ?",
                    (urow["email"].lower(),),
                ).fetchone()
                fname = drow["photo"] if drow and drow["photo"] else None
    finally:
        conn.close()
    if not fname:
        abort(404)
    resp = app_db.send_stored_file(
        "photos",
        fname,
        legacy_dirs=(os.path.join(app.instance_path, "photos"),),
    )
    if resp is None:
        abort(404)
    return resp


@app.route("/edit-profile", methods=["GET", "POST"])
def edit_profile():
    if session.get("role") != "student":
        return redirect("/student-login")
    conn = get_db()
    me = get_profile(conn, session["user_id"])
    if request.method == "POST":
        f = request.form
        ensure_student_row(conn, session["user_id"])
        conn.execute(
            "UPDATE students SET department = ?, year = ?, phone = ? WHERE user_id = ?",
            (f.get("department", "").strip(), clean_year(f.get("year")),
             f.get("phone", "").strip(), session["user_id"]),
        )
        conn.commit()
        conn.close()
        app_db.publish_realtime("staff", "profile_updated", "Student updated profile", student_id=session["user_id"])
        return redirect("/student-dashboard")
    conn.close()
    return render_template("student_form.html", mode="self", s=me, p=me, error=None, mentors=[])

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/attendance")
def attendance():
    present = 18
    total = 20
    percent = present * 100 // total
    return f"""
    <body style="margin:0;font-family:Arial;background:#e9eef5">
    <h2 style="background:#0b1040;color:white;padding:16px;margin:0">EduTrack - Attendance</h2>
    <div style="background:white;margin:20px;padding:20px;border-radius:12px">
    <h1>{percent}%</h1>
    <p>{present} / {total} days present</p>
    <a href="/student-dashboard">Back to Dashboard</a>
    </div>
    </body>
    """
from attendance import setup, attendance_page
setup(app)
app.view_functions["attendance"] = attendance_page
import staff_records
staff_records.setup(app)
import staff_more
staff_more.setup(app)
def exam_db():
    return app_db.get_conn()


def get_exam_student_context(conn, user_id):
    profile = get_profile(conn, user_id)
    email = (profile["email"] if profile else session.get("email") or "").lower()
    details = None
    if email:
        details = conn.execute(
            "SELECT * FROM details WHERE lower(email) = ?", (email,)
        ).fetchone()
    ht = conn.execute(
        "SELECT * FROM hall_tickets WHERE user_id = ?", (user_id,)
    ).fetchone()
    default_reg_no = (
        (details["reg_no"] if details and details["reg_no"] else None)
        or (details["college_id"] if details and details["college_id"] else None)
        or f"STU-{user_id}"
    )
    reg_no = (ht["reg_no"].strip() if ht and ht["reg_no"] else "") or default_reg_no
    name = (profile["name"] if profile else None) or session.get("name") or "Student"
    dept = (
        (profile["department"] if profile and profile["department"] else None)
        or (details["department"] if details and details["department"] else None)
        or "Not set"
    )
    year = (profile["year"] if profile and profile["year"] else None) or "Not set"
    college_name = (ht["college_name"].strip() if ht and ht["college_name"] else "") or "YOUR COLLEGE NAME"
    exam_title = (ht["exam_title"].strip() if ht and ht["exam_title"] else "") or "Semester Examination"
    hall = (ht["hall"].strip() if ht and ht["hall"] else "") or "To be assigned"
    seat = (ht["seat"].strip() if ht and ht["seat"] else "") or reg_no
    raw_instr = (ht["instructions"].strip() if ht and ht["instructions"] else "")
    instructions = [line.strip() for line in raw_instr.splitlines() if line.strip()] or DEFAULT_HALL_INSTRUCTIONS
    photo_url = _student_avatar_url(conn, user_id, email, profile.get("photo") if profile else None)
    return {
        "name": name,
        "reg_no": reg_no,
        "dept": dept,
        "year": year,
        "college_name": college_name,
        "exam": exam_title,
        "hall": hall,
        "seat": seat,
        "instructions": instructions,
        "photo_url": photo_url,
    }


@app.route('/exam_schedule')
def exam_schedule():
    conn = exam_db()
    uid = _active_student_id(conn)
    if not uid:
        conn.close()
        return redirect("/staff-dashboard" if staff_required() else "/student-login")
    student = get_exam_student_context(conn, uid)
    rows = conn.execute("SELECT * FROM exams ORDER BY exam_date").fetchall()
    req = conn.execute(
        "SELECT * FROM hall_requests WHERE user_id = ? OR reg_no = ? ORDER BY id DESC LIMIT 1",
        (uid, student["reg_no"]),
    ).fetchone()
    conn.close()

    today = date.today()
    upcoming, past = [], []
    for r in rows:
        e = dict(r)
        d = datetime.strptime(e["exam_date"], "%Y-%m-%d").date()
        e["date"] = e["exam_date"]
        e["day"] = d.strftime("%A")
        if d < today:
            e["status"] = "Completed"
            past.append(e)
        else:
            e["status"] = "Upcoming"
            upcoming.append(e)

    ht_status = req["status"] if req else "None"
    ht_reason = req["reason"] if req else ""
    return render_template('exam_schedule.html', student=student,
                           upcoming=upcoming, past=past,
                           ht_status=ht_status, ht_reason=ht_reason,
                           staff_preview=app_db.is_staff_preview())


@app.route('/hall_ticket/request', methods=['POST'])
def request_hall_ticket():
    if app_db.is_staff_preview():
        return redirect('/exam_schedule#hall')
    if session.get("role") != "student":
        return redirect("/student-login")
    uid = session["user_id"]
    conn = exam_db()
    student = get_exam_student_context(conn, uid)
    last = conn.execute(
        "SELECT * FROM hall_requests WHERE user_id = ? OR reg_no = ? ORDER BY id DESC LIMIT 1",
        (uid, student["reg_no"]),
    ).fetchone()
    if not last or last["status"] == "Rejected":
        conn.execute(
            "INSERT INTO hall_requests (user_id, reg_no, student_name, status, reason, requested_at) "
            "VALUES (?,?,?,?,?,?)",
            (uid, student["reg_no"], student["name"], "Pending", "",
             datetime.now().strftime("%d-%m-%Y %H:%M")),
        )
        conn.commit()
        conn.close()
        app_db.publish_realtime(
            "staff",
            "hall_ticket_requested",
            f"Hall ticket requested by {student['name']}",
            student_id=uid,
        )
    else:
        conn.close()
    return redirect('/exam_schedule#hall')


def _staff_exams_redirect():
    sid = request.args.get("student_id", "").strip()
    if sid.isdigit():
        return redirect(f"/staff_exams?student_id={sid}")
    return redirect("/staff_exams")


@app.route('/staff_exams')
def staff_exams():
    if not staff_required():
        return redirect('/staff-login')
    raw_sid = request.args.get("student_id", "").strip()
    selected_student_id = int(raw_sid) if raw_sid.isdigit() else None
    conn = exam_db()
    back_url = "/staff-dashboard"
    if selected_student_id is not None and get_my_student(conn, selected_student_id) is not None:
        back_url = f"/edit-student/{selected_student_id}"
    else:
        selected_student_id = None
    exams = conn.execute("SELECT * FROM exams ORDER BY exam_date").fetchall()
    hall_reqs = conn.execute("SELECT * FROM hall_requests ORDER BY id DESC").fetchall()
    mentee_rows = conn.execute(
        PROFILE_SQL + " WHERE u.role = 'student' AND u.mentor_id = ? ORDER BY u.name",
        (session["user_id"],),
    ).fetchall()
    mentees = []
    for m in mentee_rows:
        ctx = get_exam_student_context(conn, m["id"])
        req = conn.execute(
            "SELECT status FROM hall_requests WHERE user_id = ? OR reg_no = ? ORDER BY id DESC LIMIT 1",
            (m["id"], ctx["reg_no"]),
        ).fetchone()
        mentees.append({
            "id": m["id"],
            "name": m["name"],
            "email": m["email"],
            "reg_no": ctx["reg_no"],
            "hall": ctx["hall"],
            "seat": ctx["seat"],
            "ht_status": req["status"] if req else "None",
        })
    conn.close()
    return render_template(
        'staff_exams.html',
        exams=exams,
        hall_reqs=hall_reqs,
        mentees=mentees,
        selected_student_id=selected_student_id,
        back_url=back_url,
    )


@app.route('/staff_exams/add', methods=['POST'])
def add_exam():
    if not staff_required():
        return redirect('/staff-login')
    f = request.form
    conn = exam_db()
    conn.execute(
        "INSERT INTO exams (code, subject, exam_date, session, time) VALUES (?,?,?,?,?)",
        (f['code'].strip(), f['subject'].strip(), f['exam_date'], f['session'], f['time'].strip()),
    )
    conn.commit()
    conn.close()
    flash("Exam added successfully.", "success")
    app_db.publish_realtime("global", "exam_added", f"Exam scheduled: {f['subject'].strip()}")
    return _staff_exams_redirect()


@app.route('/staff_exams/edit/<int:exam_id>', methods=['POST'])
def edit_exam(exam_id):
    if not staff_required():
        return redirect('/staff-login')
    f = request.form
    conn = exam_db()
    conn.execute(
        "UPDATE exams SET code=?, subject=?, exam_date=?, session=?, time=? WHERE id=?",
        (f['code'].strip(), f['subject'].strip(), f['exam_date'], f['session'], f['time'].strip(), exam_id),
    )
    conn.commit()
    conn.close()
    flash("Exam updated successfully.", "success")
    app_db.publish_realtime("global", "exam_updated", f"Exam updated: {f['subject'].strip()}")
    return _staff_exams_redirect()


@app.route('/staff_exams/delete/<int:exam_id>', methods=['POST'])
def delete_exam(exam_id):
    if not staff_required():
        return redirect('/staff-login')
    conn = exam_db()
    conn.execute("DELETE FROM exams WHERE id=?", (exam_id,))
    conn.commit()
    conn.close()
    flash("Exam deleted.", "success")
    app_db.publish_realtime("global", "exam_deleted", "Exam schedule updated")
    return _staff_exams_redirect()


@app.route('/staff_exams/hall/<int:req_id>/<action>', methods=['POST'])
def hall_action(req_id, action):
    if not staff_required():
        return redirect('/staff-login')
    conn = exam_db()
    row = conn.execute("SELECT user_id, student_name FROM hall_requests WHERE id=?", (req_id,)).fetchone()
    if action == 'approve':
        conn.execute("UPDATE hall_requests SET status='Approved', reason='' WHERE id=?", (req_id,))
    elif action == 'reject':
        reason = request.form.get('reason', '').strip() or 'Not approved by mentor'
        conn.execute("UPDATE hall_requests SET status='Rejected', reason=? WHERE id=?", (reason, req_id))
    conn.commit()
    conn.close()
    app_db.publish_realtime(
        "staff",
        "hall_ticket_decided",
        f"Hall ticket {action}d",
        student_id=row["user_id"] if row and row["user_id"] else None,
    )
    return _staff_exams_redirect()


@app.route('/staff-hall-ticket/<int:user_id>', methods=['GET', 'POST'])
def staff_hall_ticket(user_id):
    if not staff_required():
        return redirect('/staff-login')
    conn = exam_db()
    student = get_my_student(conn, user_id)
    if student is None:
        conn.close()
        abort(404)

    if request.method == 'POST':
        f = request.form
        college_name = f.get('college_name', '').strip()[:150]
        exam_title = f.get('exam_title', '').strip()[:150]
        reg_no = f.get('reg_no', '').strip()[:60]
        hall = f.get('hall', '').strip()[:100]
        seat = f.get('seat', '').strip()[:60]
        instructions = f.get('instructions', '').strip()[:1500]
        ht_status = f.get('ht_status', 'None')
        if ht_status not in ('None', 'Pending', 'Approved', 'Rejected'):
            ht_status = 'None'
        ht_reason = f.get('ht_reason', '').strip()[:250] if ht_status == 'Rejected' else ''
        now_str = datetime.now().strftime("%d-%m-%Y %H:%M")

        with conn:
            conn.execute(
                "INSERT INTO hall_tickets (user_id, college_name, exam_title, reg_no, hall, seat, instructions, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (user_id) DO UPDATE SET "
                "college_name=EXCLUDED.college_name, exam_title=EXCLUDED.exam_title, "
                "reg_no=EXCLUDED.reg_no, hall=EXCLUDED.hall, seat=EXCLUDED.seat, "
                "instructions=EXCLUDED.instructions, updated_at=EXCLUDED.updated_at",
                (user_id, college_name, exam_title, reg_no, hall, seat, instructions, now_str),
            )
            eff_reg = reg_no or get_exam_student_context(conn, user_id)["reg_no"]
            existing_req = conn.execute(
                "SELECT id FROM hall_requests WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            if ht_status == 'None':
                if existing_req:
                    conn.execute("DELETE FROM hall_requests WHERE user_id = ?", (user_id,))
            elif existing_req:
                conn.execute(
                    "UPDATE hall_requests SET reg_no=?, student_name=?, status=?, reason=? WHERE id=?",
                    (eff_reg, student["name"], ht_status, ht_reason, existing_req["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO hall_requests (user_id, reg_no, student_name, status, reason, requested_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, eff_reg, student["name"], ht_status, ht_reason, now_str),
                )
        conn.close()
        app_db.publish_realtime(
            "staff",
            "hall_ticket_updated",
            f"Hall ticket updated for {student['name']}",
            student_id=user_id,
        )
        return redirect(f"/staff-hall-ticket/{user_id}?saved=1")

    ht_row = conn.execute("SELECT * FROM hall_tickets WHERE user_id = ?", (user_id,)).fetchone()
    ht_view = get_exam_student_context(conn, user_id)
    req = conn.execute(
        "SELECT * FROM hall_requests WHERE user_id = ? OR reg_no = ? ORDER BY id DESC LIMIT 1",
        (user_id, ht_view["reg_no"]),
    ).fetchone()
    today_iso = date.today().isoformat()
    upcoming = conn.execute(
        "SELECT * FROM exams WHERE exam_date >= ? ORDER BY exam_date", (today_iso,)
    ).fetchall()
    conn.close()

    ht_form = {
        "college_name": ht_row["college_name"] if ht_row else "",
        "exam_title": ht_row["exam_title"] if ht_row else "",
        "reg_no": ht_row["reg_no"] if ht_row and ht_row["reg_no"] else ht_view["reg_no"],
        "hall": ht_row["hall"] if ht_row else "",
        "seat": ht_row["seat"] if ht_row else "",
        "instructions": ht_row["instructions"] if ht_row else "",
    }
    return render_template(
        "staff_hall_ticket.html",
        student=student,
        ht=ht_form,
        ht_view=ht_view,
        ht_status=req["status"] if req else "None",
        ht_reason=req["reason"] if req else "",
        upcoming=upcoming,
        saved=request.args.get("saved"),
    )
import re

NAV_ITEMS = [
    ("Home", "🏠", "/student-home"),
    ("Dashboard", "📊", "/student-dashboard"),
    ("Attendance", "📅", "/attendance"),
    ("Marks", "🎓", "/marks"),
    ("Certificates", "🏆", "/certificates"),
    ("Fees", "💰", "/fees_feedback"),
    ("Leave", "📝", "/leave"),
    ("Exams", "📋", "/exam_schedule"),
    ("Hall Ticket", "🎫", "/exam_schedule#hall"),
    ("Events", "🎉", "/events"),
]
NAV_HREFS = {}

NAV_CSS = """<style>
nav{flex:0 0 112px !important;width:112px;background:#6d46a8 !important;padding-top:14px !important;text-align:center}
nav .brand{color:#fff;font-size:12px;font-weight:700;letter-spacing:2px;padding:6px 4px 14px}
nav a{display:flex !important;flex-direction:column;align-items:center;gap:4px;padding:12px 4px !important;color:#fff !important;text-decoration:none;font-size:11px !important;font-weight:normal}
nav a span{font-size:22px !important;line-height:1}
nav a:hover{background:rgba(255,255,255,.15)}
nav a.on{background:#fbc531 !important;color:#1f2937 !important;font-weight:bold}
</style>"""

@app.after_request
def unify_sidebar(resp):
    # Superseded by canonical server-side sidebar_fix.setup(app)
    return resp
STUDENT_PORTAL_PATHS = (
    "/student-home",
    "/student-dashboard",
    "/attendance",
    "/marks",
    "/certificates",
    "/fees_feedback",
    "/teacher-feedback",
    "/leave",
    "/exam_schedule",
    "/events",
    "/student-placement",
    "/internships",
)


@app.after_request
def add_staff_preview_banner(response):
    """Show a clean slim bar when staff is viewing a mentee's full Student Login portal."""
    if (
        app_db.is_staff_preview()
        and response.status_code == 200
        and response.mimetype == 'text/html'
        and not response.direct_passthrough
        and request.headers.get("X-Requested-With") != "edutrack-live"
        and request.path in STUDENT_PORTAL_PATHS
    ):
        vid = session.get("view_student_id")
        vname = _html.escape(session.get("view_student_name") or "Student")
        banner = (
            '<style>body{padding-bottom:48px !important}#edutrack-live-pill{bottom:54px !important}</style>'
            '<div id="staff-preview-bar" style="position:fixed;bottom:0;left:0;right:0;z-index:9998;'
            'background:#fbc531;color:#1f2937;padding:8px 18px;font:600 13px/1.3 system-ui,-apple-system,sans-serif;'
            'display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;'
            'box-shadow:0 -2px 8px rgba(0,0,0,.16)">'
            f'<span>&#128065; Viewing as Student: <b>{vname}</b> (Read-only preview &mdash; exact Student Login view)</span>'
            '<span style="display:flex;gap:8px;align-items:center">'
            f'<a href="/edit-student/{vid}" style="background:#1a1f6b;color:#fff;padding:5px 12px;border-radius:6px;text-decoration:none;font-size:12px">Edit Student</a>'
            '<a href="/exit-student-view" style="background:#fff;color:#1f2937;border:1px solid #9ca3af;padding:5px 12px;border-radius:6px;text-decoration:none;font-size:12px">&larr; Back to Staff Dashboard</a>'
            '</span></div>'
        )
        html = response.get_data(as_text=True)
        if 'id="staff-preview-bar"' not in html:
            if '</body>' in html:
                html = html.replace('</body>', banner + '</body>', 1)
            else:
                html = html + banner
            response.set_data(html)
    return response
import sidebar_fix
sidebar_fix.setup(app)

@app.route('/fees_feedback', methods=['GET', 'POST'])
def fees_feedback():
    conn = get_db()
    uid = _active_student_id(conn)
    if not uid:
        conn.close()
        return redirect("/staff-dashboard" if staff_required() else "/student-login")
    tab = request.args.get('tab', 'summary')
    if tab == 'feedback':
        conn.close()
        return redirect('/teacher-feedback')
    if tab not in ('summary', 'history'):
        tab = 'summary'

    if request.method == 'POST':
        if app_db.is_staff_preview():
            conn.close()
            flash("Read-only preview mode. Use Staff Edit -> Fees to modify fees.", "error")
            return redirect(url_for('fees_feedback', tab=tab))
        action = request.form.get('action')

        if action == 'pay':
            fee_id = to_number(request.form.get('fee_id'), int)
            fee_row = conn.execute(
                "SELECT id, name, total, paid FROM student_fees WHERE id = ? AND student_id = ?",
                (fee_id, uid),
            ).fetchone() if fee_id is not None else None
            if fee_row and fee_row["paid"] < fee_row["total"]:
                paid_amount = fee_row["total"] - fee_row["paid"]
                receipt = "RCP" + datetime.now().strftime("%y%m%d%H%M%S")
                paid_date = datetime.now().strftime("%d %b %Y")
                with conn:
                    conn.execute(
                        "UPDATE student_fees SET paid = total WHERE id = ? AND student_id = ?",
                        (fee_id, uid),
                    )
                    conn.execute(
                        "INSERT INTO fee_payments (student_id, fee_id, receipt, paid_date, fee_name, amount, mode) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (uid, fee_id, receipt, paid_date, fee_row["name"], paid_amount, "Online"),
                    )
                conn.close()
                app_db.publish_realtime(
                    "staff",
                    "fee_paid",
                    f"{fee_row['name']} paid (Receipt {receipt})",
                    student_id=uid,
                )
                flash(f"{fee_row['name']} payment successful (Receipt {receipt})", "success")
                return redirect(url_for('fees_feedback', tab='summary'))
            conn.close()
            flash("Fee item is already paid or not found", "error")
            return redirect(url_for('fees_feedback', tab='summary'))

        if action == 'feedback':
            teacher_id = to_number(request.form.get('teacher_id'), int)
            rating = to_number(request.form.get('rating'), int)
            comment = (request.form.get('comment') or '').strip()[:300]
            if teacher_id is not None and rating is not None and 1 <= rating <= 5:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                with conn:
                    conn.execute(
                        "INSERT INTO teacher_feedback (student_id, teacher_id, rating, comment, submitted_at) "
                        "VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT (student_id, teacher_id) DO UPDATE SET "
                        "rating = EXCLUDED.rating, comment = EXCLUDED.comment, submitted_at = EXCLUDED.submitted_at",
                        (uid, teacher_id, rating, comment, now_str),
                    )
                conn.close()
                app_db.publish_realtime("staff", "feedback_submitted", "Teacher feedback submitted", student_id=uid)
                flash("Feedback submitted. Thank you!", "success")
            else:
                conn.close()
                flash("Please choose a valid rating (1-5)", "error")
            return redirect(url_for('fees_feedback', tab='feedback'))

    fees_rows = conn.execute(
        "SELECT id, name, total, paid, due_date FROM student_fees WHERE student_id = ? ORDER BY id",
        (uid,),
    ).fetchall()
    fees = [
        {"id": r["id"], "name": r["name"], "total": int(r["total"]), "paid": int(r["paid"]), "due": r["due_date"] or "-"}
        for r in fees_rows
    ]
    pay_rows = conn.execute(
        "SELECT receipt, paid_date, fee_name, amount, mode FROM fee_payments WHERE student_id = ? ORDER BY id DESC",
        (uid,),
    ).fetchall()
    payments = [
        {"receipt": r["receipt"], "date": r["paid_date"], "fee": r["fee_name"], "amount": int(r["amount"]), "mode": r["mode"]}
        for r in pay_rows
    ]
    teachers = [dict(r) for r in conn.execute("SELECT id, name, subject FROM teachers ORDER BY id").fetchall()]
    done = {
        int(r["teacher_id"])
        for r in conn.execute("SELECT teacher_id FROM teacher_feedback WHERE student_id = ?", (uid,)).fetchall()
    }
    conn.close()

    total = sum(f["total"] for f in fees)
    paid = sum(f["paid"] for f in fees)
    return render_template('fees_feedback.html', fees=fees, payments=payments,
                           teachers=teachers, done=done,
                           total=total, paid=paid, balance=total - paid, tab=tab)


@app.after_request
def add_fees_link(resp):
    # Superseded by canonical server-side sidebar_fix.setup(app)
    return resp


@app.route('/teacher-feedback', methods=['GET', 'POST'])
def teacher_feedback_page():
    conn = get_db()
    uid = _active_student_id(conn)
    if not uid:
        conn.close()
        return redirect("/staff-dashboard" if staff_required() else "/student-login")

    profile = get_profile(conn, uid)
    mentor_id = profile["mentor_id"] if profile else None

    if request.method == 'POST':
        if app_db.is_staff_preview():
            conn.close()
            flash("Read-only preview mode — cannot submit feedback while previewing.", "error")
            return redirect('/teacher-feedback')
        target_kind = (request.form.get('target_kind') or 'staff').strip()
        rating = to_number(request.form.get('rating'), int)
        comment = (request.form.get('comment') or '').strip()[:300]
        if rating is None or not (1 <= rating <= 5):
            conn.close()
            flash("Please choose a valid rating (1-5).", "error")
            return redirect('/teacher-feedback')

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if target_kind == 'teacher':
            tid = to_number(request.form.get('teacher_id'), int)
            trow = conn.execute(
                "SELECT id, name, subject, staff_user_id, mentor_id FROM teachers WHERE id = ?",
                (tid,),
            ).fetchone() if tid is not None else None
            if not trow:
                conn.close()
                flash("Selected teacher was not found.", "error")
                return redirect('/teacher-feedback')
            key_id = -int(trow["id"])  # negative so it never collides with users.id
            owner_staff_id = trow["staff_user_id"] or trow["mentor_id"] or mentor_id
            label = f"{trow['name']} ({trow['subject']})"
            with conn:
                conn.execute(
                    "INSERT INTO teacher_feedback (student_id, teacher_id, staff_id, teacher_label, rating, comment, submitted_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (student_id, teacher_id) DO UPDATE SET "
                    "staff_id = EXCLUDED.staff_id, teacher_label = EXCLUDED.teacher_label, "
                    "rating = EXCLUDED.rating, comment = EXCLUDED.comment, submitted_at = EXCLUDED.submitted_at",
                    (uid, key_id, owner_staff_id, label, rating, comment, now_str),
                )
            conn.close()
            app_db.publish_realtime("staff", "feedback_submitted", "New feedback submitted")
            flash(f"Feedback submitted for {label}. Thank you!", "success")
            return redirect('/teacher-feedback')

        staff_id = to_number(request.form.get('staff_id'), int)
        valid_staff = conn.execute(
            "SELECT id, name FROM users WHERE id = ? AND role = 'staff'", (staff_id,)
        ).fetchone() if staff_id is not None else None
        if not valid_staff:
            conn.close()
            flash("Please choose a valid staff member.", "error")
            return redirect('/teacher-feedback')
        with conn:
            conn.execute(
                "INSERT INTO teacher_feedback (student_id, teacher_id, staff_id, teacher_label, rating, comment, submitted_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (student_id, teacher_id) DO UPDATE SET "
                "staff_id = EXCLUDED.staff_id, teacher_label = EXCLUDED.teacher_label, "
                "rating = EXCLUDED.rating, comment = EXCLUDED.comment, submitted_at = EXCLUDED.submitted_at",
                (uid, staff_id, staff_id, "", rating, comment, now_str),
            )
        conn.close()
        app_db.publish_realtime("staff", "feedback_submitted", "New feedback submitted")
        flash(f"Feedback submitted privately to {valid_staff['name']}. Thank you!", "success")
        return redirect('/teacher-feedback')

    raw_staff = conn.execute(
        "SELECT id, name, email FROM users WHERE role = 'staff' ORDER BY name"
    ).fetchall()
    staff_list = sorted(
        [dict(s) for s in raw_staff],
        key=lambda s: (0 if mentor_id and s["id"] == mentor_id else 1, (s["name"] or "").lower()),
    )
    raw_teachers = conn.execute(
        "SELECT id, name, subject, staff_user_id, mentor_id FROM teachers ORDER BY id"
    ).fetchall()
    subject_teachers = [dict(t) for t in raw_teachers]

    done_rows = conn.execute(
        "SELECT staff_id, teacher_id FROM teacher_feedback WHERE student_id = ?", (uid,)
    ).fetchall()
    staff_ids = {s["id"] for s in staff_list}
    teacher_neg_ids = {-int(t["id"]) for t in subject_teachers}

    done_staff = set()
    done_teachers = set()
    for r in done_rows:
        tid = int(r["teacher_id"])
        if tid < 0 and tid in teacher_neg_ids:
            done_teachers.add(-tid)
        else:
            sid = int(r["staff_id"] if r["staff_id"] is not None else tid)
            if sid in staff_ids:
                done_staff.add(sid)

    conn.close()
    total_count = len(staff_list) + len(subject_teachers)
    done_count = len(done_staff) + len(done_teachers)
    return render_template(
        "teacher_feedback.html",
        staff_list=staff_list,
        subject_teachers=subject_teachers,
        mentor_id=mentor_id,
        done_staff=done_staff,
        done_teachers=done_teachers,
        total_staff=total_count,
        done_count=done_count,
        staff_preview=app_db.is_staff_preview(),
    )


@app.route('/staff-feedback', methods=['GET', 'POST'])
def staff_feedback_page():
    if not staff_required():
        return redirect('/staff-login')
    me_id = session["user_id"]
    conn = get_db()

    if request.method == 'POST':
        action = request.form.get('action', '')
        if action == 'add_teacher':
            tname = (request.form.get('name') or '').strip()[:80]
            tsubj = (request.form.get('subject') or '').strip()[:80]
            linked = to_number(request.form.get('staff_user_id'), int)
            valid_staff = {
                r["id"] for r in conn.execute("SELECT id FROM users WHERE role = 'staff'").fetchall()
            }
            if linked not in valid_staff:
                linked = None
            if tname and tsubj:
                with conn:
                    conn.execute(
                        "INSERT INTO teachers (name, subject, staff_user_id, mentor_id) VALUES (?, ?, ?, ?)",
                        (tname, tsubj, linked, me_id),
                    )
                conn.close()
                flash(f"Added {tname} ({tsubj}) to student feedback list.", "success")
            else:
                conn.close()
                flash("Please enter both teacher name and subject.", "error")
            return redirect('/staff-feedback')
        if action == 'delete_teacher':
            tid = to_number(request.form.get('teacher_id'), int)
            if tid is not None:
                with conn:
                    conn.execute("DELETE FROM teachers WHERE id = ?", (tid,))
            conn.close()
            flash("Teacher removed from feedback list.", "success")
            return redirect('/staff-feedback')

    me = conn.execute("SELECT name FROM users WHERE id = ?", (me_id,)).fetchone()
    rows = conn.execute(
        "SELECT tf.teacher_id, tf.teacher_label, tf.rating, tf.comment, tf.submitted_at, "
        "COALESCE(u.name, 'Student') AS student_name "
        "FROM teacher_feedback tf "
        "LEFT JOIN users u ON u.id = tf.student_id "
        "WHERE tf.staff_id = ? "
        "ORDER BY tf.id DESC",
        (me_id,),
    ).fetchall()
    # Also allow mentor to see feedback for unlinked default teachers (staff_id IS NULL)
    unlinked_rows = conn.execute(
        "SELECT tf.teacher_id, tf.teacher_label, tf.rating, tf.comment, tf.submitted_at, "
        "COALESCE(u.name, 'Student') AS student_name "
        "FROM teacher_feedback tf "
        "LEFT JOIN users u ON u.id = tf.student_id "
        "WHERE tf.staff_id IS NULL AND tf.teacher_id < 0 "
        "ORDER BY tf.id DESC",
    ).fetchall()
    all_staff = [
        dict(r) for r in conn.execute(
            "SELECT id, name, email FROM users WHERE role = 'staff' ORDER BY name"
        ).fetchall()
    ]
    staff_name_map = {s["id"]: s["name"] for s in all_staff}
    teachers = []
    for t in conn.execute(
        "SELECT id, name, subject, staff_user_id, mentor_id FROM teachers ORDER BY id"
    ).fetchall():
        d = dict(t)
        d["linked_name"] = staff_name_map.get(d["staff_user_id"], "")
        teachers.append(d)
    conn.close()

    direct_items = [dict(r) for r in rows if int(r["teacher_id"]) > 0]
    subject_items = [dict(r) for r in rows if int(r["teacher_id"]) < 0] + [dict(r) for r in unlinked_rows]
    all_items = direct_items + subject_items
    total = len(direct_items)
    avg_rating = round(sum(i["rating"] for i in direct_items) / total, 1) if total else 0
    return render_template(
        "staff_feedback.html",
        staff_name=me["name"] if me else (session.get("name") or "Staff"),
        items=direct_items,
        subject_items=subject_items,
        teachers=teachers,
        all_staff=all_staff,
        total=total,
        subject_total=len(subject_items),
        avg_rating=avg_rating,
    )


@app.route('/staff-timetable', methods=['GET', 'POST'])
def staff_timetable():
    if not staff_required():
        return redirect('/staff-login')
    me_id = session["user_id"]
    raw_sid = request.args.get("student_id", "").strip()
    conn = get_db()
    back_url = "/staff-dashboard"
    if raw_sid.isdigit() and get_my_student(conn, int(raw_sid)) is not None:
        back_url = f"/edit-student/{raw_sid}"

    if request.method == 'POST':
        f = request.form
        with conn:
            for pnum, dlabel, dtime in DEFAULT_TIMETABLE_SLOTS:
                trange = (f.get(f"time_{pnum}") or dtime).strip()[:40]
                conn.execute(
                    "INSERT INTO timetable_slots (mentor_id, period_num, label, time_range) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (mentor_id, period_num) DO UPDATE SET "
                    "label = EXCLUDED.label, time_range = EXCLUDED.time_range",
                    (me_id, pnum, dlabel, trange),
                )
            for day_num in range(1, 6):
                for pnum in range(1, 7):
                    subj = (f.get(f"subj_{day_num}_{pnum}") or "").strip()[:80]
                    ctype = (f.get(f"type_{day_num}_{pnum}") or "normal").strip()
                    if ctype not in ("normal", "lab", "free"):
                        ctype = "normal"
                    conn.execute(
                        "INSERT INTO timetable (mentor_id, day_num, period_num, subject, cell_type) "
                        "VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT (mentor_id, day_num, period_num) DO UPDATE SET "
                        "subject = EXCLUDED.subject, cell_type = EXCLUDED.cell_type",
                        (me_id, day_num, pnum, subj, ctype),
                    )
        conn.close()
        app_db.publish_realtime("global", "timetable_updated", "Class time table updated")
        target = f"/staff-timetable?saved=1" + (f"&student_id={raw_sid}" if raw_sid.isdigit() else "")
        return redirect(target)

    slots, rows = get_timetable_data(conn, me_id)
    conn.close()
    return render_template(
        "staff_timetable.html",
        slots=slots,
        rows=rows,
        back_url=back_url,
        saved=request.args.get("saved"),
    )


@app.route('/staff-fees')
def staff_fees_overview():
    if not staff_required():
        return redirect('/staff-login')
    conn = get_db()
    rows = conn.execute(
        """SELECT u.id, u.name, u.email, s.department,
                  COALESCE(SUM(sf.total), 0) AS total_fee,
                  COALESCE(SUM(sf.paid), 0) AS paid_fee
           FROM users u
           LEFT JOIN students s ON s.user_id = u.id
           LEFT JOIN student_fees sf ON sf.student_id = u.id
           WHERE u.role = 'student' AND u.mentor_id = ?
           GROUP BY u.id, u.name, u.email, s.department
           ORDER BY u.name""",
        (session["user_id"],),
    ).fetchall()
    conn.close()

    tr = ""
    for r in rows:
        tot, paid = int(r["total_fee"] or 0), int(r["paid_fee"] or 0)
        bal = tot - paid
        tr += (
            f"<tr><td>{_html.escape(r['name'])}</td><td>{_html.escape(r['email'])}</td>"
            f"<td>{_html.escape(r['department'] or '-')}</td>"
            f"<td>₹{tot}</td><td>₹{paid}</td><td>₹{bal}</td>"
            f"<td><a href='/staff-fees/{r['id']}' style='background:#1d5fd6;color:#fff;padding:6px 14px;border-radius:8px;text-decoration:none'>Manage</a></td></tr>"
        )
    if not tr:
        tr = "<tr><td colspan='7'>No students assigned yet.</td></tr>"
    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Student Fees - EduTrack</title>
<style>
 body{{margin:0;font-family:"Segoe UI",sans-serif;background:#eef1f8}}
 header{{background:#14245c;color:#fff;padding:16px 32px;display:flex;justify-content:space-between;align-items:center}}
 header a{{background:#fff;color:#14245c;padding:6px 18px;border-radius:8px;text-decoration:none}}
 .box{{background:#fff;padding:20px;border-radius:14px;margin:24px;overflow-x:auto}}
 table{{width:100%;border-collapse:collapse;text-align:left}}
 th,td{{padding:12px;border-bottom:1px solid #dde}}
</style></head><body>
<header><b>EduTrack - Student Fees</b><a href="/staff-dashboard" class="edu-back-btn">&larr; Back</a></header>
<div class="box"><table>
 <tr><th>Student</th><th>Email</th><th>Department</th><th>Total Fees</th><th>Paid</th><th>Balance</th><th>Action</th></tr>
 {tr}
</table></div>
</body></html>"""


@app.route('/staff-fees/<int:user_id>', methods=['GET', 'POST'])
def staff_fees(user_id):
    if not staff_required():
        return redirect('/staff-login')
    conn = get_db()
    student = get_my_student(conn, user_id)
    if student is None:
        conn.close()
        abort(404)

    if request.method == 'POST':
        action = request.form.get('action', 'update')
        if action == 'add':
            name = (request.form.get('name') or '').strip()[:80]
            total = request.form.get('total', type=int)
            paid = request.form.get('paid', type=int) or 0
            due = (request.form.get('due') or '').strip()[:40]
            if not name or total is None or total < 0 or not 0 <= paid <= total:
                conn.close()
                return "Error: invalid fee details", 400
            with conn:
                conn.execute(
                    "INSERT INTO student_fees (student_id, name, total, paid, due_date) VALUES (?, ?, ?, ?, ?)",
                    (user_id, name, total, paid, due),
                )
            conn.close()
            app_db.publish_realtime("staff", "fee_added", f"New fee added: {name}", student_id=user_id)
            return redirect(url_for('staff_fees', user_id=user_id))

        if action == 'delete':
            fee_id = request.form.get('fee_id', type=int)
            if fee_id is not None:
                with conn:
                    conn.execute("DELETE FROM student_fees WHERE id = ? AND student_id = ?", (fee_id, user_id))
            conn.close()
            app_db.publish_realtime("staff", "fee_deleted", "Fee item removed", student_id=user_id)
            return redirect(url_for('staff_fees', user_id=user_id))

        total = request.form.get('total', type=int)
        paid = request.form.get('paid', type=int)
        fee_id = request.form.get('fee_id', type=int)
        if total is None or paid is None or not 0 <= paid <= total:
            conn.close()
            return f"Error: total={total}, paid={paid}", 400
        due = (request.form.get('due') or '').strip()[:40]
        with conn:
            cur = conn.execute(
                "UPDATE student_fees SET total = ?, paid = ?, due_date = ? WHERE id = ? AND student_id = ?",
                (total, paid, due, fee_id, user_id),
            )
        if cur.rowcount == 0:
            conn.close()
            return "Fee not found", 404
        conn.close()
        app_db.publish_realtime("staff", "fee_updated", "Fee details updated", student_id=user_id)
        return redirect(url_for('staff_fees', user_id=user_id))

    fee_rows = conn.execute(
        "SELECT id, name, total, paid, due_date FROM student_fees WHERE student_id = ? ORDER BY id",
        (user_id,),
    ).fetchall()
    conn.close()

    rows = ""
    for f in fee_rows:
        fid = f["id"]
        bal = f["total"] - f["paid"]
        status = "Paid" if bal == 0 else ("Pending" if f["paid"] == 0 else "Partial")
        due = f["due_date"] or ""
        rows += f"""<tr>
          <td>{_html.escape(f['name'])}</td>
          <td><input form="f{fid}" type="number" name="total" value="{f['total']}" min="0"></td>
          <td><input form="f{fid}" type="number" name="paid" value="{f['paid']}" min="0"></td>
          <td>₹{bal}</td>
          <td><input form="f{fid}" name="due" value="{_html.escape(due)}"></td>
          <td>{status}</td>
          <td style="display:flex;gap:8px">
            <form id="f{fid}" method="POST"><input type="hidden" name="action" value="update"><input type="hidden" name="fee_id" value="{fid}"><button>Save</button></form>
            <form method="POST" onsubmit="return confirm('Delete this fee item?')"><input type="hidden" name="action" value="delete"><input type="hidden" name="fee_id" value="{fid}"><button style="background:#c62828">Delete</button></form>
          </td>
        </tr>"""
    if not rows:
        rows = "<tr><td colspan='7'>No fees assigned to this student yet. Add one below.</td></tr>"

    grand_total = sum(f["total"] for f in fee_rows)
    grand_paid = sum(f["paid"] for f in fee_rows)
    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Fees - EduTrack</title>
<style>
 body{{margin:0;font-family:"Segoe UI",sans-serif;background:#eef1f8}}
 header{{background:#14245c;color:#fff;padding:16px 32px;display:flex;justify-content:space-between;align-items:center}}
 header a{{background:#fff;color:#14245c;padding:6px 18px;border-radius:8px;text-decoration:none}}
 .cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;margin:24px}}
 .cards div,.box{{background:#fff;padding:20px;border-radius:14px}}
 .cards b{{display:block;font-size:26px}}
 .box{{margin:24px;overflow-x:auto}}
 table{{width:100%;border-collapse:collapse;text-align:left}}
 th,td{{padding:12px;border-bottom:1px solid #dde}}
 input{{width:130px;padding:8px}}
 button{{background:#1d5fd6;color:#fff;border:0;padding:9px 18px;border-radius:8px;cursor:pointer}}
</style></head><body>
<header><b>EduTrack - Fees ({_html.escape(student['name'])})</b><a href="/edit-student/{user_id}" class="edu-back-btn">&larr; Back</a></header><div class="cards">
 <div>Total Fees<b>₹{grand_total}</b></div>
 <div>Paid<b>₹{grand_paid}</b></div>
 <div>Balance<b>₹{grand_total - grand_paid}</b></div>
</div>
<div class="box">
  <h3 style="margin-top:0">Add Fee Item</h3>
  <form method="POST" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
    <input type="hidden" name="action" value="add">
    <input name="name" placeholder="Fee Type (e.g. Tuition Fee)" required style="width:200px">
    <input type="number" name="total" placeholder="Total ₹" min="0" required>
    <input type="number" name="paid" placeholder="Paid ₹" min="0" value="0">
    <input name="due" placeholder="Due Date (e.g. 30 Dec 2026)" style="width:180px">
    <button>Add Fee</button>
  </form>
</div>
<div class="box"><table>
 <tr><th>Fee Type</th><th>Total</th><th>Paid</th><th>Balance</th><th>Due Date</th><th>Status</th><th>Action</th></tr>
 {rows}
</table></div>
</body></html>"""


@app.route('/staff/student/<int:user_id>')
def staff_view_student(user_id):
    if not staff_required():
        return "Staff only", 403
    conn = get_db()
    s = get_my_student(conn, user_id)
    conn.close()
    if not s:
        return "Student not found", 404
    return f"""
    <a href="/staff-dashboard">← Back</a>
    <h2>{_html.escape(s['name'])}</h2>
    <p>Email: {_html.escape(s['email'])}</p>
    <p>Department: {_html.escape(s['department'] or '-')}</p>
    <p>Year: {_html.escape(s['year'] or '-')}</p>
    """    
@app.after_request
def full_width_pages(response):
    pages = ('/staff-attendance/', '/staff-marks/',
             '/staff-certificates/', '/staff-leave', '/staff-od')
    if (request.path.startswith(pages)
            and response.status_code == 200
            and response.mimetype == 'text/html'):
        extra = """
        <style>
          body > div, body > main, .card {
            max-width: none !important;
            width: auto !important;
          }
          .card { margin-left: 24px !important; margin-right: 24px !important; }
        </style>
        <script>
          document.querySelectorAll('div, main, section, form, table').forEach(e => {
            e.style.maxWidth = 'none';
          });
        </script>
        """
        response.set_data(response.get_data(as_text=True) + extra)
    return response

import placement_page
placement_page.register(app)

import internships
internships.setup(app)

import realtime
realtime.setup(app)


@app.route('/health')
def health():
    conn = get_db()
    try:
        conn.execute("SELECT 1").fetchone()
        return jsonify({
            "status": "ok",
            "database": "postgres" if app_db.USE_POSTGRES else "sqlite",
        })
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)