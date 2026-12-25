"""Real-time SSE event stream, live JSON state API, and client sync injector."""
import json
import time
from datetime import date, timedelta
from flask import Response, jsonify, request, session

import db as app_db

START_DATE = date(2026, 12, 4)

SKIP_INJECT_PATHS = ("/", "/student-login", "/staff-login", "/register", "/logout")

LIVE_WIDGET = """
<style id="edutrack-live-css">
#edutrack-live-pill{position:fixed;right:16px;bottom:16px;z-index:9999;display:inline-flex;align-items:center;gap:7px;padding:7px 12px;border-radius:999px;background:rgba(20,26,74,.92);color:#fff;font:600 12px/1 system-ui,-apple-system,sans-serif;box-shadow:0 4px 14px rgba(0,0,0,.22);cursor:default;user-select:none}
#edutrack-live-dot{width:8px;height:8px;border-radius:50%;background:#22c55e;box-shadow:0 0 0 0 rgba(34,197,94,.7);animation:eduPulse 2s infinite}
#edutrack-live-pill.warn #edutrack-live-dot{background:#f59e0b;animation:none}
#edutrack-live-toast{position:fixed;right:16px;bottom:56px;z-index:9999;max-width:300px;background:#111827;color:#fff;padding:10px 14px;border-radius:10px;font:500 13px/1.35 system-ui,-apple-system,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.25);opacity:0;transform:translateY(8px);pointer-events:none;transition:opacity .2s,transform .2s}
#edutrack-live-toast.show{opacity:1;transform:translateY(0);pointer-events:auto}
#edutrack-live-toast button{margin-left:8px;background:#4f46e5;color:#fff;border:0;border-radius:6px;padding:4px 9px;font-size:12px;cursor:pointer}
@keyframes eduPulse{0%{box-shadow:0 0 0 0 rgba(34,197,94,.7)}70%{box-shadow:0 0 0 7px rgba(34,197,94,0)}100%{box-shadow:0 0 0 0 rgba(34,197,94,0)}}
</style>
<div id="edutrack-live-pill" title="Connected to real-time data stream"><span id="edutrack-live-dot"></span><span id="edutrack-live-txt">Live</span></div>
<div id="edutrack-live-toast"></div>
<script id="edutrack-live-js">
(function(){
  if (window.__edutrackLiveInit || typeof EventSource === 'undefined') return;
  window.__edutrackLiveInit = true;
  var pill = document.getElementById('edutrack-live-pill');
  var txt = document.getElementById('edutrack-live-txt');
  var toast = document.getElementById('edutrack-live-toast');
  var toastTimer = null;

  function esc(v){
    return String(v == null ? '' : v)
      .replace(/&/g,'&amp;').replace(/</g,'&lt;')
      .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }

  function showToast(msg, withBtn){
    if (!toast) return;
    toast.innerHTML = esc(msg || 'Live data updated') + (withBtn ? ' <button type="button" onclick="location.reload()">Refresh</button>' : '');
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function(){ toast.classList.remove('show'); }, withBtn ? 8000 : 3200);
  }

  function isEditingForm(){
    var el = document.activeElement;
    if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) && el.name !== 'q') return true;
    var files = document.querySelectorAll('input[type="file"]');
    for (var i = 0; i < files.length; i++) {
      if (files[i].files && files[i].files.length > 0) return true;
    }
    return false;
  }

  function updateStaffDashboard(d){
    if (!d || d.role !== 'staff') return;
    var s = d.stats || {};
    var vals = [s.total || 0, s.active || 0, s.inactive || 0, (s.avg_att != null ? s.avg_att : 0) + '%'];
    var statNums = document.querySelectorAll('#staff-stats .stat b, .stats .stat b');
    vals.forEach(function(v, idx){ if (statNums[idx]) statNums[idx].textContent = v; });

    var deptCard = document.getElementById('staff-depts');
    if (deptCard && s.dept_counts) {
      var entries = Object.keys(s.dept_counts).map(function(k){ return [k, s.dept_counts[k]]; });
      var maxDept = entries.reduce(function(m, e){ return Math.max(m, e[1]); }, 1);
      var html = '<h3>Students by department</h3>';
      if (entries.length === 0) {
        html += '<div class="empty">No students yet</div>';
      } else {
        entries.forEach(function(e){
          var pct = Math.round(e[1] * 100 / (maxDept || 1));
          html += '<div class="bar"><span class="lbl" title="' + esc(e[0]) + '">' + esc(e[0]) + '</span>'
                + '<div class="track"><div class="fill" style="width:' + pct + '%"></div></div>'
                + '<span class="num">' + esc(e[1]) + '</span></div>';
        });
      }
      deptCard.innerHTML = html;
    }

    var lowWrap = document.getElementById('staff-low-wrap');
    if (lowWrap) {
      var low = s.low || [];
      if (low.length === 0) {
        lowWrap.innerHTML = '';
      } else {
        var lh = '<div class="alert"><h3>Low attendance (below 75%)</h3>';
        low.forEach(function(item){
          lh += '<div class="item"><span>' + esc(item.name) + ' &middot; ' + esc(item.department || '-') + '</span>'
              + '<b class="red">' + esc(item.attendance) + '%</b></div>';
        });
        lh += '</div>';
        lowWrap.innerHTML = lh;
      }
    }

    var tbody = document.getElementById('staff-students-body') || document.querySelector('table tbody');
    if (tbody && Array.isArray(d.students)) {
      if (d.students.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" class="empty">No students found</td></tr>';
      } else {
        tbody.innerHTML = d.students.map(function(st, i){
          var attHtml = st.attendance != null
            ? '<b class="' + (st.attendance < 75 ? 'red' : 'green') + '">' + esc(st.attendance) + '%</b>'
            : '-';
          var tagCls = st.active ? 'on' : 'off';
          var tagTxt = st.active ? 'Active' : 'Inactive';
          var togTxt = st.active ? 'Deactivate' : 'Activate';
          return '<tr>'
            + '<td>' + (i + 1) + '</td>'
            + '<td>' + esc(st.name) + '</td>'
            + '<td>' + esc(st.email) + '</td>'
            + '<td>' + esc(st.department || '-') + '</td>'
            + '<td>' + esc(st.year || '-') + '</td>'
            + '<td>' + attHtml + '</td>'
            + '<td><span class="tag ' + tagCls + '">' + tagTxt + '</span></td>'
            + '<td>'
            + '<a href="/view-student/' + st.id + '" class="btn sm view">View</a> '
            + '<a href="/edit-student/' + st.id + '" class="btn sm edit">Edit</a> '
            + '<form method="POST" action="/toggle-student/' + st.id + '" class="inline">'
            + '<button class="btn sm warn">' + togTxt + '</button></form> '
            + '<form method="POST" action="/delete-student/' + st.id + '" class="inline" onsubmit="return confirm(\\'Delete ' + esc(st.name) + '?\\');">'
            + '<button class="btn sm del">Delete</button></form>'
            + '</td></tr>';
        }).join('');
      }
    }
  }

  function updateStudentDashboard(d){
    if (!d || d.role !== 'student') return;
    var p = d.profile || {};
    var nameEl = document.querySelector('.hc-name');
    var deptEl = document.querySelector('.hc-dept');
    if (nameEl && p.name) nameEl.textContent = p.name;
    if (deptEl) deptEl.textContent = p.department || 'Department not set';
    var hcLine = document.querySelector('.hc-line');
    if (hcLine) {
      hcLine.innerHTML = '<div>Mentor: <b>' + esc(p.mentor_name || '-') + '</b></div>'
                       + '<div>Year: <b>' + esc(p.year || '-') + '</b></div>';
    }
    var ringsWrap = document.querySelector('.rings');
    if (ringsWrap && Array.isArray(d.rings)) {
      ringsWrap.innerHTML = d.rings.map(function(r){
        var dash = (Number(r.pct || 0) * 2.639).toFixed(1);
        return '<div class="ring-card">'
          + '<div class="ring-wrap">'
          + '<svg width="100" height="100" viewBox="0 0 100 100">'
          + '<circle cx="50" cy="50" r="42" fill="none" stroke="#e5e7eb" stroke-width="9"></circle>'
          + '<circle cx="50" cy="50" r="42" fill="none" stroke="' + esc(r.color) + '" stroke-width="9" stroke-linecap="round" stroke-dasharray="' + dash + ' 263.9"></circle>'
          + '</svg><div class="ring-text">' + esc(r.value) + '</div></div>'
          + '<div class="ring-label">' + esc(r.label) + '</div>'
          + '<div class="ring-sub">' + esc(r.sub) + '</div></div>';
      }).join('');
    }
    var steps = document.querySelectorAll('.journey .step');
    if (steps.length >= 4 && d.year_now != null) {
      steps.forEach(function(step, idx){
        var y = idx + 1;
        step.className = 'step' + (y < d.year_now ? ' done' : (y === d.year_now ? ' now' : ''));
      });
    }
    var mc = document.getElementById('markcard');
    if (mc && typeof d.today_marked === 'boolean' && d.today_label) {
      var inside = d.today_marked
        ? '<b style="color:#2e7d32">&#10004; You are marked Present today</b>'
        : (d.today_closed
            ? '<b>No attendance today</b>'
            : '<form method="post" action="/attendance/mark" style="margin:0"><button style="background:#2e7d32;color:white;border:0;border-radius:8px;padding:12px 20px;font-weight:bold;cursor:pointer">Mark Present</button></form>');
      mc.innerHTML = '<b>Today\\\'s Attendance (' + esc(d.today_label) + ')</b>' + inside;
    }
  }

  function swapMainContent(){
    fetch(location.href, { headers: { 'X-Requested-With': 'edutrack-live' } })
      .then(function(r){ return r.ok ? r.text() : null; })
      .then(function(html){
        if (!html) return;
        var doc = new DOMParser().parseFromString(html, 'text/html');
        var selectors = ['main', '.wrap', '.container', '.box'];
        for (var i = 0; i < selectors.length; i++) {
          var cur = document.querySelector(selectors[i]);
          var nxt = doc.querySelector(selectors[i]);
          if (cur && nxt) {
            cur.innerHTML = nxt.innerHTML;
            return;
          }
        }
      })
      .catch(function(){});
  }

  function handleUpdate(payload){
    var msg = (payload && payload.message) ? payload.message : 'Data updated';
    if (location.pathname === '/staff-dashboard') {
      var qInput = document.querySelector('input[name="q"]');
      var q = qInput ? qInput.value : '';
      fetch('/api/realtime/state?q=' + encodeURIComponent(q))
        .then(function(r){ return r.ok ? r.json() : null; })
        .then(function(d){
          if (d) {
            updateStaffDashboard(d);
            showToast('Live: ' + msg, false);
          }
        }).catch(function(){});
    } else if (location.pathname === '/student-dashboard') {
      fetch('/api/realtime/state')
        .then(function(r){ return r.ok ? r.json() : null; })
        .then(function(d){
          if (d) {
            updateStudentDashboard(d);
            showToast('Live: ' + msg, false);
          }
        }).catch(function(){});
    } else if (isEditingForm()) {
      showToast('Live update: ' + msg, true);
    } else {
      swapMainContent();
      showToast('Live: ' + msg, false);
    }
  }

  var es = new EventSource('/realtime/stream');
  es.addEventListener('hello', function(){
    if (pill) pill.classList.remove('warn');
    if (txt) txt.textContent = 'Live';
  });
  es.addEventListener('update', function(ev){
    var payload = null;
    try { payload = JSON.parse(ev.data); } catch (e) {}
    handleUpdate(payload);
  });
  es.onerror = function(){
    if (pill) pill.classList.add('warn');
    if (txt) txt.textContent = 'Reconnecting';
  };
})();
</script>
"""


def _build_rings(p):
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


def _year_number(text):
    text = (text or "").strip().upper()
    table = {"I": 1, "1": 1, "II": 2, "2": 2, "III": 3, "3": 3, "IV": 4, "4": 4, "V": 5, "5": 5}
    return table.get(text, 0)


def _compute_staff_stats(students):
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
            low.append({
                "id": s["id"],
                "name": s["name"],
                "department": s["department"] or "-",
                "attendance": s["attendance"],
            })
    return {
        "total": total,
        "active": active,
        "inactive": inactive,
        "avg_att": avg_att,
        "dept_counts": dept_counts,
        "low": low,
    }


def realtime_stream():
    role = session.get("role")
    uid = session.get("user_id")
    if not uid or role not in ("staff", "student"):
        return ("Unauthorized", 401)

    if app_db.is_staff_preview():
        channels = ["global", f"student:{session.get('view_student_id')}"]
    else:
        channels = ["global", "staff"] if role == "staff" else ["global", f"student:{uid}"]

    def generate():
        last_versions, _ = app_db.get_channel_versions(channels)
        yield f"event: hello\ndata: {json.dumps({'versions': last_versions})}\n\n"
        ticks = 0
        try:
            while True:
                app_db.wait_for_realtime(timeout=1.5)
                versions, details = app_db.get_channel_versions(channels)
                changed = [ch for ch in channels if versions.get(ch, 0) != last_versions.get(ch, 0)]
                if changed:
                    latest = None
                    for ch in changed:
                        info = details.get(ch)
                        if info and (latest is None or (info.get("updated_at") or "") >= (latest.get("updated_at") or "")):
                            latest = info
                    last_versions = versions
                    payload = {
                        "versions": versions,
                        "event_type": (latest or {}).get("event_type", "update"),
                        "message": (latest or {}).get("message", "Live data updated"),
                        "updated_at": (latest or {}).get("updated_at", ""),
                    }
                    yield f"event: update\ndata: {json.dumps(payload)}\n\n"
                    ticks = 0
                else:
                    ticks += 1
                    if ticks >= 10:
                        yield f": keepalive {int(time.time())}\n\n"
                        ticks = 0
        except GeneratorExit:
            return

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def realtime_state():
    role = session.get("role")
    uid = session.get("user_id")
    if not uid or role not in ("staff", "student"):
        return jsonify({"error": "unauthorized"}), 401

    conn = app_db.get_conn()
    try:
        if role == "staff" and not app_db.is_staff_preview():
            profile_sql = (
                "SELECT u.id, u.name, u.email, u.active, u.mentor_id, m.name AS mentor_name, "
                "s.department, s.year, s.phone, s.cgpa, s.pgpa, s.achievements, "
                "s.attendance, s.arrears "
                "FROM users u "
                "LEFT JOIN users m ON m.id = u.mentor_id "
                "LEFT JOIN students s ON s.user_id = u.id"
            )
            all_students = conn.execute(
                profile_sql + " WHERE u.role = 'student' AND u.mentor_id = ?",
                (uid,),
            ).fetchall()
            stats = _compute_staff_stats(all_students)

            q = request.args.get("q", "").strip()
            sql = profile_sql + " WHERE u.role = 'student' AND u.mentor_id = ?"
            params = [uid]
            if q:
                sql += (
                    " AND (LOWER(COALESCE(u.name,'')) LIKE LOWER(?) "
                    "OR LOWER(COALESCE(u.email,'')) LIKE LOWER(?) "
                    "OR LOWER(COALESCE(s.department,'')) LIKE LOWER(?))"
                )
                params += ["%" + q + "%"] * 3
            sql += " ORDER BY u.id DESC"
            rows = conn.execute(sql, params).fetchall()
            pending_leaves = conn.execute(
                "SELECT COUNT(*) FROM leaves WHERE status = 'Pending'"
            ).fetchone()[0]
            pending_ht = conn.execute(
                "SELECT COUNT(*) FROM hall_requests WHERE status = 'Pending'"
            ).fetchone()[0]
            versions, _ = app_db.get_channel_versions(["global", "staff"])
            return jsonify({
                "role": "staff",
                "stats": stats,
                "students": [
                    {
                        "id": r["id"],
                        "name": r["name"],
                        "email": r["email"],
                        "department": r["department"],
                        "year": r["year"],
                        "attendance": r["attendance"],
                        "active": r["active"],
                    }
                    for r in rows
                ],
                "pending_leaves": int(pending_leaves),
                "pending_hall_tickets": int(pending_ht),
                "versions": versions,
            })

        student_uid = app_db.active_student_id()
        me = conn.execute(
            "SELECT u.id, u.name, u.email, u.active, u.mentor_id, m.name AS mentor_name, "
            "s.department, s.year, s.phone, s.cgpa, s.pgpa, s.achievements, "
            "s.attendance, s.arrears "
            "FROM users u "
            "LEFT JOIN users m ON m.id = u.mentor_id "
            "LEFT JOIN students s ON s.user_id = u.id "
            "WHERE u.id = ? AND u.role = 'student'",
            (student_uid,),
        ).fetchone()
        if not me:
            return jsonify({"error": "not_found"}), 404

        today = date.today()
        today_marked = conn.execute(
            "SELECT 1 FROM checkin WHERE student = ? AND day = ?",
            (str(student_uid), today.isoformat()),
        ).fetchone() is not None
        pending_leaves = conn.execute(
            "SELECT COUNT(*) FROM leaves WHERE student = ? AND status = 'Pending'",
            (str(student_uid),),
        ).fetchone()[0]
        ht = conn.execute(
            "SELECT status FROM hall_requests WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (student_uid,),
        ).fetchone()
        fee_row = conn.execute(
            "SELECT COALESCE(SUM(total - paid), 0) FROM student_fees WHERE student_id = ?",
            (student_uid,),
        ).fetchone()
        versions, _ = app_db.get_channel_versions(["global", f"student:{student_uid}"])
        return jsonify({
            "role": "student",
            "profile": {
                "id": me["id"],
                "name": me["name"],
                "email": me["email"],
                "department": me["department"],
                "year": me["year"],
                "mentor_name": me["mentor_name"],
                "attendance": me["attendance"],
                "cgpa": me["cgpa"],
                "pgpa": me["pgpa"],
                "achievements": me["achievements"],
                "arrears": me["arrears"],
            },
            "rings": _build_rings(me),
            "year_now": _year_number(me["year"]),
            "today_marked": today_marked,
            "today_closed": today.weekday() == 6 or today < START_DATE,
            "today_label": today.strftime("%d-%m-%Y"),
            "pending_leaves": int(pending_leaves),
            "ht_status": ht["status"] if ht else "None",
            "fee_balance": int(fee_row[0] or 0),
            "versions": versions,
        })
    finally:
        conn.close()


def setup(app):
    app.add_url_rule("/realtime/stream", "realtime_stream", realtime_stream)
    app.add_url_rule("/api/realtime/state", "realtime_state", realtime_state)

    @app.after_request
    def inject_live_widget(response):
        if (
            response.status_code != 200
            or response.mimetype != "text/html"
            or response.direct_passthrough
            or request.path in SKIP_INJECT_PATHS
            or request.path.startswith(("/realtime", "/api/"))
            or request.headers.get("X-Requested-With") == "edutrack-live"
            or not session.get("user_id")
        ):
            return response
        html = response.get_data(as_text=True)
        if 'id="edutrack-live-js"' in html:
            return response
        if "</body>" in html:
            head, tail = html.rsplit("</body>", 1)
            html = head + LIVE_WIDGET + "</body>" + tail
        else:
            html += LIVE_WIDGET
        response.set_data(html)
        return response
