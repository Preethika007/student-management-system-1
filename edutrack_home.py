"""EduTrack: staff entry form + student home page (Flask blueprint, unified DB)."""
import os, secrets
from datetime import date
from flask import (Blueprint, abort, current_app, redirect, render_template,
                   request, session, url_for)

import db as app_db

bp = Blueprint("edutrack_home", __name__)


def is_staff():
    return session.get("role") == "staff"


def _active_student_email():
    """Return email of the logged-in student or the mentee being previewed by staff."""
    if session.get("role") == "student" and session.get("email"):
        return session["email"].lower()
    if app_db.is_staff_preview():
        sid = session.get("view_student_id")
        con = db()
        try:
            row = con.execute(
                "SELECT email FROM users WHERE id=? AND role='student' AND mentor_id=?",
                (sid, session.get("user_id")),
            ).fetchone()
            return row["email"].lower() if row and row["email"] else None
        finally:
            con.close()
    return None


def student_id():
    email = _active_student_email()
    if not email:
        return None
    con = db()
    row = con.execute("SELECT college_id FROM details WHERE lower(email)=?",
                      (email,)).fetchone()
    con.close()
    return row["college_id"] if row else "Not added yet"


SECTIONS = [
    ("Student Profile", [("name", "Student Name"), ("college_id", "College ID"),
        ("email", "College Email"), ("batch", "Academic Batch"), ("department", "Department"),
        ("prev_mentor", "Previous Mentor"), ("curr_mentor", "Current Mentor")]),
    ("Personal Details", [("dob", "Date of Birth"), ("gender", "Gender"),
        ("community", "Community"), ("religion", "Religion"), ("caste", "Caste"),
        ("languages", "Languages Known"), ("aadhaar", "Aadhaar Number"),
        ("pan", "PAN Number"), ("passport", "Passport Number")]),
    ("Parent Details", [(f"{p.lower()}_{k}", f"{p} {label}") for p in ("Father", "Mother")
        for k, label in (("name", "Name"), ("job", "Occupation"),
                         ("phone", "Phone Number"), ("address", "Address"))]),
    ("Academic Details", [("reg_no", "University Register Number"),
        ("admission_year", "Year of Admission"), ("admission_mode", "Mode of Admission"),
        ("sslc_year", "SSLC Year of Passing"), ("sslc_percent", "SSLC Percentage"),
        ("hsc_year", "HSC Year of Passing"), ("hsc_percent", "HSC Percentage")]),
    ("Bus Route", [("bus_address", "Address")]),
]
FIELDS = [k for _, items in SECTIONS for k, _ in items]
CHOICES = {"gender": ["Female", "Male", "Other"], "admission_mode": ["TNEA", "Management"]}
MASKED = {"aadhaar", "pan", "passport"}


def db():
    return app_db.get_conn()


def fetch(cid):
    con = db()
    row = con.execute("SELECT * FROM details WHERE college_id=?", (cid,)).fetchone()
    con.close()
    return dict(row) if row else None


def fetch_by_email(email):
    if not email:
        return None
    con = db()
    row = con.execute("SELECT * FROM details WHERE lower(email)=?", (email.lower(),)).fetchone()
    con.close()
    return dict(row) if row else None


def _get_mentee(user_id):
    con = db()
    try:
        row = con.execute(
            """SELECT u.id, u.name, u.email, m.name AS mentor_name, s.department, s.year
               FROM users u
               LEFT JOIN users m ON m.id = u.mentor_id
               LEFT JOIN students s ON s.user_id = u.id
               WHERE u.id=? AND u.role='student' AND u.mentor_id=?""",
            (user_id, session.get("user_id")),
        ).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def age(dob):
    try:
        d = date.fromisoformat(dob)
    except (TypeError, ValueError):
        return ""
    t = date.today()
    return t.year - d.year - ((t.month, t.day) < (d.month, d.day))


def csrf():
    return session.setdefault("csrf", secrets.token_hex(16))


@bp.route("/staff/students")
def staff_list():
    if not is_staff():
        abort(403)
    con = db()
    rows = con.execute("SELECT college_id, name FROM details ORDER BY college_id").fetchall()
    con.close()
    return render_template("staff_list.html", students=rows)


@bp.route("/staff-home/<int:user_id>")
def staff_home_for_student(user_id):
    """Shortcut from Staff -> Edit Student to edit that exact student's Home page details."""
    if not is_staff():
        return redirect("/staff-login")
    mentee = _get_mentee(user_id)
    if not mentee:
        abort(404)
    existing = fetch_by_email(mentee["email"])
    if existing:
        return redirect(url_for(".staff_form", id=existing["college_id"], user_id=user_id))
    return redirect(url_for(".staff_form", user_id=user_id))


@bp.route("/staff/student", methods=["GET", "POST"])
def staff_form():
    if not is_staff():
        abort(403)
    cid = request.args.get("id", "").strip()
    raw_uid = request.args.get("user_id", "").strip()
    target_uid = int(raw_uid) if raw_uid.isdigit() else None
    mentee = _get_mentee(target_uid) if target_uid else None
    if target_uid and not mentee:
        abort(404)

    existing = fetch(cid) if cid else (fetch_by_email(mentee["email"]) if mentee else None)
    if existing and not cid:
        cid = existing["college_id"]

    if existing:
        data = dict(existing)
    elif mentee:
        data = {
            "name": mentee["name"] or "",
            "email": mentee["email"] or "",
            "department": mentee["department"] or "",
            "curr_mentor": mentee["mentor_name"] or session.get("name") or "",
        }
    else:
        data = {}

    back_url = f"/edit-student/{target_uid}" if target_uid else url_for(".staff_list")
    error = None
    if request.method == "POST":
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        old_photo = data.get("photo")
        data = {f: request.form.get(f, "").strip() for f in FIELDS}
        data["photo"] = old_photo
        if existing and cid:
            data["college_id"] = cid          # ID cannot be changed while editing
        if not data["college_id"] or not data["name"]:
            error = "Student Name and College ID are required."
        elif not existing and fetch(data["college_id"]):
            error = "This College ID already exists. Open it from the student list."
        file = request.files.get("photo")
        if not error and file and file.filename:
            ext = os.path.splitext(file.filename)[1].lower()
            if ext not in (".jpg", ".jpeg", ".png"):
                error = "Photo must be a JPG or PNG file."
            else:
                new_photo = secrets.token_hex(12) + ext
                app_db.save_stored_file("photos", new_photo, file.read(), file.mimetype)
                if old_photo:
                    app_db.delete_stored_file(
                        "photos",
                        old_photo,
                        legacy_dirs=(os.path.join(current_app.instance_path, "photos"),),
                    )
                data["photo"] = new_photo
        if not error:
            cols = FIELDS + ["photo"]
            assignments = ", ".join(f"{c}=EXCLUDED.{c}" for c in cols if c != "college_id")
            con = db()
            with con:
                con.execute(
                    f"INSERT INTO details ({', '.join(cols)}) "
                    f"VALUES ({', '.join('?' * len(cols))}) "
                    f"ON CONFLICT (college_id) DO UPDATE SET {assignments}",
                    [data[c] for c in cols],
                )
                uid_row = None
                if data.get("email"):
                    uid_row = con.execute(
                        "SELECT id FROM users WHERE lower(email)=? AND role='student'",
                        (data["email"].lower(),),
                    ).fetchone()
            con.close()
            app_db.publish_realtime(
                "staff",
                "profile_updated",
                f"Updated home page details for {data['name']}",
                student_id=uid_row["id"] if uid_row else target_uid,
            )
            params = {"id": data["college_id"], "saved": 1}
            if target_uid:
                params["user_id"] = target_uid
            return redirect(url_for(".staff_form", **params))
    return render_template(
        "staff_form.html",
        sections=SECTIONS,
        choices=CHOICES,
        data=data,
        editing=bool(existing),
        error=error,
        csrf=csrf(),
        saved=request.args.get("saved"),
        back_url=back_url,
        student_name=mentee["name"] if mentee else data.get("name"),
        target_uid=target_uid,
    )


@bp.route("/student-home")
def student_home():
    cid = student_id()
    if not cid:
        if is_staff():
            return redirect("/staff-dashboard")
        return redirect("/student-login")
    data = fetch(cid) or {}
    if not data:
        # Show real basic account details even before staff fills in Home Page form
        aid = app_db.active_student_id()
        con = db()
        try:
            row = con.execute(
                """SELECT u.name, u.email, m.name AS mentor_name, s.department
                   FROM users u
                   LEFT JOIN users m ON m.id = u.mentor_id
                   LEFT JOIN students s ON s.user_id = u.id
                   WHERE u.id = ? AND u.role = 'student'""",
                (aid,),
            ).fetchone()
        finally:
            con.close()
        data = {
            "college_id": cid,
            "name": row["name"] if row else "",
            "email": row["email"] if row else "",
            "department": row["department"] if row else "",
            "curr_mentor": row["mentor_name"] if row else "",
        }
    shown = dict(data)
    for f in MASKED:
        v = shown.get(f) or ""
        if v:
            shown[f] = "X" * max(len(v) - 4, 0) + v[-4:]
    avatar_url = None
    aid = app_db.active_student_id()
    if data.get("photo") and data.get("college_id"):
        avatar_url = url_for("edutrack_home.photo", cid=data["college_id"])
    elif aid:
        con = db()
        try:
            srow = con.execute("SELECT photo FROM students WHERE user_id = ?", (aid,)).fetchone()
            if srow and srow["photo"]:
                avatar_url = url_for("student_avatar", user_id=aid)
        finally:
            con.close()
    return render_template(
        "student_home.html",
        d=shown,
        age=age(data.get("dob")),
        sections=SECTIONS,
        avatar_url=avatar_url,
        staff_preview=app_db.is_staff_preview(),
    )


@bp.route("/student-photo/<cid>")
def photo(cid):
    if not (is_staff() or student_id() == cid):
        abort(403)
    row = fetch(cid)
    if not row or not row.get("photo"):
        abort(404)
    resp = app_db.send_stored_file(
        "photos",
        row["photo"],
        legacy_dirs=(os.path.join(current_app.instance_path, "photos"),),
    )
    if resp is None:
        abort(404)
    return resp
