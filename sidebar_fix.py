"""Canonical fixed-size left sidebar injected server-side across ALL student pages."""
import re
from flask import request

STUDENT_PAGES = (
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

NAV_ITEMS = [
    ("Home", "&#127968;", "/student-home"),
    ("Dashboard", "&#128202;", "/student-dashboard"),
    ("Attendance", "&#128197;", "/attendance"),
    ("Marks", "&#127891;", "/marks"),
    ("Certificates", "&#127942;", "/certificates"),
    ("Internship", "&#128188;", "/internships"),
    ("Fees", "&#128176;", "/fees_feedback"),
    ("Feedback", "&#128172;", "/teacher-feedback"),
    ("Leave", "&#128221;", "/leave"),
    ("Exams", "&#128203;", "/exam_schedule"),
    ("Hall Ticket", "&#127915;", "/exam_schedule#hall"),
    ("Events", "&#127881;", "/events"),
    ("Placement", "&#127919;", "/student-placement"),
]

UNIFIED_CSS = """<style id="edutrack-unified-sidebar-css">
html, body {
  width: 100% !important;
  min-height: 100vh !important;
  margin: 0 !important;
  padding: 0 !important;
  overflow-x: hidden !important;
  box-sizing: border-box !important;
}
header, .topbar {
  width: 100% !important;
  height: 58px !important;
  min-height: 58px !important;
  padding: 0 20px !important;
  display: flex !important;
  align-items: center !important;
  justify-content: space-between !important;
  background: #1a1f6b !important;
  color: #fff !important;
  font-family: Arial, sans-serif !important;
  font-size: 19px !important;
  font-weight: 700 !important;
  position: sticky !important;
  top: 0 !important;
  z-index: 200 !important;
  box-sizing: border-box !important;
}
.layout {
  display: block !important;
  width: 100% !important;
  min-height: calc(100vh - 58px) !important;
  box-sizing: border-box !important;
}
nav#edutrack-nav {
  position: fixed !important;
  top: 58px !important;
  bottom: 0 !important;
  left: 0 !important;
  width: 116px !important;
  min-width: 116px !important;
  max-width: 116px !important;
  background: #6d46a8 !important;
  padding: 12px 0 18px !important;
  margin: 0 !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  z-index: 150 !important;
  display: flex !important;
  flex-direction: column !important;
  align-items: stretch !important;
  text-align: center !important;
  box-sizing: border-box !important;
  font-family: Arial, sans-serif !important;
}
nav#edutrack-nav .brand {
  color: #fff !important;
  font-weight: 700 !important;
  font-size: 12px !important;
  letter-spacing: 1.5px !important;
  padding: 0 4px 12px !important;
  margin: 0 12px 6px !important;
  border-bottom: 1px solid rgba(255,255,255,.3) !important;
  flex-shrink: 0 !important;
}
nav#edutrack-nav a {
  display: flex !important;
  flex-direction: column !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 2px !important;
  width: 100% !important;
  height: 52px !important;
  min-height: 52px !important;
  padding: 5px 4px !important;
  margin: 0 !important;
  color: #fff !important;
  text-decoration: none !important;
  font-family: Arial, sans-serif !important;
  font-size: 11px !important;
  line-height: 1.15 !important;
  font-weight: 400 !important;
  box-sizing: border-box !important;
  flex-shrink: 0 !important;
  transition: background .12s !important;
}
nav#edutrack-nav a .ico {
  display: block !important;
  font-size: 18px !important;
  line-height: 1.1 !important;
  margin: 0 !important;
}
nav#edutrack-nav a:hover {
  background: rgba(255,255,255,.15) !important;
}
nav#edutrack-nav a.on {
  background: #fbc531 !important;
  color: #1f2937 !important;
  font-weight: 700 !important;
}
main, main.content {
  margin-left: 116px !important;
  width: calc(100% - 116px) !important;
  max-width: none !important;
  min-width: 0 !important;
  min-height: calc(100vh - 58px) !important;
  box-sizing: border-box !important;
}
main .card, main .panel {
  max-width: 100% !important;
  overflow-x: auto;
}
@media (max-width: 700px) {
  header, .topbar {
    padding: 0 14px !important;
    font-size: 16px !important;
  }
  nav#edutrack-nav {
    position: sticky !important;
    top: 58px !important;
    bottom: auto !important;
    width: 100% !important;
    min-width: 100% !important;
    max-width: 100% !important;
    flex-direction: row !important;
    overflow-x: auto !important;
    overflow-y: hidden !important;
    padding: 0 !important;
    -webkit-overflow-scrolling: touch !important;
  }
  nav#edutrack-nav .brand { display: none !important; }
  nav#edutrack-nav a {
    width: 74px !important;
    min-width: 74px !important;
    height: 52px !important;
    min-height: 52px !important;
    font-size: 10px !important;
  }
  main, main.content {
    margin-left: 0 !important;
    width: 100% !important;
    padding: 12px !important;
  }
  .grid:not(.cal-grid) {
    grid-template-columns: 1fr !important;
  }
  .cal-grid {
    grid-template-columns: repeat(7, 1fr) !important;
  }
  table {
    font-size: 13px !important;
  }
  .hc-line {
    flex-wrap: wrap !important;
    gap: 8px !important;
  }
  .rings {
    grid-template-columns: repeat(2, 1fr) !important;
    gap: 10px !important;
  }
}
</style>"""

HASH_SYNC_JS = """<script id="edutrack-nav-sync">
(function(){
  function syncNav(){
    var nav = document.getElementById('edutrack-nav');
    if (!nav) return;
    if (location.pathname !== '/exam_schedule') return;
    var isHall = location.hash === '#hall';
    var ex = document.getElementById('nav-exams');
    var ht = document.getElementById('nav-hall');
    if (ex) ex.classList.toggle('on', !isHall);
    if (ht) ht.classList.toggle('on', isHall);
  }
  window.addEventListener('hashchange', syncNav);
  syncNav();
})();
</script>"""


def build_nav_html(path):
    links = []
    for label, icon, href in NAV_ITEMS:
        nid = ""
        cls = ""
        if label == "Exams":
            nid = ' id="nav-exams"'
            if path == "/exam_schedule":
                cls = ' class="on"'
        elif label == "Hall Ticket":
            nid = ' id="nav-hall"'
        elif href == path:
            cls = ' class="on"'
        links.append(
            f'<a href="{href}"{nid}{cls}><span class="ico">{icon}</span>{label}</a>'
        )
    return '<nav id="edutrack-nav"><div class="brand">EDUTRACK</div>' + "".join(links) + "</nav>"


_SIDEBAR_RE = re.compile(
    r'<(?:nav|aside)\b[^>]*>.*?</(?:nav|aside)>',
    re.S | re.I,
)


UNIFIED_BACK_CSS = """<style id="edutrack-back-btn-css">
.edu-back-btn {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 6px !important;
  padding: 7px 16px !important;
  border-radius: 8px !important;
  background: #ffffff !important;
  color: #1a1f6b !important;
  border: 1px solid #d1d5db !important;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif !important;
  font-size: 14px !important;
  font-weight: 700 !important;
  line-height: 1.2 !important;
  text-decoration: none !important;
  white-space: nowrap !important;
  box-shadow: 0 1px 2px rgba(0,0,0,.08) !important;
  cursor: pointer !important;
  transition: background .15s !important;
}
.edu-back-btn:hover {
  background: #eef2ff !important;
  color: #1a1f6b !important;
}
</style>"""


def setup(app):
    @app.after_request
    def inject_unified_back_css(resp):
        if (
            resp.status_code != 200
            or resp.mimetype != "text/html"
            or resp.direct_passthrough
            or request.headers.get("X-Requested-With") == "edutrack-live"
        ):
            return resp
        html = resp.get_data(as_text=True)
        if "edu-back-btn" in html and 'id="edutrack-back-btn-css"' not in html:
            if "</head>" in html:
                html = html.replace("</head>", UNIFIED_BACK_CSS + "</head>", 1)
            else:
                html = UNIFIED_BACK_CSS + html
            resp.set_data(html)
        return resp

    @app.after_request
    def fix_sidebar(resp):
        if (
            resp.status_code != 200
            or resp.mimetype != "text/html"
            or resp.direct_passthrough
            or request.headers.get("X-Requested-With") == "edutrack-live"
            or request.path not in STUDENT_PAGES
        ):
            return resp

        html = resp.get_data(as_text=True)
        nav_html = build_nav_html(request.path)
        m = _SIDEBAR_RE.search(html)
        if m:
            html = html[:m.start()] + nav_html + html[m.end():]
        if 'id="edutrack-unified-sidebar-css"' not in html:
            if "</head>" in html:
                html = html.replace("</head>", UNIFIED_CSS + "</head>", 1)
            else:
                html = UNIFIED_CSS + html
        if 'id="edutrack-nav-sync"' not in html:
            if "</body>" in html:
                html = html.replace("</body>", HASH_SYNC_JS + "</body>", 1)
            else:
                html += HASH_SYNC_JS
        resp.set_data(html)
        return resp
