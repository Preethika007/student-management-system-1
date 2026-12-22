import hashlib
import json
import os
import re
import threading
from datetime import datetime

from flask import render_template_string, request, session, jsonify
from placement_data import QUESTIONS

_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'placement_progress.json')
_LOCK = threading.Lock()

# ---- If tracking does not work, change these key names to match your login code ----
STUDENT_KEYS = ('student_email', 'email', 'student_id', 'user_email', 'username', 'user')
STUDENT_NAME_KEYS = ('student_name', 'name')
STAFF_KEYS = ('staff_email', 'staff_id', 'staff', 'staff_name')
# ------------------------------------------------------------------------------------


def _qid(topic, q):
    return hashlib.md5((topic + '|' + q).encode('utf-8')).hexdigest()[:12]


DATA = {}
META = {}
ANS = {}
for _topic, _items in QUESTIONS.items():
    DATA[_topic] = []
    for _it in _items:
        _d = dict(_it)
        _d['qid'] = _qid(_topic, _it['q'])
        _d['level'] = _it.get('level') or 'Medium'
        DATA[_topic].append(_d)
        META[_d['qid']] = (_topic, _d['level'])
        ANS[_d['qid']] = _d['ans']
TOTAL = len(META)


def _load():
    try:
        with open(_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(db):
    tmp = _FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(db, f)
    os.replace(tmp, _FILE)


def _who():
    for k in STUDENT_KEYS:
        v = session.get(k)
        if v and isinstance(v, str):
            name = None
            for nk in STUDENT_NAME_KEYS:
                if session.get(nk):
                    name = session.get(nk)
                    break
            return v, name or v
    return None, None


def _is_staff():
    return any(session.get(k) for k in STAFF_KEYS) or session.get('role') == 'staff'


def _stats(answers):
    att = len(answers)
    cor = sum(a['c'] for a in answers.values())
    return att, cor


PLACEMENT_HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Placement Practice</title>
<style>
body{font-family:Arial,sans-serif;background:#eef2ff;margin:0;display:flex;min-height:100vh}
nav{flex:0 0 112px;width:112px;background:#6d46a8;padding-top:14px;position:sticky;top:0;height:100vh;overflow-y:auto}
nav a{display:flex;flex-direction:column;align-items:center;gap:4px;padding:12px 4px;color:#fff;font-size:12px;text-align:center}
nav a span{font-size:22px;line-height:1}
nav a:hover,nav a.active{background:rgba(255,255,255,.2)}
.main{flex:1;min-width:0;padding:20px 24px}
h2{color:#1e3a8a;margin:8px 0}
a{color:#1e3a8a;text-decoration:none}
.label{font-size:12px;color:#64748b;margin-top:10px}
#list{display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:16px;align-items:start}
@media(max-width:600px){ #list{grid-template-columns:1fr} }
.tabs{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0}
.tab{padding:7px 14px;border:none;border-radius:20px;background:#fff;color:#1e3a8a;cursor:pointer;font-size:14px}
.tab.active{background:#1e3a8a;color:#fff}
.bar{display:flex;align-items:center;gap:12px;margin:14px 0;color:#475569;font-size:14px}
.btn{padding:7px 14px;border:1px solid #1e3a8a;border-radius:8px;background:#fff;color:#1e3a8a;cursor:pointer;font-size:14px}
.prog{background:#fff;border-radius:12px;padding:12px 16px;margin:10px 0;color:#1e3a8a}
.prog small{color:#64748b}
.track{height:8px;background:#e2e8f0;border-radius:4px;margin-top:8px}
.fill{height:8px;background:#16a34a;border-radius:4px}
.card{background:#fff;border-radius:12px;padding:16px;margin:0}
.meta{display:flex;align-items:center;gap:8px;font-size:12px;color:#64748b}
.lv{padding:2px 8px;border-radius:10px;font-size:11px}
.lv-Easy{background:#dcfce7;color:#14532d}
.lv-Medium{background:#fef3c7;color:#78350f}
.lv-Hard{background:#fee2e2;color:#7f1d1d}
.done{padding:2px 8px;border-radius:10px;font-size:11px;background:#e0e7ff;color:#1e3a8a}
.opt{display:block;width:100%;text-align:left;padding:10px;margin-top:8px;border:1px solid #cbd5e1;border-radius:8px;background:#fff;color:#111;cursor:pointer;font-size:15px}
.opt:disabled{color:#111;cursor:default}
.opt.correct{background:#dcfce7;border-color:#16a34a}
.opt.wrong{background:#fee2e2;border-color:#dc2626}
.steps{display:none;background:#f1f5f9;border-radius:8px;padding:10px 14px;margin-top:10px}
.steps.show{display:block}
.steps li{margin:4px 0}
.link{background:none;border:none;color:#2563eb;cursor:pointer;margin-top:10px;padding:0;font-size:14px}
</style>
{{ nav_css|safe }}
</head>
<body>
{% if nav %}
<nav>
  {% for label, icon, href in nav %}
  <a href="{{ href }}" class="{{ 'active' if href == '/student-placement' else '' }}"><span>{{ icon }}</span>{{ label }}</a>
  {% endfor %}
</nav>
{% endif %}
<div class="main">
<h2>Placement Practice</h2>

{% if tracking %}
<div class="prog">
  <b>Your progress:</b>
  <span id="pAtt">{{ att }}</span> of {{ total }} attempted &middot;
  <span id="pCor">{{ cor }}</span> correct
  <div class="track"><div class="fill" id="pFill" style="width:{{ (att * 100 / total)|round(1) }}%"></div></div>
</div>
{% else %}
<div class="prog"><small>Login details not found, so your progress is not being saved.</small></div>
{% endif %}

<div class="label">Topic</div>
<div class="tabs" id="topics">
  <button class="tab active" data-v="All">All</button>
  {% for topic in data %}
  <button class="tab" data-v="{{ topic }}">{{ topic }}</button>
  {% endfor %}
</div>

<div class="label">Level</div>
<div class="tabs" id="levels">
  <button class="tab active" data-v="All">All levels</button>
  <button class="tab" data-v="Easy">Easy</button>
  <button class="tab" data-v="Medium">Medium</button>
  <button class="tab" data-v="Hard">Hard</button>
</div>

<div class="bar">
  <span id="count"></span>
  <button class="btn" id="shuffle">Shuffle</button>
</div>

<div id="list">
{% for topic, items in data.items() %}
  {% for item in items %}
  {% set st = done.get(item.qid) %}
  <div class="card" data-topic="{{ topic }}" data-level="{{ item.level }}" data-qid="{{ item.qid }}" data-done="{{ '1' if st else '0' }}">
    <div class="meta"><span>{{ topic }}</span><span class="lv lv-{{ item.level }}">{{ item.level }}</span>
      {% if st %}<span class="done">Attempted</span>{% endif %}</div>
    <p><b>{{ item.q }}</b></p>
    {% for o in item.options %}
      <button class="opt" data-i="{{ loop.index0 }}" data-correct="{{ '1' if loop.index0 == item.ans else '0' }}">{{ o }}</button>
    {% endfor %}
    <button class="link">Show steps</button>
    <div class="steps"><b>Step by step:</b>
      <ol>{% for s in item.steps %}<li>{{ s }}</li>{% endfor %}</ol>
    </div>
  </div>
  {% endfor %}
{% endfor %}
</div>

<button class="btn" id="more" style="margin-bottom:30px">Show more</button>

<script>
var PAGE = 10, topic = 'All', level = 'All', shown = PAGE, TOTAL = {{ total }};
var list = document.getElementById('list');

function cards() { return Array.prototype.slice.call(list.children); }

function render() {
  var match = cards().filter(function (c) {
    return (topic === 'All' || c.dataset.topic === topic) &&
           (level === 'All' || c.dataset.level === level);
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
  fetch('/placement-submit', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({qid: card.dataset.qid, choice: choice})
  }).then(function (r) { return r.json(); }).then(function (d) {
    if (!d.ok) return;
    var a = document.getElementById('pAtt');
    if (!a) return;
    a.textContent = d.attempted;
    document.getElementById('pCor').textContent = d.correct;
    document.getElementById('pFill').style.width = (d.attempted * 100 / d.total) + '%';
  }).catch(function () {});
}

cards().forEach(function (card) {
  var steps = card.querySelector('.steps');
  card.querySelectorAll('.opt').forEach(function (btn) {
    btn.addEventListener('click', function () {
      card.querySelectorAll('.opt').forEach(function (b) {
        if (b.dataset.correct === '1') b.classList.add('correct');
        b.disabled = true;
      });
      if (btn.dataset.correct === '0') btn.classList.add('wrong');
      steps.classList.add('show');
      saveAnswer(card, parseInt(btn.dataset.i, 10));
    });
  });
  card.querySelector('.link').addEventListener('click', function () {
    steps.classList.toggle('show');
  });
});

render();
</script>
</div>
</body>
</html>
"""

STAFF_HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Placement Progress</title>
<style>
body{font-family:Arial,sans-serif;background:#eef2ff;margin:0;padding:20px}
h2{color:#1e3a8a;margin:8px 0}
a{color:#1e3a8a;text-decoration:none}
.top{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:12px 0}
.top input{padding:8px 12px;border:1px solid #cbd5e1;border-radius:8px;font-size:14px;min-width:220px}
.sum{color:#475569;font-size:14px}
.wrap{background:#fff;border-radius:12px;padding:8px 16px;overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:680px}
th{background:#1e3a8a;color:#fff;text-align:left;padding:10px;font-size:13px}
th:first-child{border-radius:8px 0 0 0}
th:last-child{border-radius:0 8px 0 0}
td{padding:10px;border-bottom:1px solid #e5e7eb;font-size:14px;vertical-align:top}
.track{height:8px;background:#e2e8f0;border-radius:4px;width:120px}
.fill{height:8px;background:#16a34a;border-radius:4px}
.muted{color:#64748b;font-size:12px}
details summary{cursor:pointer;color:#2563eb;font-size:13px}
.tp{margin:6px 0 0;padding-left:16px;font-size:13px}
.empty{padding:30px;text-align:center;color:#64748b}
</style>
</head>
<body>
<a href="/staff-dashboard">&larr; Back</a>
<h2>Placement Practice Progress</h2>
<div class="top">
  <input id="q" placeholder="Search student name or email">
  <span class="sum">{{ rows|length }} students practised &middot; {{ total }} questions available</span>
</div>
<div class="wrap">
{% if rows %}
<table id="t">
  <tr><th>Student</th><th>Completed</th><th>Attempted</th><th>Correct</th><th>Accuracy</th><th>Easy / Med / Hard</th><th>Last active</th></tr>
  {% for r in rows %}
  <tr>
    <td><b>{{ r.name }}</b><div class="muted">{{ r.email }}</div>
      <details><summary>Topic-wise</summary>
        <ul class="tp">{% for t, v in r.tp %}<li>{{ t }}: {{ v[1] }}/{{ v[0] }} correct</li>{% endfor %}</ul>
      </details></td>
    <td>{{ r.done }}%<div class="track"><div class="fill" style="width:{{ r.done }}%"></div></div></td>
    <td>{{ r.att }} / {{ total }}</td>
    <td>{{ r.cor }}</td>
    <td>{{ r.acc }}%</td>
    <td>{{ r.lv['Easy'] }} / {{ r.lv['Medium'] }} / {{ r.lv['Hard'] }}</td>
    <td class="muted">{{ r.last }}</td>
  </tr>
  {% endfor %}
</table>
{% else %}
<div class="empty">No student has started practising yet.</div>
{% endif %}
</div>
<script>
var q = document.getElementById('q');
q.addEventListener('input', function () {
  var v = q.value.toLowerCase();
  document.querySelectorAll('#t tr').forEach(function (tr, i) {
    if (i === 0) return;
    tr.style.display = tr.textContent.toLowerCase().indexOf(v) > -1 ? '' : 'none';
  });
});
</script>
</body>
</html>
"""


def _nav(items):
    out, seen = [], set()
    for it in items or []:
        try:
            label, icon, href = it[0], it[1], it[2]
        except (IndexError, TypeError):
            continue
        if (label, href) in seen:
            continue
        seen.add((label, href))
        out.append((label, icon, href))
    return out


_EVENTS_LINK = re.compile(r"""<a\b[^>]*href=["']/events[^"']*["'][^>]*>.*?</a>""", re.S | re.I)


_JS_ADD = """<script>
(function () {
  function walk(n) {
    if (n.nodeType === 3) { n.nodeValue = n.nodeValue.replace('Events', 'Placement'); return; }
    for (var i = 0; i < n.childNodes.length; i++) walk(n.childNodes[i]);
  }
  function add() {
    if (document.querySelector('a[href="/student-placement"]')) return true;
    var e = document.querySelector('a[href^="/events"]');
    if (!e) return false;
    var t = e.closest('li') || e;
    var c = t.cloneNode(true);
    var a = c.tagName === 'A' ? c : c.querySelector('a');
    if (!a) return false;
    a.setAttribute('href', '/student-placement');
    a.removeAttribute('onclick');
    a.classList.remove('active');
    var ic = a.querySelector('span, i');
    if (ic && ic.textContent.trim().length <= 4) ic.textContent = '\\uD83C\\uDFAF';
    walk(a);
    t.parentNode.insertBefore(c, t.nextSibling);
    return true;
  }
  function run() {
    add();
    setTimeout(add, 300);
    setTimeout(add, 1200);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
  else run();
})();
</script>"""


def _add_placement_link(response):
    """Copy the Events link of the student sidebar and add a Placement link next to it."""
    try:
        if response.status_code != 200 or response.mimetype != 'text/html' or response.direct_passthrough:
            return response
        html = response.get_data(as_text=True)
        if 'href="/student-placement"' in html or "href='/student-placement'" in html:
            return response
        if '/events' not in html.lower():
            return response
        m = _EVENTS_LINK.search(html)
        if m:
            link = m.group(0)
            link = re.sub(r"""href=(["'])/events[^"']*\1""", 'href="/student-placement"', link, count=1)
            link = re.sub(r'(<span\b[^>]*>)(.*?)(</span>)', lambda s: s.group(1) + '\U0001F3AF' + s.group(3),
                          link, count=1, flags=re.S)
            link = link.replace('Events', 'Placement')
            html = html[:m.end()] + link + html[m.end():]
        i = html.lower().rfind('</body>')
        if i != -1:
            html = html[:i] + _JS_ADD + html[i:]
        response.set_data(html)
    except Exception as e:
        print('placement link error:', e)
    return response


def register(app, nav_items=None, nav_css=''):
    # index 0 = runs last, so it sees the final sidebar html
    app.after_request_funcs.setdefault(None, []).insert(0, _add_placement_link)

    @app.route('/student-placement')
    def student_placement():
        key, _ = _who()
        done, att, cor = {}, 0, 0
        if key:
            done = _load().get(key, {}).get('answers', {})
            att, cor = _stats({k: v for k, v in done.items() if k in META})
        return render_template_string(PLACEMENT_HTML, data=DATA, done=done, att=att, cor=cor,
                                      total=TOTAL, tracking=bool(key),
                                      nav=_nav(nav_items), nav_css=nav_css)

    @app.route('/placement-submit', methods=['POST'])
    def placement_submit():
        key, name = _who()
        if not key:
            return jsonify(ok=False, error='not logged in'), 401
        p = request.get_json(silent=True) or {}
        qid = p.get('qid')
        choice = p.get('choice')
        if qid not in ANS or not isinstance(choice, int):
            return jsonify(ok=False, error='bad request'), 400
        with _LOCK:
            db = _load()
            rec = db.setdefault(key, {'name': name, 'answers': {}})
            rec['name'] = name
            if qid not in rec['answers']:
                rec['answers'][qid] = {'c': 1 if choice == ANS[qid] else 0,
                                       't': datetime.now().isoformat(timespec='seconds')}
            _save(db)
            att, cor = _stats({k: v for k, v in rec['answers'].items() if k in META})
        return jsonify(ok=True, attempted=att, correct=cor, total=TOTAL)

    @app.route('/staff-placement')
    def staff_placement():
        if not _is_staff():
            return 'Access denied. Please login as staff.', 403
        rows = []
        for key, rec in _load().items():
            att = cor = 0
            lv = {'Easy': 0, 'Medium': 0, 'Hard': 0}
            tp = {}
            last = ''
            for qid, a in rec.get('answers', {}).items():
                if qid not in META:
                    continue
                topic, level = META[qid]
                att += 1
                cor += a['c']
                lv[level] += 1
                t = tp.setdefault(topic, [0, 0])
                t[0] += 1
                t[1] += a['c']
                last = max(last, a['t'])
            rows.append({'email': key, 'name': rec.get('name') or key, 'att': att, 'cor': cor,
                         'acc': round(cor * 100 / att) if att else 0,
                         'done': round(att * 100 / TOTAL, 1), 'lv': lv,
                         'tp': sorted(tp.items()), 'last': last.replace('T', ' ')})
        rows.sort(key=lambda r: -r['att'])
        return render_template_string(STAFF_HTML, rows=rows, total=TOTAL)