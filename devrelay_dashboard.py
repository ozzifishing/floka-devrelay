"""Optional read-only loopback dashboard for an existing DevRelay database."""
from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import time
from urllib.parse import parse_qs, urlencode, urlsplit

STATES = ("queued", "leased", "completed", "failed")
EVENTS = ("added", "claimed", "heartbeat", "completed", "attempt_failed", "expired", "queued", "failed")
PAGE_SIZE = 40


def snapshot(path, state="all", page=1, details=False, clock=time.time):
    """Read a consistent snapshot without creating or writing a database."""
    if state not in ("all", *STATES) or not isinstance(page, int) or not 1 <= page <= 1_000_000:
        raise ValueError("Invalid filter or page")
    uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        now = clock()
        counts = dict.fromkeys(STATES, 0)
        rows = db.execute("SELECT state, COUNT(*) AS n FROM tasks GROUP BY state")
        for row in rows:
            if row["state"] in counts:
                counts[row["state"]] = row["n"]
        expired, recoverable = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(attempts < max_attempts), 0) FROM tasks "
            "WHERE state = 'leased' AND lease_until <= ?", (now,)
        ).fetchone()
        events = dict.fromkeys(EVENTS, 0)
        for row in db.execute("SELECT kind, COUNT(*) AS n FROM events GROUP BY kind"):
            if row["kind"] in events:
                events[row["kind"]] = row["n"]
        result = {"counts": counts, "total": sum(counts.values()), "expired_leases": expired,
                  "claimable": counts["queued"] + recoverable, "event_counts": events}
        if details:
            filtered_total = result["total"] if state == "all" else counts[state]
            pages = max(1, (filtered_total + PAGE_SIZE - 1) // PAGE_SIZE)
            page = min(page, pages)
            where = "" if state == "all" else "WHERE state = ? "
            values = () if state == "all" else (state,)
            rows = db.execute("SELECT id, title, state, attempts, max_attempts, "
                              "CASE WHEN state = 'leased' AND lease_until <= ? THEN 1 ELSE 0 END AS expired "
                              "FROM tasks " + where + "ORDER BY seq DESC LIMIT ? OFFSET ?",
                              (now, *values, PAGE_SIZE, (page - 1) * PAGE_SIZE))
            result.update(tasks=[dict(row) for row in rows], filtered_total=filtered_total,
                          state_filter=state, page=page, pages=pages)
        return result


STYLE = """
:root{color-scheme:dark;--bg:#10161f;--panel:#19222e;--line:#314052;--ink:#e9eef6;--muted:#a0afc1;--accent:#87c8ff;font-family:system-ui,-apple-system,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-size:15px;line-height:1.55}main{max-width:1100px;margin:auto;padding:32px 24px 48px}
header{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;margin:0 0 28px}h1{font-size:30px;line-height:1.2;margin:0 0 4px;letter-spacing:-.04em}p{margin:0;color:var(--muted)}a{color:var(--accent)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px;margin-top:18px}h2{font-size:18px;margin:0 0 12px}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.metric{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}.metric span{display:block;color:var(--muted)}.metric strong{font-size:28px;font-variant-numeric:tabular-nums;display:block;margin-top:6px;line-height:1.1}
.note{display:flex;gap:24px;flex-wrap:wrap;margin-top:18px;font-size:14px}.note strong{color:var(--ink)}.warning{color:#ffc47a}.btn,button,select{font:inherit;background:#233245;border:1px solid #41566d;color:var(--ink);border-radius:7px;padding:9px 14px;text-decoration:none;cursor:pointer}button:hover,.btn:hover{border-color:var(--accent)}form{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.sectionhead{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;margin-bottom:16px}.sectionhead h2{margin:0}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left}th,td{padding:11px 10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}th{font-size:13px;color:var(--muted);font-weight:600}td{max-width:360px}td:last-child,th:last-child{text-align:right}.state{font-weight:650}.completed{color:#8ee3b2}.leased{color:#87c8ff}.failed{color:#ff9c9c}.queued{color:#c5ced8}.pagination{display:flex;align-items:center;gap:12px;margin-top:16px;flex-wrap:wrap}.events{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.events div{border-bottom:1px solid var(--line);padding-bottom:10px}.events strong{display:block;font-variant-numeric:tabular-nums;font-size:21px}.muted{color:var(--muted)}
@media(max-width:680px){main{padding:20px 14px}.grid,.events{grid-template-columns:repeat(2,minmax(0,1fr))}.panel{padding:14px}h1{font-size:25px}td,th{padding:8px 6px;min-width:90px}.note{gap:10px}}
"""


def page_url(state, page):
    return "/?" + urlencode({"state": state, "page": page})


def render(data, details):
    states = "".join(f'<div class="metric"><span>{s.title()}</span><strong class="{s}">{data["counts"][s]}</strong></div>'
                     for s in STATES)
    events = "".join(f'<div><span class="muted">{escape(k.replace("_", " ").title())}</span><strong>{data["event_counts"][k]}</strong></div>'
                     for k in ("claimed", "completed", "attempt_failed", "expired", "heartbeat", "added", "queued", "failed"))
    current_url = page_url(data["state_filter"], data["page"]) if details else "/"
    task_section = '<section class="panel"><h2>Task details hidden</h2><p>Start the dashboard with <code>--details</code> to view task IDs and titles. Aggregate counts remain available.</p></section>'
    if details:
        state, page, pages = data["state_filter"], data["page"], data["pages"]
        options = "".join(f'<option value="{s}"{" selected" if state == s else ""}>{s.title()}</option>' for s in ("all", *STATES))
        rows = []
        for task in data["tasks"]:
            status = task["state"] if task["state"] in STATES else "unknown"
            suffix = ' <span class="warning">(expired)</span>' if task["expired"] else ""
            rows.append(f'<tr><td>{escape(str(task["id"]))}</td><td>{escape(str(task["title"]))}</td>'
                        f'<td class="state {status}">{status.title()}{suffix}</td>'
                        f'<td>{int(task["attempts"])} / {int(task["max_attempts"])}</td></tr>')
        table = ''.join(rows) or '<tr><td colspan="4" class="muted">No matching tasks.</td></tr>'
        previous = f'<a class="btn" href="{escape(page_url(state,page-1),quote=True)}">Previous</a>' if page > 1 else ''
        following = f'<a class="btn" href="{escape(page_url(state,page+1),quote=True)}">Next</a>' if page < pages else ''
        task_section = f'<section class="panel"><div class="sectionhead"><h2>Tasks ({data["filtered_total"]})</h2><form method="get" action="/"><label for="state">State</label><select id="state" name="state">{options}</select><button type="submit">Apply</button></form></div><div class="scroll"><table><thead><tr><th scope="col">Task ID</th><th scope="col">Description</th><th scope="col">State</th><th scope="col">Attempts</th></tr></thead><tbody>{table}</tbody></table></div><nav class="pagination" aria-label="Task pages">{previous}<span class="muted">Page {page} of {pages}</span>{following}</nav></section>'
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>FLOKA DevRelay</title><style>{STYLE}</style></head><body><main><header><div><h1>FLOKA DevRelay</h1><p>Local, read-only queue dashboard</p></div><a class="btn" href="{escape(current_url,quote=True)}">Refresh data</a></header><section class="grid" aria-label="Task counts">{states}</section><div class="note"><span>Total tasks <strong>{data["total"]}</strong></span><span>Claimable <strong>{data["claimable"]}</strong></span><span>Expired leases <strong class="warning">{data["expired_leases"]}</strong></span></div>{task_section}<section class="panel"><h2>Lifetime events</h2><div class="events">{events}</div><p style="margin-top:12px">Counts show local activity, not unique users. <a href="/api/status">Aggregate JSON</a></p></section></main></body></html>'


class LocalDashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def make_server(path, port=8765, details=False):
    """Bind IPv4 loopback only; validate the database before opening a listener."""
    if not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("Port must be 0–65535")
    path = Path(path).resolve(strict=True)
    snapshot(path)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Do not log arbitrary request paths or data.

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def reply(self, status, content, kind="text/plain; charset=utf-8"):
            body = content.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def permitted(self):
            actual_port = self.server.server_address[1]
            accepted = [f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"]
            if actual_port == 80:
                accepted.extend(("127.0.0.1", "localhost"))
            hosts = self.headers.get_all("Host", [])
            origins = self.headers.get_all("Origin", [])
            return (len(hosts) == 1 and hosts[0] in accepted
                    and self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site")
                    and (not origins or origins == ["http://" + hosts[0]]))

        def do_GET(self):
            if not self.permitted():
                return self.reply(403, "Only direct local requests are allowed.")
            try:
                route = urlsplit(self.path)
                if route.scheme or route.netloc or route.fragment:
                    return self.reply(400, "Invalid request target.")
                if route.path == "/api/status" and not route.query:
                    return self.reply(200, json.dumps(snapshot(path)), "application/json; charset=utf-8")
                if route.path != "/":
                    return self.reply(404, "Not found.")
                params = parse_qs(route.query, keep_blank_values=True, max_num_fields=2)
                if set(params) - {"state", "page"} or any(len(v) != 1 for v in params.values()):
                    raise ValueError("Invalid parameters")
                state = params.get("state", ["all"])[0]
                page = int(params.get("page", ["1"])[0])
                data = snapshot(path, state, page, details)
                return self.reply(200, render(data, details), "text/html; charset=utf-8")
            except (ValueError, OverflowError):
                return self.reply(400, "Invalid filter or page.")
            except (sqlite3.Error, OSError):
                return self.reply(503, "Queue unavailable; retry after checking the local database.")

        def do_HEAD(self):
            return self.do_GET()

        def reject_write(self):
            return self.reply(405 if self.permitted() else 403, "Read-only dashboard.")

        do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = reject_write

    return LocalDashboardServer(("127.0.0.1", port), Handler)


def serve(path, port=8765, details=False):
    with make_server(path, port, details) as server:
        print(f"DevRelay dashboard: http://127.0.0.1:{server.server_address[1]}/ (Ctrl-C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
