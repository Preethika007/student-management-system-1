"""Placement Practice (Student) & Placement Progress (Staff) backed by unified DB."""
import hashlib
from datetime import datetime
from flask import jsonify, redirect, render_template_string, request, session

import db as app_db
from placement_data import QUESTIONS


def _qid(topic, q):
    return hashlib.md5((topic + "|" + q).encode("utf-8")).hexdigest()[:12]


DATA = {}
META = {}
ANS = {}
TOPIC_COUNTS = {}
for _topic, _items in QUESTIONS.items():
    DATA[_topic] = []
    for _it in _items:
        _d = dict(_it)
        _d["qid"] = _qid(_topic, _it["q"])
        _d["level"] = _it.get("level") or "Medium"
        DATA[_topic].append(_d)
        META[_d["qid"]] = (_topic, _d["level"])
        ANS[_d["qid"]] = int(_d["ans"])
    TOPIC_COUNTS[_topic] = len(DATA[_topic])
TOTAL = len(META)


def _stats(rows):
    att = len(rows)
    cor = sum(int(r["is_correct"]) for r in rows)
    return att, cor


PLACEMENT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Placement Practice - EduTrack</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: Arial, sans-serif; background: #eef2f7; color: #1f2937; }
  header { height: 58px; background: #1a1f6b; color: #fff; padding: 0 24px; font-size: 20px; font-weight: bold; display: flex; align-items: center; }
  .layout { display: flex; min-height: calc(100vh - 58px); }
  nav.sidebar { width: 116px; background: #6d46a8; flex-shrink: 0; }
  main { flex: 1; padding: 18px 22px 40px; min-width: 0; }
  .panel { background: #fff; border-radius: 14px; padding: 16px 18px; box-shadow: 0 1px 4px rgba(0,0,0,.08); margin-bottom: 14px; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 12px; }
  .kpi { background: #f3f0fa; border-radius: 10px; padding: 12px 14px; }
  .kpi small { display: block; font-size: 12px; color: #4b5563; }
  .kpi b { font-size: 22px; color: #1a1f6b; }
  .track { height: 10px; background: #e5e7eb; border-radius: 999px; overflow: hidden; margin-top: 6px; }
  .fill { height: 100%; background: #16a34a; border-radius: 999px; transition: width .2s; }
  .label { font-size: 12px; font-weight: 700; color: #4b5563; text-transform: uppercase; letter-spacing: .5px; margin: 10px 0 6px; }
  .tabs { display: flex; flex-wrap: wrap; gap: 7px; }
  .tab { padding: 6px 12px; border: 1px solid #cbd5e1; border-radius: 999px; background: #fff; color: #1e3a8a; cursor: pointer; font-size: 13px; font-weight: 600; }
  .tab:hover { background: #eef2ff; }
  .tab.active { background: #1a1f6b; border-color: #1a1f6b; color: #fff; }
  .tab .cnt { font-weight: 400; opacity: .75; font-size: 11px; margin-left: 3px; }
  .bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin: 12px 0; color: #475569; font-size: 14px; }
  .bar input { padding: 7px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px; min-width: 210px; flex: 1; max-width: 340px; }
  .btn { padding: 7px 14px; border: 1px solid #1a1f6b; border-radius: 8px; background: #fff; color: #1a1f6b; cursor: pointer; font-size: 13px; font-weight: 600; }
  .btn:hover { background: #eef2ff; }
  .btn.active { background: #1a1f6b; color: #fff; }
  #list { display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 14px; align-items: start; }
  @media (max-width: 600px) { #list { grid-template-columns: 1fr; } }
  .card { background: #fff; border-radius: 12px; padding: 16px; box-shadow: 0 1px 4px rgba(0,0,0,.07); }
  .meta { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; font-size: 12px; color: #64748b; }
  .topic-tag { padding: 2px 9px; border-radius: 10px; font-size: 11px; font-weight: 700; background: #ede9fe; color: #5b21b6; }
  .lv { padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 700; }
  .lv-Easy { background: #dcfce7; color: #14532d; }
  .lv-Medium { background: #fef3c7; color: #78350f; }
  .lv-Hard { background: #fee2e2; color: #7f1d1d; }
  .done-ok { padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 700; background: #dcfce7; color: #166534; }
  .done-bad { padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 700; background: #fee2e2; color: #991b1b; }
  .qtext { font-size: 15px; line-height: 1.45; margin: 10px 0 8px; font-weight: 700; color: #111827; }
  .opt { display: block; width: 100%; text-align: left; padding: 9px 12px; margin-top: 7px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; color: #111827; cursor: pointer; font-size: 14px; }
  .opt:hover:not(:disabled) { background: #f8fafc; border-color: #6d46a8; }
  .opt:disabled { color: #111827; cursor: default; }
  .opt.correct { background: #dcfce7; border-color: #16a34a; font-weight: 600; }
  .opt.wrong { background: #fee2e2; border-color: #dc2626; }
  .steps { display: none; background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 8px; padding: 10px 14px; margin-top: 10px; font-size: 13px; }
  .steps.show { display: block; }
  .steps .ans-line { background: #dcfce7; color: #166534; padding: 6px 10px; border-radius: 6px; font-weight: 700; margin-bottom: 8px; }
  .steps ol { margin: 6px 0 0 18px; padding: 0; }
  .steps li { margin: 3px 0; }
  .link { display: inline-block; background: #eef2ff; border: 1px solid #c7d2fe; border-radius: 8px; color: #1e3a8a; cursor: pointer; margin-top: 10px; padding: 6px 12px; font-size: 13px; font-weight: 700; }
  .link:hover { background: #e0e7ff; }
  .preview-note { background: #fff7da; border: 1px solid #fbc531; border-radius: 8px; padding: 8px 12px; font-size: 13px; margin-bottom: 12px; color: #78350f; }
</style>
</head>
<body>
<header>EduTrack - Placement Practice</header>
<div class="layout">
  <nav class="sidebar"></nav>
  <main>
    {% if staff_preview %}
    <div class="preview-note">Read-only preview mode &mdash; showing this student's placement practice progress.</div>
    {% endif %}

    <div class="panel">
      <div class="kpis">
        <div class="kpi"><small>Attempted</small><b id="pAtt">{{ att }}</b> / {{ total }}</div>
        <div class="kpi"><small>Correct Answers</small><b id="pCor">{{ cor }}</b></div>
        <div class="kpi"><small>Accuracy</small><b id="pAcc">{{ (cor * 100 / att)|round(0)|int if att else 0 }}%</b></div>
        <div class="kpi"><small>Topics Available</small><b>{{ data|length }}</b></div>
      </div>
      <div class="track"><div class="fill" id="pFill" style="width:{{ (att * 100 / total)|round(1) if total else 0 }}%"></div></div>

      <div class="label">Topic</div>
      <div class="tabs" id="topics">
        <button class="tab active" data-v="All">All<span class="cnt">({{ total }})</span></button>
        {% for topic in data %}
        <button class="tab" data-v="{{ topic }}">{{ topic }}<span class="cnt">({{ topic_counts[topic] }})</span></button>
        {% endfor %}
      </div>

      <div class="label">Level</div>
      <div class="tabs" id="levels">
        <button class="tab active" data-v="All">All levels</button>
        <button class="tab" data-v="Easy">Easy</button>
        <button class="tab" data-v="Medium">Medium</button>
        <button class="tab" data-v="Hard">Hard</button>
      </div>
    </div>

    <div class="bar">
      <input type="text" id="search" placeholder="Search questions...">
      <span id="count"></span>
      <button class="btn" id="unattemptedOnly">Hide Attempted</button>
      <button class="btn" id="shuffle">Shuffle</button>
    </div>

    <div id="list">
      {% for topic, items in data.items() %}
        {% for item in items %}
        {% set st = done.get(item.qid) %}
        <div class="card"
             data-topic="{{ topic }}"
             data-level="{{ item.level }}"
             data-qid="{{ item.qid }}"
             data-done="{{ '1' if st else '0' }}"
             data-ans="{{ item.ans }}">
          <div class="meta">
            <span class="topic-tag">{{ topic }}</span>
            <span class="lv lv-{{ item.level }}">{{ item.level }}</span>
            {% if st %}
              <span class="{{ 'done-ok' if st['c'] else 'done-bad' }}">{{ 'Correct' if st['c'] else 'Attempted' }}</span>
            {% endif %}
          </div>
          <div class="qtext">{{ item.q }}</div>
          {% for o in item.options %}
            {% set is_corr = (loop.index0 == item.ans) %}
            {% set picked_wrong = (st and st['choice'] == loop.index0 and not is_corr) %}
            <button class="opt{{ ' correct' if (st and is_corr) else (' wrong' if picked_wrong else '') }}"
                    data-i="{{ loop.index0 }}"
                    data-correct="{{ '1' if is_corr else '0' }}"
                    {% if st or staff_preview %}disabled{% endif %}>{{ o }}</button>
          {% endfor %}
          <button class="link" type="button">Show Answer &amp; Steps</button>
          <div class="steps">
            <div class="ans-line">Answer: {{ item.options[item.ans] }}</div>
            <b>Step by step:</b>
            <ol>{% for s in item.steps %}<li>{{ s }}</li>{% endfor %}</ol>
          </div>
        </div>
        {% endfor %}
      {% endfor %}
    </div>

    <div style="text-align:center;margin-top:18px">
      <button class="btn" id="more">Show more questions</button>
    </div>
  </main>
</div>

<script>
var PAGE = 12, topic = 'All', level = 'All', hideDone = false, qText = '', shown = PAGE;
var list = document.getElementById('list');
var isPreview = {{ 'true' if staff_preview else 'false' }};

function cards() { return Array.prototype.slice.call(list.children); }

function render() {
  var match = cards().filter(function (c) {
    if (topic !== 'All' && c.dataset.topic !== topic) return false;
    if (level !== 'All' && c.dataset.level !== level) return false;
    if (hideDone && c.dataset.done === '1') return false;
    if (qText && c.textContent.toLowerCase().indexOf(qText) === -1) return false;
    return true;
  });
  cards().forEach(function (c) { c.style.display = 'none'; });
  match.slice(0, shown).forEach(function (c) { c.style.display = 'block'; });
  document.getElementById('count').textContent =
    'Showing ' + Math.min(shown, match.length) + ' of ' + match.length + ' questions';
  document.getElementById('more').style.display = match.length > shown ? 'inline-block' : 'none';
}

function setupTabs(id, setter) {
  var box = document.getElementById(id);
  box.querySelectorAll('.tab').forEach(function (t) {
    t.addEventListener('click', function () {
      box.querySelectorAll('.tab').forEach(function (x) { x.classList.remove('active'); });
      t.classList.add('active');
      setter(t.dataset.v);
      shown = PAGE;
      render();
    });
  });
}
setupTabs('topics', function (v) { topic = v; });
setupTabs('levels', function (v) { level = v; });

document.getElementById('search').addEventListener('input', function (e) {
  qText = e.target.value.trim().toLowerCase();
  shown = PAGE;
  render();
});

document.getElementById('unattemptedOnly').addEventListener('click', function () {
  hideDone = !hideDone;
  this.classList.toggle('active', hideDone);
  this.textContent = hideDone ? 'Showing Unattempted' : 'Hide Attempted';
  shown = PAGE;
  render();
});

document.getElementById('more').addEventListener('click', function () {
  shown += PAGE;
  render();
});

document.getElementById('shuffle').addEventListener('click', function () {
  var arr = cards();
  for (var i = arr.length - 1; i > 0; i--) {
    var j = Math.floor(Math.random() * (i + 1));
    var t = arr[i]; arr[i] = arr[j]; arr[j] = t;
  }
  arr.forEach(function (c) { list.appendChild(c); });
  shown = PAGE;
  render();
});

function saveAnswer(card, choice) {
  if (isPreview) return;
  fetch('/placement-submit', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({qid: card.dataset.qid, choice: choice})
  }).then(function (r) { return r.json(); }).then(function (d) {
    if (!d.ok) return;
    document.getElementById('pAtt').textContent = d.attempted;
    document.getElementById('pCor').textContent = d.correct;
    document.getElementById('pAcc').textContent = (d.attempted ? Math.round(d.correct * 100 / d.attempted) : 0) + '%';
    document.getElementById('pFill').style.width = (d.attempted * 100 / (d.total || 1)) + '%';
  }).catch(function () {});
}

cards().forEach(function (card) {
  var steps = card.querySelector('.steps');
  var link = card.querySelector('.link');
  card.querySelectorAll('.opt').forEach(function (btn) {
    btn.addEventListener('click', function () {
      if (isPreview || btn.disabled) return;
      card.querySelectorAll('.opt').forEach(function (b) {
        if (b.dataset.correct === '1') b.classList.add('correct');
        b.disabled = true;
      });
      var isOk = btn.dataset.correct === '1';
      if (!isOk) btn.classList.add('wrong');
      card.dataset.done = '1';
      var meta = card.querySelector('.meta');
      if (meta && !meta.querySelector('.done-ok,.done-bad')) {
        var bdg = document.createElement('span');
        bdg.className = isOk ? 'done-ok' : 'done-bad';
        bdg.textContent = isOk ? 'Correct' : 'Attempted';
        meta.appendChild(bdg);
      }
      // Keep Answer & Steps hidden until user taps "Show Answer & Steps"
      saveAnswer(card, parseInt(btn.dataset.i, 10));
    });
  });
  link.addEventListener('click', function () {
    var open = steps.classList.toggle('show');
    link.textContent = open ? 'Hide Answer & Steps' : 'Show Answer & Steps';
  });
});

render();
</script>
</body>
</html>
"""

STAFF_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Placement Progress - EduTrack</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background: #f4f5fa; color: #1d1d2b; }
  .bar { height: 58px; background: #534ab7; color: #fff; padding: 0 24px; display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  .bar b { font-size: 18px; }
  .wrap { padding: 20px 24px; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .stat { background: #fff; border: 1px solid #e4e6ef; border-radius: 12px; padding: 14px 16px; }
  .stat small { color: #6b6f80; font-size: 13px; }
  .stat b { display: block; font-size: 24px; margin-top: 2px; color: #1a1f6b; }
  .top { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 12px; }
  .top input { padding: 9px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px; min-width: 240px; background: #fff; }
  .sum { color: #475569; font-size: 14px; }
  .card { background: #fff; border: 1px solid #e4e6ef; border-radius: 14px; overflow-x: auto; }
  table { border-collapse: collapse; width: 100%; min-width: 720px; font-size: 14px; }
  th { background: #f0f1f6; color: #374151; text-align: left; padding: 12px; font-weight: 600; }
  td { padding: 12px; border-top: 1px solid #e4e6ef; vertical-align: top; }
  .track { height: 8px; background: #e2e8f0; border-radius: 4px; width: 120px; margin-top: 4px; overflow: hidden; }
  .fill { height: 8px; background: #16a34a; border-radius: 4px; }
  .muted { color: #64748b; font-size: 12px; }
  details summary { cursor: pointer; color: #4f46e5; font-size: 12px; font-weight: 600; margin-top: 4px; }
  .tp { margin: 6px 0 0; padding-left: 16px; font-size: 12px; color: #374151; }
  .tag { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .tag-on { background: #dcfce7; color: #166534; }
  .tag-off { background: #f1f5f9; color: #64748b; }
  .empty { padding: 30px; text-align: center; color: #64748b; }
</style>
</head>
<body>
<div class="bar">
  <b>EduTrack &middot; Placement Practice Progress</b>
  <a href="{{ back_url or '/staff-dashboard' }}" class="edu-back-btn">&larr; Back</a>
</div>
<div class="wrap">
  <div class="stats">
    <div class="stat"><small>My Mentees</small><b>{{ rows|length }}</b></div>
    <div class="stat"><small>Started Practising</small><b>{{ started }}</b></div>
    <div class="stat"><small>Total Attempted</small><b>{{ total_att }}</b></div>
    <div class="stat"><small>Avg Accuracy</small><b>{{ avg_acc }}%</b></div>
  </div>

  <div class="top">
    <input id="q" placeholder="Search mentee name or email">
    <span class="sum">{{ topic_count }} topics &middot; {{ total }} questions available (incl. DSA, DBMS, OS, Networks, OOP, Reasoning &amp; Aptitude)</span>
  </div>

  <div class="card">
    {% if rows %}
    <table id="t">
      <thead>
        <tr>
          <th>Student</th>
          <th>Status</th>
          <th>Completed</th>
          <th>Attempted</th>
          <th>Correct</th>
          <th>Accuracy</th>
          <th>Easy / Med / Hard</th>
          <th>Last Active</th>
        </tr>
      </thead>
      <tbody>
        {% for r in rows %}
        <tr>
          <td>
            <b>{{ r.name }}</b>
            <div class="muted">{{ r.email }}</div>
            {% if r.tp %}
            <details>
              <summary>Topic-wise ({{ r.tp|length }} topics)</summary>
              <ul class="tp">
                {% for t, v in r.tp %}
                <li>{{ t }}: <b>{{ v[1] }}/{{ v[0] }}</b> correct</li>
                {% endfor %}
              </ul>
            </details>
            {% endif %}
          </td>
          <td>
            <span class="tag {{ 'tag-on' if r.att > 0 else 'tag-off' }}">
              {{ 'Practising' if r.att > 0 else 'Not Started' }}
            </span>
          </td>
          <td>
            {{ r.done }}%
            <div class="track"><div class="fill" style="width:{{ r.done }}%"></div></div>
          </td>
          <td><b>{{ r.att }}</b> / {{ total }}</td>
          <td>{{ r.cor }}</td>
          <td>{{ r.acc }}%</td>
          <td>{{ r.lv['Easy'] }} / {{ r.lv['Medium'] }} / {{ r.lv['Hard'] }}</td>
          <td class="muted">{{ r.last or '-' }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
    {% else %}
    <div class="empty">No mentees assigned yet. Click <b>+ Add Mentees</b> on the Staff Dashboard first.</div>
    {% endif %}
  </div>
</div>
<script>
var q = document.getElementById('q');
q.addEventListener('input', function () {
  var v = q.value.toLowerCase();
  document.querySelectorAll('#t tbody tr').forEach(function (tr) {
    tr.style.display = tr.textContent.toLowerCase().indexOf(v) > -1 ? '' : 'none';
  });
});
</script>
</body>
</html>
"""


def register(app, nav_items=None, nav_css=""):
    @app.route("/student-placement")
    def student_placement():
        uid = app_db.active_student_id()
        if not uid:
            if session.get("role") == "staff":
                return redirect("/staff-dashboard")
            return redirect("/student-login")
        conn = app_db.get_conn()
        try:
            rows = conn.execute(
                "SELECT qid, choice, is_correct FROM placement_progress WHERE user_id = ?",
                (uid,),
            ).fetchall()
        finally:
            conn.close()
        valid_rows = [r for r in rows if r["qid"] in META]
        done = {
            r["qid"]: {"choice": int(r["choice"]), "c": int(r["is_correct"])}
            for r in valid_rows
        }
        att, cor = _stats(valid_rows)
        return render_template_string(
            PLACEMENT_HTML,
            data=DATA,
            topic_counts=TOPIC_COUNTS,
            done=done,
            att=att,
            cor=cor,
            total=TOTAL,
            staff_preview=app_db.is_staff_preview(),
        )

    @app.route("/placement-submit", methods=["POST"])
    def placement_submit():
        if app_db.is_staff_preview():
            return jsonify(ok=False, error="read-only preview"), 403
        if session.get("role") != "student" or not session.get("user_id"):
            return jsonify(ok=False, error="not logged in"), 401
        uid = session["user_id"]
        p = request.get_json(silent=True) or {}
        qid = p.get("qid")
        choice = p.get("choice")
        if qid not in ANS or not isinstance(choice, int):
            return jsonify(ok=False, error="bad request"), 400
        topic, level = META[qid]
        is_correct = 1 if choice == ANS[qid] else 0
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = app_db.get_conn()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO placement_progress (user_id, qid, topic, level, choice, is_correct, answered_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (user_id, qid) DO NOTHING",
                    (uid, qid, topic, level, choice, is_correct, now_str),
                )
            rows = conn.execute(
                "SELECT qid, is_correct FROM placement_progress WHERE user_id = ?",
                (uid,),
            ).fetchall()
        finally:
            conn.close()
        att, cor = _stats([r for r in rows if r["qid"] in META])
        app_db.publish_realtime("staff", "placement_updated", "Placement practice updated", student_id=uid)
        return jsonify(ok=True, attempted=att, correct=cor, total=TOTAL)

    @app.route("/staff-placement")
    def staff_placement():
        if session.get("role") != "staff":
            return redirect("/staff-login")
        mentor_id = session["user_id"]
        raw_sid = request.args.get("student_id", "").strip()
        back_url = "/staff-dashboard"
        conn = app_db.get_conn()
        try:
            if raw_sid.isdigit():
                ok_mentee = conn.execute(
                    "SELECT 1 FROM users WHERE id = ? AND role = 'student' AND mentor_id = ?",
                    (int(raw_sid), mentor_id),
                ).fetchone()
                if ok_mentee:
                    back_url = f"/edit-student/{raw_sid}"
            mentees = conn.execute(
                "SELECT id, name, email FROM users WHERE role = 'student' AND mentor_id = ? ORDER BY name",
                (mentor_id,),
            ).fetchall()
            prog_rows = conn.execute(
                "SELECT p.user_id, p.qid, p.topic, p.level, p.is_correct, p.answered_at "
                "FROM placement_progress p "
                "JOIN users u ON u.id = p.user_id "
                "WHERE u.role = 'student' AND u.mentor_id = ?",
                (mentor_id,),
            ).fetchall()
        finally:
            conn.close()

        by_user = {}
        for pr in prog_rows:
            if pr["qid"] in META:
                by_user.setdefault(int(pr["user_id"]), []).append(pr)

        rows = []
        total_att = 0
        total_cor = 0
        started = 0
        for m in mentees:
            uid = int(m["id"])
            items = by_user.get(uid, [])
            att = len(items)
            cor = sum(int(x["is_correct"]) for x in items)
            lv = {"Easy": 0, "Medium": 0, "Hard": 0}
            tp = {}
            last = ""
            for x in items:
                topic, level = META[x["qid"]]
                lv[level] = lv.get(level, 0) + 1
                t = tp.setdefault(topic, [0, 0])
                t[0] += 1
                t[1] += int(x["is_correct"])
                if (x["answered_at"] or "") > last:
                    last = x["answered_at"]
            if att > 0:
                started += 1
            total_att += att
            total_cor += cor
            rows.append({
                "id": uid,
                "name": m["name"],
                "email": m["email"],
                "att": att,
                "cor": cor,
                "acc": round(cor * 100 / att) if att else 0,
                "done": round(att * 100 / TOTAL, 1) if TOTAL else 0,
                "lv": lv,
                "tp": sorted(tp.items()),
                "last": last,
            })
        rows.sort(key=lambda r: (-r["att"], r["name"].lower()))
        avg_acc = round(total_cor * 100 / total_att) if total_att else 0
        return render_template_string(
            STAFF_HTML,
            rows=rows,
            total=TOTAL,
            topic_count=len(DATA),
            started=started,
            total_att=total_att,
            avg_acc=avg_acc,
            back_url=back_url,
        )
