"""Internship workflow module (Student portal + Staff Edit panel).

Two-stage approval required for completion:
  1. Student submits Company Name + Offer Letter (+ optional Geo-tag photo) -> Offer Pending
  2. Mentor approves Offer Letter -> Offer Approved
  3. Student submits Completion Certificate (+ Geo-tag photo if missing) -> Certificate Pending
  4. Mentor approves Completion Certificate -> Completed
"""
import uuid
from datetime import datetime
from flask import abort, flash, redirect, render_template, request, session

import db as app_db

ALLOWED_DOCS = {"pdf", "jpg", "jpeg", "png"}
ALLOWED_PHOTOS = {"jpg", "jpeg", "png"}
MAX_MB = 5
BUCKET = "internships"


def _save_upload(file_obj, allowed_exts):
    """Validate and save an uploaded file into DB stored_files. Returns (stored_name, orig_name, err)."""
    if not file_obj or not file_obj.filename:
        return "", "", None
    ext = file_obj.filename.rsplit(".", 1)[-1].lower() if "." in file_obj.filename else ""
    if ext not in allowed_exts:
        exts_txt = ", ".join(sorted(e.upper() for e in allowed_exts))
        return "", "", f"Only {exts_txt} files are allowed."
    data = file_obj.read(MAX_MB * 1024 * 1024 + 1)
    if len(data) > MAX_MB * 1024 * 1024:
        return "", "", f"File is too large (maximum {MAX_MB} MB)."
    if not data:
        return "", "", "Uploaded file is empty."
    stored = uuid.uuid4().hex + "." + ext
    orig = file_obj.filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:120]
    app_db.save_stored_file(BUCKET, stored, data, file_obj.mimetype)
    return stored, orig, None


def _compute_overall(offer_status, cert_status):
    if offer_status == "Pending":
        return "Offer Pending"
    if offer_status == "Rejected":
        return "Offer Rejected"
    if offer_status == "Approved":
        if cert_status == "Approved":
            return "Completed"
        if cert_status == "Pending":
            return "Certificate Pending"
        if cert_status == "Rejected":
            return "Certificate Rejected"
        return "Offer Approved"
    return "Offer Pending"


def _is_my_mentee(conn, user_id):
    return conn.execute(
        "SELECT id, name, email FROM users WHERE id = ? AND role = 'student' AND mentor_id = ?",
        (user_id, session.get("user_id")),
    ).fetchone()


def setup(app):
    @app.route("/internships")
    def internships_page():
        uid = app_db.active_student_id()
        if not uid:
            if session.get("role") == "staff":
                return redirect("/staff-dashboard")
            return redirect("/student-login")
        conn = app_db.get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM internships WHERE user_id = ? ORDER BY id DESC",
                (uid,),
            ).fetchall()
        finally:
            conn.close()
        items = [dict(r) for r in rows]
        completed_count = sum(1 for x in items if x["overall_status"] == "Completed")
        pending_count = sum(1 for x in items if x["overall_status"] in ("Offer Pending", "Certificate Pending"))
        approved_active = sum(1 for x in items if x["overall_status"] in ("Offer Approved", "Certificate Rejected"))
        return render_template(
            "student_internships.html",
            items=items,
            total=len(items),
            completed_count=completed_count,
            pending_count=pending_count,
            approved_active=approved_active,
            staff_preview=app_db.is_staff_preview(),
        )

    @app.route("/internships/apply", methods=["POST"])
    def internships_apply():
        if app_db.is_staff_preview():
            flash("Read-only preview mode — cannot submit internship here.", "error")
            return redirect("/internships")
        if session.get("role") != "student" or not session.get("user_id"):
            return redirect("/student-login")
        uid = session["user_id"]
        company = (request.form.get("company_name") or "").strip()[:120]
        role_title = (request.form.get("role_title") or "").strip()[:100]
        start_date = (request.form.get("start_date") or "").strip()[:10]
        end_date = (request.form.get("end_date") or "").strip()[:10]
        location_note = (request.form.get("location_note") or "").strip()[:200]

        if not company:
            flash("Please enter the company name.", "error")
            return redirect("/internships")
        if start_date and end_date and end_date < start_date:
            flash("End date cannot be before start date.", "error")
            return redirect("/internships")

        offer_f = request.files.get("offer_file")
        if not offer_f or not offer_f.filename:
            flash("Please upload your Offer Letter (PDF, JPG, or PNG).", "error")
            return redirect("/internships")
        offer_name, offer_orig, err = _save_upload(offer_f, ALLOWED_DOCS)
        if err:
            flash(f"Offer Letter: {err}", "error")
            return redirect("/internships")

        geotag_name = geotag_orig = ""
        geo_f = request.files.get("geotag_file")
        if geo_f and geo_f.filename:
            geotag_name, geotag_orig, err = _save_upload(geo_f, ALLOWED_PHOTOS)
            if err:
                app_db.delete_stored_file(BUCKET, offer_name)
                flash(f"Geo-tag Photo: {err}", "error")
                return redirect("/internships")

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        conn = app_db.get_conn()
        try:
            with conn:
                conn.execute(
                    """INSERT INTO internships
                       (user_id, company_name, role_title, start_date, end_date, location_note,
                        offer_file, offer_orig, offer_status, offer_remark,
                        geotag_file, geotag_orig,
                        cert_file, cert_orig, cert_status, cert_remark,
                        overall_status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending', '', ?, ?, '', '', 'Not Uploaded', '', 'Offer Pending', ?, ?)""",
                    (
                        uid, company, role_title, start_date, end_date, location_note,
                        offer_name, offer_orig, geotag_name, geotag_orig, now_str, now_str,
                    ),
                )
        finally:
            conn.close()
        app_db.publish_realtime(
            "staff", "internship_offer",
            f"Internship offer letter uploaded ({company})",
            student_id=uid,
        )
        flash("Offer letter submitted! Waiting for your mentor's approval.", "success")
        return redirect("/internships")

    @app.route("/internships/<int:intern_id>/reupload-offer", methods=["POST"])
    def internships_reupload_offer(intern_id):
        if app_db.is_staff_preview():
            flash("Read-only preview mode.", "error")
            return redirect("/internships")
        if session.get("role") != "student" or not session.get("user_id"):
            return redirect("/student-login")
        uid = session["user_id"]
        conn = app_db.get_conn()
        row = conn.execute(
            "SELECT * FROM internships WHERE id = ? AND user_id = ?", (intern_id, uid)
        ).fetchone()
        if not row:
            conn.close()
            abort(404)
        if row["offer_status"] != "Rejected":
            conn.close()
            flash("You can only re-upload the offer letter if it was rejected.", "error")
            return redirect("/internships")

        offer_f = request.files.get("offer_file")
        if not offer_f or not offer_f.filename:
            conn.close()
            flash("Please choose a new offer letter file.", "error")
            return redirect("/internships")
        offer_name, offer_orig, err = _save_upload(offer_f, ALLOWED_DOCS)
        if err:
            conn.close()
            flash(f"Offer Letter: {err}", "error")
            return redirect("/internships")

        geotag_name, geotag_orig = row["geotag_file"], row["geotag_orig"]
        geo_f = request.files.get("geotag_file")
        if geo_f and geo_f.filename:
            g_new, g_orig, err = _save_upload(geo_f, ALLOWED_PHOTOS)
            if err:
                app_db.delete_stored_file(BUCKET, offer_name)
                conn.close()
                flash(f"Geo-tag Photo: {err}", "error")
                return redirect("/internships")
            if geotag_name:
                app_db.delete_stored_file(BUCKET, geotag_name)
            geotag_name, geotag_orig = g_new, g_orig

        company = (request.form.get("company_name") or row["company_name"]).strip()[:120]
        location_note = (request.form.get("location_note") or row["location_note"] or "").strip()[:200]
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        if row["offer_file"]:
            app_db.delete_stored_file(BUCKET, row["offer_file"])
        with conn:
            conn.execute(
                """UPDATE internships
                   SET company_name = ?, location_note = ?, offer_file = ?, offer_orig = ?,
                       offer_status = 'Pending', offer_remark = '',
                       geotag_file = ?, geotag_orig = ?,
                       overall_status = 'Offer Pending', updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (company, location_note, offer_name, offer_orig, geotag_name, geotag_orig, now_str, intern_id, uid),
            )
        conn.close()
        app_db.publish_realtime(
            "staff", "internship_offer",
            f"Offer letter re-uploaded ({company})",
            student_id=uid,
        )
        flash("Offer letter re-submitted! Waiting for mentor approval.", "success")
        return redirect("/internships")

    @app.route("/internships/<int:intern_id>/certificate", methods=["POST"])
    def internships_upload_cert(intern_id):
        if app_db.is_staff_preview():
            flash("Read-only preview mode.", "error")
            return redirect("/internships")
        if session.get("role") != "student" or not session.get("user_id"):
            return redirect("/student-login")
        uid = session["user_id"]
        conn = app_db.get_conn()
        row = conn.execute(
            "SELECT * FROM internships WHERE id = ? AND user_id = ?", (intern_id, uid)
        ).fetchone()
        if not row:
            conn.close()
            abort(404)
        if row["offer_status"] != "Approved":
            conn.close()
            flash("Your mentor must approve the Offer Letter before uploading the certificate.", "error")
            return redirect("/internships")
        if row["cert_status"] == "Approved":
            conn.close()
            flash("This internship is already completed.", "error")
            return redirect("/internships")

        cert_f = request.files.get("cert_file")
        if not cert_f or not cert_f.filename:
            conn.close()
            flash("Please upload your Completion Certificate (PDF, JPG, or PNG).", "error")
            return redirect("/internships")
        cert_name, cert_orig, err = _save_upload(cert_f, ALLOWED_DOCS)
        if err:
            conn.close()
            flash(f"Certificate: {err}", "error")
            return redirect("/internships")

        geotag_name, geotag_orig = row["geotag_file"] or "", row["geotag_orig"] or ""
        geo_f = request.files.get("geotag_file")
        if geo_f and geo_f.filename:
            g_new, g_orig, err = _save_upload(geo_f, ALLOWED_PHOTOS)
            if err:
                app_db.delete_stored_file(BUCKET, cert_name)
                conn.close()
                flash(f"Geo-tag Photo: {err}", "error")
                return redirect("/internships")
            if geotag_name:
                app_db.delete_stored_file(BUCKET, geotag_name)
            geotag_name, geotag_orig = g_new, g_orig
        elif not geotag_name:
            app_db.delete_stored_file(BUCKET, cert_name)
            conn.close()
            flash("Please upload a Geo-tag Photo of your internship workplace (JPG or PNG).", "error")
            return redirect("/internships")

        location_note = (request.form.get("location_note") or row["location_note"] or "").strip()[:200]
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        if row["cert_file"]:
            app_db.delete_stored_file(BUCKET, row["cert_file"])
        with conn:
            conn.execute(
                """UPDATE internships
                   SET cert_file = ?, cert_orig = ?, cert_status = 'Pending', cert_remark = '',
                       geotag_file = ?, geotag_orig = ?, location_note = ?,
                       overall_status = 'Certificate Pending', updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (cert_name, cert_orig, geotag_name, geotag_orig, location_note, now_str, intern_id, uid),
            )
        conn.close()
        app_db.publish_realtime(
            "staff", "internship_cert",
            f"Internship certificate uploaded ({row['company_name']})",
            student_id=uid,
        )
        flash("Certificate & geo-tag photo uploaded! Waiting for mentor approval to complete.", "success")
        return redirect("/internships")

    @app.route("/internships/file/<int:intern_id>/<kind>")
    def internships_file(intern_id, kind):
        if kind not in ("offer", "geotag", "cert"):
            abort(404)
        col = {"offer": "offer_file", "geotag": "geotag_file", "cert": "cert_file"}[kind]
        conn = app_db.get_conn()
        row = conn.execute(f"SELECT user_id, {col} AS fname FROM internships WHERE id = ?", (intern_id,)).fetchone()
        if not row or not row["fname"]:
            conn.close()
            abort(404)

        allowed = False
        if session.get("role") == "student" and session.get("user_id") == row["user_id"]:
            allowed = True
        elif session.get("role") == "staff" and _is_my_mentee(conn, row["user_id"]) is not None:
            allowed = True
        conn.close()
        if not allowed:
            abort(403)
        resp = app_db.send_stored_file(BUCKET, row["fname"])
        if resp is None:
            abort(404)
        return resp

    @app.route("/staff-internships/<int:user_id>")
    def staff_internships(user_id):
        if session.get("role") != "staff":
            return redirect("/staff-login")
        conn = app_db.get_conn()
        student = _is_my_mentee(conn, user_id)
        if not student:
            conn.close()
            abort(404)
        rows = conn.execute(
            "SELECT * FROM internships WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        conn.close()
        items = [dict(r) for r in rows]
        completed_count = sum(1 for x in items if x["overall_status"] == "Completed")
        pending_count = sum(1 for x in items if x["overall_status"] in ("Offer Pending", "Certificate Pending"))
        return render_template(
            "staff_internships.html",
            student=dict(student),
            items=items,
            total=len(items),
            completed_count=completed_count,
            pending_count=pending_count,
        )

    @app.route("/staff-internships/<int:user_id>/<int:intern_id>/<stage>/<action>", methods=["POST"])
    def staff_internship_decide(user_id, intern_id, stage, action):
        if session.get("role") != "staff":
            return redirect("/staff-login")
        if stage not in ("offer", "cert") or action not in ("approve", "reject"):
            abort(400)
        conn = app_db.get_conn()
        student = _is_my_mentee(conn, user_id)
        if not student:
            conn.close()
            abort(404)
        row = conn.execute(
            "SELECT * FROM internships WHERE id = ? AND user_id = ?",
            (intern_id, user_id),
        ).fetchone()
        if not row:
            conn.close()
            abort(404)

        remark = (request.form.get("remark") or "").strip()[:250]
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        if stage == "offer":
            if not row["offer_file"]:
                conn.close()
                flash("Cannot approve: no offer letter uploaded.", "error")
                return redirect(f"/staff-internships/{user_id}")
            new_offer_st = "Approved" if action == "approve" else "Rejected"
            new_offer_rem = "" if action == "approve" else (remark or "Please re-upload a clear offer letter.")
            new_overall = _compute_overall(new_offer_st, row["cert_status"])
            with conn:
                conn.execute(
                    "UPDATE internships SET offer_status = ?, offer_remark = ?, overall_status = ?, updated_at = ? "
                    "WHERE id = ? AND user_id = ?",
                    (new_offer_st, new_offer_rem, new_overall, now_str, intern_id, user_id),
                )
            conn.close()
            flash(
                f"Offer letter {'approved' if action == 'approve' else 'rejected'} for {row['company_name']}.",
                "success",
            )
            app_db.publish_realtime(
                "staff", "internship_updated",
                f"Offer letter {new_offer_st.lower()} ({row['company_name']})",
                student_id=user_id,
            )
            return redirect(f"/staff-internships/{user_id}")

        # stage == "cert": enforce offer approved AND cert uploaded!
        if row["offer_status"] != "Approved":
            conn.close()
            flash("Approve the Offer Letter first before approving the certificate.", "error")
            return redirect(f"/staff-internships/{user_id}")
        if not row["cert_file"]:
            conn.close()
            flash("Cannot approve: student has not uploaded the completion certificate yet.", "error")
            return redirect(f"/staff-internships/{user_id}")

        new_cert_st = "Approved" if action == "approve" else "Rejected"
        new_cert_rem = "" if action == "approve" else (remark or "Please re-upload a valid certificate / geo-tag photo.")
        new_overall = _compute_overall("Approved", new_cert_st)
        with conn:
            conn.execute(
                "UPDATE internships SET cert_status = ?, cert_remark = ?, overall_status = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (new_cert_st, new_cert_rem, new_overall, now_str, intern_id, user_id),
            )
        conn.close()
        flash(
            f"Certificate approved — Internship marked COMPLETED for {row['company_name']}!"
            if action == "approve"
            else f"Certificate rejected for {row['company_name']}.",
            "success",
        )
        app_db.publish_realtime(
            "staff", "internship_updated",
            f"Internship {'completed' if action == 'approve' else 'certificate rejected'} ({row['company_name']})",
            student_id=user_id,
        )
        return redirect(f"/staff-internships/{user_id}")
