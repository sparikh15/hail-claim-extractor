"""Legacy Claims Portal (local copy): a stand-in for the insurer's 2009 claims portal.

Serves the Claim Search, claim detail and New Claim screens from claims_portal.db,
a SQLite file created next to this script and seeded as of 14 December 2026.

Routes:
    GET  /             redirects to /search
    GET  /search       Claim Inquiry - Search (txtPolicyNo, optional txtLastName)
    GET  /claim?id=... claim detail
    GET  /claim/new    New Claim form
    POST /claim/new    creates a WEB claim and shows its claim number

Run:  python claims_portal.py          (serves on http://127.0.0.1:8009/search)
      python claims_portal.py --reset  (re-seeds the database to its starting state, then serves)
"""

import argparse
import html
import sqlite3
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 8009
DB_PATH = Path(__file__).resolve().parent / "claims_portal.db"
PERIL_OPTIONS = ["ROOF", "SIDING", "WINDOWS", "GUTTERS", "OTHER"]

SEED_CLAIMS = [
    ("CLM-26-04101", "HP-100147", "Brennan, Michael", "2026-12-12", "HAIL - ROOF", "PHONE",
     "OPEN - INSPECTION REQUESTED", "8933 Quail Ridge Drive, Denton, TX 76205", 1, "ABELLO", "2026-12-12 15:42:10"),
    ("CLM-26-04102", "HP-100322", "Petrova, Elena", "2026-12-12", "HAIL - WINDOWS", "PHONE",
     "OPEN - INSPECTION REQUESTED", "5209 Mineral Avenue, Frisco, TX 75035", 1, "ABELLO", "2026-12-12 16:18:37"),
    ("CLM-26-04103", "HP-100508", "Moreno, Patricia", "2026-12-12", "HAIL - SIDING", "PHONE",
     "OPEN - INSPECTION REQUESTED", "4052 Juniper Court, Allen, TX 75013", 1, "ABELLO", "2026-12-13 09:05:52"),
    ("CLM-26-00874", "HP-100061", "Kessler, Barbara", "2026-02-17", "WATER - PIPE BURST", "PHONE",
     "CLOSED - PAID", "7439 Wadsworth Boulevard, Allen, TX 75002", 1, "ABELLO", "2026-02-18 10:22:04"),
    ("CLM-26-01542", "HP-100215", "Castillo, Brian", "2026-04-09", "FIRE - KITCHEN", "WEB",
     "CLOSED - PAID", "1920 Larkspur Drive, Plano, TX 75025", 1, "WEBPORTAL", "2026-04-10 08:47:19"),
    ("CLM-26-02218", "HP-100322", "Petrova, Elena", "2026-06-04", "WIND - GUTTERS", "WEB",
     "CLOSED - PAID", "5209 Mineral Avenue, Frisco, TX 75035", 1, "WEBPORTAL", "2026-06-05 19:31:44"),
    ("CLM-26-02790", "HP-100389", "Navarro, Joseph", "2026-07-22", "WATER - BASEMENT FLOOD", "WEB",
     "CLOSED - DENIED", "342 Columbine Street, Plano, TX 75024", 0, "WEBPORTAL", "2026-07-23 07:12:58"),
    ("CLM-26-03315", "HP-100447", "Sandoval, Rebecca", "2026-09-03", "WATER - ROOF LEAK", "WEB",
     "OPEN - ADJUSTER ASSIGNED", "8305 Juniper Court, Richardson, TX 75081", 1, "WEBPORTAL", "2026-09-04 12:40:21"),
    ("CLM-26-03862", "HP-100533", "Ortiz, Carmen", "2026-10-28", "FIRE - DETACHED GARAGE", "PHONE",
     "OPEN - INSPECTION REQUESTED", "9019 Columbine Street, Plano, TX 75024", 1, "ABELLO", "2026-10-28 21:03:36"),
]

COLUMNS = ("claim_no", "policy_no", "insured_name", "loss_date", "peril", "channel", "status",
           "property_address", "inspection_requested", "entered_by", "created_at")

STYLE = """
body { font-family: Tahoma, Verdana, sans-serif; font-size: 13px; background: #e8ecf2; margin: 0; }
#header { background: #1f3a5f; color: #fff; padding: 8px 14px; font-weight: bold; }
#nav { background: #c9d3e0; padding: 5px 14px; }
#nav a { margin-right: 16px; color: #1f3a5f; }
#content { background: #fff; margin: 14px; padding: 12px 16px; border: 1px solid #9aa8ba; }
h2 { font-size: 16px; color: #1f3a5f; margin-top: 0; }
table { border-collapse: collapse; margin-top: 10px; }
th, td { border: 1px solid #9aa8ba; padding: 4px 8px; text-align: left; }
th { background: #dbe3ee; }
#lblMessage { color: #a01818; font-weight: bold; display: block; margin-top: 10px; }
label { display: inline-block; width: 150px; }
.row { margin-bottom: 6px; }
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(reset: bool) -> None:
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
    with _connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS claims ("
            "claim_no TEXT PRIMARY KEY, policy_no TEXT NOT NULL, insured_name TEXT NOT NULL, "
            "loss_date TEXT NOT NULL, peril TEXT NOT NULL, channel TEXT NOT NULL, status TEXT NOT NULL, "
            "property_address TEXT NOT NULL, inspection_requested INTEGER NOT NULL, "
            "entered_by TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        if conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 0:
            placeholders = ", ".join("?" for _ in COLUMNS)
            conn.executemany(
                f"INSERT INTO claims ({', '.join(COLUMNS)}) VALUES ({placeholders})", SEED_CLAIMS
            )


def search_claims(policy_no: str, last_name: str) -> list:
    clauses, params = [], []
    if policy_no.strip():
        clauses.append("UPPER(policy_no) = ?")
        params.append(policy_no.strip().upper())
    if last_name.strip():
        clauses.append("insured_name LIKE ?")
        params.append(last_name.strip() + ",%")
    if not clauses:
        return []
    sql = f"SELECT * FROM claims WHERE {' AND '.join(clauses)} ORDER BY loss_date DESC, claim_no"
    with _connect() as conn:
        return conn.execute(sql, params).fetchall()


def get_claim(claim_no: str):
    with _connect() as conn:
        return conn.execute(
            "SELECT * FROM claims WHERE claim_no = ?", (claim_no.strip().upper(),)
        ).fetchone()


def next_claim_number() -> str:
    with _connect() as conn:
        highest = conn.execute(
            "SELECT MAX(claim_no) FROM claims WHERE claim_no LIKE 'CLM-26-%'"
        ).fetchone()[0]
    number = int(highest.rsplit("-", 1)[1]) + 1 if highest else 1
    return f"CLM-26-{max(number, 4104):05d}"


def create_claim(form: dict) -> str:
    policy_no = form.get("txtPolicyNo", "").strip().upper()
    insured = form.get("txtInsuredName", "").strip()
    loss_date_text = form.get("txtLossDate", "").strip()
    address = form.get("txtPropertyAddress", "").strip()
    peril = form.get("ddlPeril", "").strip().upper()
    if not all([policy_no, insured, loss_date_text, address]):
        raise ValueError("All fields are required.")
    try:
        loss_date = datetime.strptime(loss_date_text, "%m/%d/%Y").date()
    except ValueError:
        raise ValueError("Loss Date must be MM/DD/YYYY.") from None
    if peril not in PERIL_OPTIONS:
        raise ValueError("Select a valid Peril.")
    claim_no = next_claim_number()
    row = (claim_no, policy_no, insured, loss_date.isoformat(), f"HAIL - {peril}", "WEB",
           "OPEN - INSPECTION REQUESTED", address, 1 if form.get("chkInspection") else 0,
           "WEBPORTAL", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    with _connect() as conn:
        conn.execute(
            f"INSERT INTO claims ({', '.join(COLUMNS)}) VALUES ({', '.join('?' for _ in COLUMNS)})", row
        )
    return claim_no


def _display_date(iso_date: str) -> str:
    return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%m/%d/%Y")


def render_page(title: str, body: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>"
        "<div id='header'>Claims Management System</div>"
        "<div id='nav'><a href='/search'>Claim Search</a><a href='/claim/new'>New Claim</a></div>"
        f"<div id='content'><h2>{html.escape(title)}</h2>{body}</div></body></html>"
    )


class PortalHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        if parsed.path == "/":
            self.send_response(302)
            self.send_header("Location", "/search")
            self.end_headers()
        elif parsed.path == "/search":
            self._send(200, self._search_page(query))
        elif parsed.path == "/claim":
            self._send(200, self._detail_page(query.get("id", "")))
        elif parsed.path == "/claim/new":
            self._send(200, self._new_claim_page({}, ""))
        else:
            self._send(404, render_page("Page Not Found", "<span id='lblMessage'>Page not found.</span>"))

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/claim/new":
            self._send(404, render_page("Page Not Found", "<span id='lblMessage'>Page not found.</span>"))
            return
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        form = {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}
        try:
            claim_no = create_claim(form)
        except ValueError as exc:
            self._send(200, self._new_claim_page(form, str(exc)))
            return
        body = (
            f"<span id='lblMessage'>Claim {html.escape(claim_no)} created.</span>"
            f"<p><a id='lnkClaim' href='/claim?id={urllib.parse.quote(claim_no)}'>View claim</a> | "
            "<a href='/claim/new'>Enter another claim</a></p>"
        )
        self._send(200, render_page("New Claim", body))

    def _search_page(self, query: dict) -> str:
        policy_no = query.get("txtPolicyNo", "")
        last_name = query.get("txtLastName", "")
        body = (
            "<form method='get' action='/search'>"
            "<div class='row'><label for='txtPolicyNo'>Policy No:</label>"
            f"<input type='text' name='txtPolicyNo' id='txtPolicyNo' value='{html.escape(policy_no)}'></div>"
            "<div class='row'><label for='txtLastName'>Insured Last Name:</label>"
            f"<input type='text' name='txtLastName' id='txtLastName' value='{html.escape(last_name)}'></div>"
            "<input type='submit' id='btnSearch' value='Search'></form>"
        )
        if "txtPolicyNo" not in query and "txtLastName" not in query:
            return render_page("Claim Inquiry - Search", body)
        rows = search_claims(policy_no, last_name)
        if not rows:
            return render_page("Claim Inquiry - Search", body + "<span id='lblMessage'>No records found.</span>")
        headers = ["Claim No", "Policy No", "Insured", "Loss Date", "Peril", "Channel", "Status"]
        table = "<table id='tblResults'><tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr>"
        for row in rows:
            link = f"/claim?id={urllib.parse.quote(row['claim_no'])}"
            cells = [
                f"<a href='{link}'>{html.escape(row['claim_no'])}</a>",
                html.escape(row["policy_no"]), html.escape(row["insured_name"]),
                _display_date(row["loss_date"]), html.escape(row["peril"]),
                html.escape(row["channel"]), html.escape(row["status"]),
            ]
            table += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        return render_page("Claim Inquiry - Search", body + table + "</table>")

    def _detail_page(self, claim_no: str) -> str:
        row = get_claim(claim_no) if claim_no else None
        if row is None:
            return render_page("Claim Detail", "<span id='lblMessage'>Claim not found.</span>")
        fields = [
            ("Claim No", row["claim_no"]), ("Policy No", row["policy_no"]),
            ("Insured", row["insured_name"]), ("Property Address", row["property_address"]),
            ("Loss Date", _display_date(row["loss_date"])), ("Peril", row["peril"]),
            ("Channel", row["channel"]), ("Status", row["status"]),
            ("Inspection Requested", "Y" if row["inspection_requested"] else "N"),
            ("Entered By", row["entered_by"]), ("Date Entered", row["created_at"]),
        ]
        rows = "".join(f"<tr><th>{label}</th><td>{html.escape(str(value))}</td></tr>" for label, value in fields)
        return render_page("Claim Detail", f"<table id='tblClaimDetail'>{rows}</table>")

    def _new_claim_page(self, form: dict, message: str) -> str:
        def text_field(name: str, label: str) -> str:
            value = html.escape(form.get(name, ""))
            return (f"<div class='row'><label for='{name}'>{label}</label>"
                    f"<input type='text' name='{name}' id='{name}' value='{value}'></div>")

        selected = form.get("ddlPeril", "")
        options = "".join(
            f"<option value='{p}'{' selected' if p == selected else ''}>{p}</option>" for p in PERIL_OPTIONS
        )
        checked = " checked" if form.get("chkInspection") or not form else ""
        body = (
            "<form method='post' action='/claim/new'>"
            + text_field("txtPolicyNo", "Policy No:")
            + text_field("txtInsuredName", "Insured Name:")
            + text_field("txtLossDate", "Loss Date (MM/DD/YYYY):")
            + text_field("txtPropertyAddress", "Property Address:")
            + f"<div class='row'><label for='ddlPeril'>Peril:</label>"
            f"<select name='ddlPeril' id='ddlPeril'>{options}</select></div>"
            f"<div class='row'><label for='chkInspection'>Request Inspection:</label>"
            f"<input type='checkbox' name='chkInspection' id='chkInspection'{checked}></div>"
            "<input type='submit' id='btnSubmit' value='Submit Claim'></form>"
        )
        if message:
            body += f"<span id='lblMessage'>{html.escape(message)}</span>"
        return render_page("New Claim", body)

    def _send(self, status: int, page: str) -> None:
        data = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser(description="Legacy Claims Portal (local copy)")
    parser.add_argument("--reset", action="store_true", help="re-seed claims_portal.db to its starting state")
    args = parser.parse_args()
    init_db(args.reset)
    if args.reset:
        print(f"Database reset: {DB_PATH} ({len(SEED_CLAIMS)} seed claims)")
    server = HTTPServer(("127.0.0.1", PORT), PortalHandler)
    print(f"Claims portal running at http://127.0.0.1:{PORT}/search (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nClaims portal stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()