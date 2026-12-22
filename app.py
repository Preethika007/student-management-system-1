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
    """Save the year the same way every time: I, II, III or IV."""
    text = (text or "").strip().upper()
    table = {"1": "I", "2": "II", "3": "III", "4": "IV",
             "I": "I", "II": "II", "III": "III", "IV": "IV"}
    return table.get(text, text)


def get_staff_list(conn):
    return conn.execute(
        "SELECT id, name FROM users WHERE role = 'staff' ORDER BY name"
    ).fetchall()


PROFILE_SQL = """
    SELECT u.id, u.name, u.email, u.active, u.mentor_id, m.name AS mentor_name,
           s.department, s.year, s.phone, s.cgpa, s.pgpa, s.achievements,
           s.attendance, s.arrears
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
    table = {"I": 1, "1": 1, "II": 2, "2": 2, "III": 3, "3": 3, "IV": 4, "4": 4}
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


def render_profile(p, staff_view):
    initials = "".join(part[0] for part in p["name"].split()[:2]).upper() or "?"
    return render_template(
        "student_profile.html",
        p=p,
        rings=build_rings(p),
        year_now=year_number(p["year"]),
        initials=initials,
        staff_view=staff_view,
    )


def do_login(role, template, dashboard):
    error = None
    info = None
    if request.args.get("registered"):
        info = "Registration successful. Please wait for your mentor to activate your account."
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


@app.route("/register", methods=["GET", "POST"])
def register():
    conn = get_db()
    mentors = get_staff_list(conn)
    if request.method == "POST":
        name = request.form["name"].strip()
        email = clean_email(request.form["email"])
        password = generate_password_hash(request.form["password"])
        role = request.form.get("role", "student")
        mentor_id = to_number(request.form.get("mentor_id"), int)

        error = None
        if role == "staff":
            if request.form.get("staff_code", "").strip() != STAFF_CODE:
                error = "Wrong staff code"
            active, mentor_id = 1, None
        else:
            role, active = "student", 0
            mentor_id = None
        if error is None:
            try:
                conn.execute(
                    "INSERT INTO users (name, email, password, role, active, mentor_id) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (name, email, password, role, active, mentor_id),
                )
                conn.commit()
                conn.close()
                app_db.publish_realtime("staff", "user_registered", f"New {role} registered: {name}")
                if role == "staff":
                    return redirect("/staff-login")
                return redirect("/student-login?registered=1")
            except app_db.IntegrityError:
                error = "This email is already registered"
        conn.close()
        return render_template("register.html", mentors=mentors, error=error)
    conn.close()
    return render_template("register.html", mentors=mentors)


@app.route("/staff-dashboard")
def staff_dashboard():
    if not staff_required():
        return redirect("/staff-login")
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
    )


@app.route("/add-mentees", methods=["GET", "POST"])
def add_mentees():
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    if request.method == "POST":
        added_ids = []
        for raw_sid in request.form.getlist("student_ids"):
            sid = to_number(raw_sid, int)
            if sid is not None:
                conn.execute(
                    "UPDATE users SET mentor_id = ? "
                    "WHERE id = ? AND role = 'student' AND mentor_id IS NULL",
                    (session["user_id"], sid))
                added_ids.append(sid)
        conn.commit()
        conn.close()
        for sid in added_ids:
            app_db.publish_realtime("staff", "mentee_added", "Mentor assigned", student_id=sid)
        return redirect("/staff-dashboard")
    q = request.args.get("q", "").strip()
    rows = conn.execute(
        "SELECT u.id, u.name, u.email, s.department FROM users u "
        "LEFT JOIN students s ON s.user_id = u.id "
        "WHERE u.role = 'student' AND u.mentor_id IS NULL "
        "AND (LOWER(COALESCE(u.name,'')) LIKE LOWER(?) OR LOWER(COALESCE(u.email,'')) LIKE LOWER(?))",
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
@app.route("/view-student/<int:user_id>")
def view_student(user_id):
    if not staff_required():
        return redirect("/staff-login")
    conn = get_db()
    student = get_my_student(conn, user_id)
    conn.close()
    if student is None:
        abort(404)
    return render_profile(student, staff_view=True)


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
    if session.get("role") != "student":
        return redirect("/student-login")
    conn = get_db()
    me = get_profile(conn, session["user_id"])
    conn.close()
    if me is None or me["active"] == 0:
        session.clear()
        return redirect("/student-login")
    return render_profile(me, staff_view=False)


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
    reg_no = (
        (details["reg_no"] if details and details["reg_no"] else None)
        or (details["college_id"] if details and details["college_id"] else None)
        or f"STU-{user_id}"
    )
    name = (profile["name"] if profile else None) or session.get("name") or "Student"
    dept = (
        (profile["department"] if profile and profile["department"] else None)
        or (details["department"] if details and details["department"] else None)
        or "Not set"
    )
    year = (profile["year"] if profile and profile["year"] else None) or "Not set"
    photo_url = (
        url_for("edutrack_home.photo", cid=details["college_id"])
        if details and details["college_id"] and details["photo"]
        else None
    )
    return {
        "name": name,
        "reg_no": reg_no,
        "dept": dept,
        "year": year,
        "exam": "Semester Examination",
        "hall": "To be assigned",
        "seat": reg_no,
        "photo_url": photo_url,
    }


@app.route('/exam_schedule')
def exam_schedule():
    if session.get("role") != "student":
        return redirect("/student-login")
    uid = session["user_id"]
    conn = exam_db()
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
                           ht_status=ht_status, ht_reason=ht_reason)


@app.route('/hall_ticket/request', methods=['POST'])
def request_hall_ticket():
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


@app.route('/staff_exams')
def staff_exams():
    if not staff_required():
        return redirect('/staff-login')
    conn = exam_db()
    exams = conn.execute("SELECT * FROM exams ORDER BY exam_date").fetchall()
    hall_reqs = conn.execute("SELECT * FROM hall_requests ORDER BY id DESC").fetchall()
    conn.close()
    return render_template('staff_exams.html', exams=exams, hall_reqs=hall_reqs)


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
    app_db.publish_realtime("global", "exam_added", f"Exam scheduled: {f['subject'].strip()}")
    return redirect('/staff_exams')


@app.route('/staff_exams/delete/<int:exam_id>', methods=['POST'])
def delete_exam(exam_id):
    if not staff_required():
        return redirect('/staff-login')
    conn = exam_db()
    conn.execute("DELETE FROM exams WHERE id=?", (exam_id,))
    conn.commit()
    conn.close()
    app_db.publish_realtime("global", "exam_deleted", "Exam schedule updated")
    return redirect('/staff_exams')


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
    return redirect('/staff_exams')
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
    try:
        if resp.mimetype != 'text/html' or resp.direct_passthrough:
            return resp
        html = resp.get_data(as_text=True)
        m = re.search(r'<nav\b[^>]*>(.*?)</nav>', html, re.S | re.I)
        if not m or 'Certificates' not in m.group(1):
            return resp
        path = request.path
        if path != '/exam_schedule':
            for href, inner in re.findall(
                    r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                    m.group(1), re.S | re.I):
                label = re.sub(r'<[^>]+>', '', inner)
                label = re.sub(r'[^A-Za-z ]', '', label).strip().lower()
                if label and 'exam' not in label and 'hall' not in label:
                    NAV_HREFS[label] = href
        items = ''
        for label, icon, default in NAV_ITEMS:
            href = NAV_HREFS.get(label.lower(), default)
            cls = ''
            if label == 'Exams' and path == '/exam_schedule':
                cls = ' class="on"'
            elif label not in ('Exams', 'Hall Ticket') and href.split('#')[0] == path:
                cls = ' class="on"'
            nid = ' id="nav-exams"' if label == 'Exams' else (' id="nav-hall"' if label == 'Hall Ticket' else '')
            items += '<a href="%s"%s%s><span>%s</span>%s</a>' % (href, nid, cls, icon, label)
        new_nav = NAV_CSS + '<nav><div class="brand">EDUTRACK</div>' + items + '</nav>'
        html = html[:m.start()] + new_nav + html[m.end():]
        resp.set_data(html)
    except Exception:
        pass
    return resp
@app.after_request
def add_back_button(response):
    pages = ('/edit-student/', '/view-student/')
    if (request.path.startswith(pages)
            and response.status_code == 200
            and response.mimetype == 'text/html'):
        button = (
            '<a href="/staff-dashboard" style="display:inline-block;'
            'margin:12px;padding:8px 14px;border:1px solid #534ab7;'
            'border-radius:10px;color:#534ab7;background:#fff;'
            'text-decoration:none;">⬅ Back</a>'
        )
        html = response.get_data(as_text=True)
        html = html.replace('</body>', button + '</body>', 1)
        response.set_data(html)
    return response
import sidebar_fix
sidebar_fix.setup(app)

@app.route('/fees_feedback', methods=['GET', 'POST'])
def fees_feedback():
    if session.get("role") != "student":
        return redirect("/student-login")
    uid = session["user_id"]
    tab = request.args.get('tab', 'summary')
    if tab not in ('summary', 'history', 'feedback'):
        tab = 'summary'

    conn = get_db()
    if request.method == 'POST':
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
    if resp.mimetype != 'text/html' or resp.direct_passthrough:
        return resp
    html = resp.get_data(as_text=True)
    nav_part = html.split('</nav>')[0]
    if '<nav' in html and '/fees_feedback' not in nav_part:
        link = '<a href="/fees_feedback"><span class="ico">💰</span>Fees</a>'
        html = html.replace('</nav>', link + '</nav>', 1)
        resp.set_data(html)
    return resp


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
<header><b>EduTrack - Student Fees</b><a href="/staff-dashboard">← Back</a></header>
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
<header><b>EduTrack - Fees ({_html.escape(student['name'])})</b><a href="/edit-student/{user_id}">← Back</a></header><div class="cards">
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