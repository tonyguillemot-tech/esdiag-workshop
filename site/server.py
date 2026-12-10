#!/usr/bin/env python3
"""ESDiag workshop guide: tiny stdlib web server (static files + JSON API). No dependency.

  GET  /api/config            -> {lang, ready, kibana_url, space, diag_ids, scenarios:[{id,title,steps}], ui}
  GET  /api/scenario/NN       -> scenario content WITHOUT the solutions
  POST /api/answer            -> {scenario, step, choice:[indexes]} -> {correct, explanation|hint, attempts}
  GET  /api/progress          -> {NN:{solved:[stepIds], total, done}}
  GET  /api/done/NN           -> 200 {"done":true} or 409 (used by the Instruqt check scripts)

Solutions stay on the server; the browser never receives them before the step is solved.
Env: PORT (8080), LANG_CODE (en|fr), STATE_FILE.
"""
import json, os, re, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8080"))
LANG = os.environ.get("LANG_CODE", "en")
STATE_FILE = os.environ.get("STATE_FILE", "/tmp/esdiag-guide-state.json")
RUNTIME = os.environ.get("RUNTIME_CONFIG", os.path.join(ROOT, "runtime-config.json"))
READY_FILE = "/tmp/esdiag-ready"
LOCK = threading.Lock()


def load_scenarios():
    out = {}
    d = os.path.join(ROOT, "content", LANG)
    for f in sorted(os.listdir(d)):
        if re.fullmatch(r"\d\d\.json", f):
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                out[f[:2]] = json.load(fh)
    return out


SCEN = load_scenarios()
with open(os.path.join(ROOT, "content", LANG, "ui.json"), encoding="utf-8") as fh:
    UI = json.load(fh)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_state(s):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(s, fh)
    os.replace(tmp, STATE_FILE)


def runtime():
    try:
        with open(RUNTIME, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def public_step(step):
    """A step without solution/explanation."""
    keep = {k: v for k, v in step.items() if k not in ("correct", "explanation", "hints")}
    keep["multi"] = len(step.get("correct", [])) > 1
    keep["hint_count"] = len(step.get("hints", []))
    return keep


def progress(state):
    res = {}
    for nn, sc in SCEN.items():
        solved = state.get(nn, {}).get("solved", [])
        res[nn] = {"solved": solved, "total": len(sc["steps"]), "done": len(solved) == len(sc["steps"])}
    return res


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/config":
            rt = runtime()
            return self._json(200, {
                "lang": LANG, "ready": os.path.exists(READY_FILE), "failed": os.path.exists("/tmp/esdiag-failed"),
                "kibana_url": rt.get("kibana_url", ""), "space": rt.get("space", "esdiag"),
                "diag_ids": rt.get("diag_ids", {}), "ui": UI,
                "track_slug": os.environ.get("INSTRUQT_TRACK_SLUG", "esdiag--workshop-" + LANG),
                "scenarios": [{"id": nn, "title": sc["title"], "steps": len(sc["steps"])} for nn, sc in SCEN.items()]})
        m = re.fullmatch(r"/api/scenario/(\d\d)", path)
        if m and m.group(1) in SCEN:
            sc = SCEN[m.group(1)]
            with LOCK:
                st = load_state().get(m.group(1), {})
            out = {k: v for k, v in sc.items() if k != "steps"}
            out["steps"] = []
            for s in sc["steps"]:
                ps = public_step(s)
                if s["id"] in st.get("solved", []):  # solved steps are shown with their explanation
                    ps["solved"] = True
                    ps["correct"] = s["correct"]
                    ps["explanation"] = s.get("explanation", "")
                out["steps"].append(ps)
            return self._json(200, out)
        if path == "/api/progress":
            with LOCK:
                return self._json(200, progress(load_state()))
        m = re.fullmatch(r"/api/done/(\d\d)", path)
        if m:
            with LOCK:
                p = progress(load_state()).get(m.group(1))
            if p and p["done"]:
                return self._json(200, {"done": True})
            left = (p["total"] - len(p["solved"])) if p else 0
            return self._json(409, {"done": False, "remaining": left})
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] != "/api/answer":
            return self._json(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(n) or b"{}")
            nn, sid = str(req["scenario"]), str(req["step"])
            choice = sorted({int(c) for c in req.get("choice", [])})
            step = next(s for s in SCEN[nn]["steps"] if s["id"] == sid)
        except Exception:
            return self._json(400, {"error": "bad request"})
        ok = choice == sorted(step["correct"])
        with LOCK:
            state = load_state()
            sc = state.setdefault(nn, {"solved": [], "attempts": {}})
            att = sc["attempts"].get(sid, 0) + 1
            sc["attempts"][sid] = att
            if ok and sid not in sc["solved"]:
                sc["solved"].append(sid)
            save_state(state)
            p = progress(state)[nn]
        res = {"correct": ok, "attempts": att, "progress": p}
        if ok:
            res["explanation"] = step.get("explanation", "")
        else:
            hints = step.get("hints", [])
            if hints:
                res["hint"] = hints[min(att - 1, len(hints) - 1)]
        return self._json(200, res)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
