"""Private mail connector for AmitJobs. No credentials are logged."""

import re, hashlib, email.policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import jobs

DB = jobs.db
folder = jobs.data / "EmailAlerts"
folder.mkdir(exist_ok=True)
DB.executescript("""
CREATE TABLE IF NOT EXISTS inbox3_seen(k TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS inbox3_events(id INTEGER PRIMARY KEY,kind TEXT,subject TEXT,day TEXT,job INTEGER,done INTEGER DEFAULT 0);
""")


class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.active = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.active = dict(attrs).get("href") or ""
            self.links.setdefault(self.active, "")

    def handle_data(self, text):
        if self.active:
            self.links[self.active] += text

    def handle_endtag(self, tag):
        if tag == "a":
            self.active = None


def direct(u):
    if not u.startswith("https://") or chr(92) in u or len(u) > 3000:
        return False
    p = urlsplit(u)
    host = p.hostname or ""
    domains = (
        "linkedin.com",
        "naukri.com",
        "indeed.com",
        "greenhouse.io",
        "lever.co",
        "ashbyhq.com",
        "foundit.in",
        "instahyre.com",
        "cutshort.io",
    )
    if p.username is not None or not any(
        host == a or host.endswith("." + a) for a in domains
    ):
        return False
    if re.search("unsubscribe|auth_token|magic_link|password|access_token", u, re.I):
        return False
    return bool(
        re.search(
            r"/jobs/view/|/job-listings-|/viewjob|/jobs/[0-9]+|/job/|/job-detail/",
            p.path,
            re.I,
        )
        or (
            host in ["jobs.lever.co", "jobs.ashbyhq.com"]
            and len(p.path.strip("/").split("/")) >= 2
        )
    )


def seen(k):
    return DB.execute("select 1 from inbox3_seen where k=?", (k,)).fetchone()


def mark(k):
    DB.execute("insert or ignore into inbox3_seen values(?)", (k,))


def ingest(raw):
    mail = BytesParser(policy=email.policy.default).parsebytes(raw)
    mid = hashlib.sha256(
        str(mail.get("message-id") or hashlib.sha256(raw).hexdigest()).encode()
    ).hexdigest()
    if seen(mid):
        return 0, 0
    subject = " ".join(str(mail.get("Subject", "Job alert")).split())[:220]
    links = Parser()
    for part in mail.walk():
        if part.get_content_disposition() == "attachment":
            continue
        if part.get_content_type() == "text/html":
            links.feed(part.get_content())
        if part.get_content_type() == "text/plain":
            for u in re.findall(r'https://[^\s<>"]+', part.get_content()):
                links.links.setdefault(u.rstrip(".,)"), "")
    kind = next(
        (
            k
            for k, pat in [
                ("Interview", "interview|schedule a call"),
                ("Assessment", "assessment|coding challenge"),
                (
                    "Possible rejection",
                    "not moving forward|not selected|regret to inform",
                ),
                (
                    "Application receipt",
                    "thank you for applying|thanks for applying|application (received|submitted)|received your application",
                ),
            ]
            if re.search(pat, subject, re.I)
        ),
        None,
    )
    ids = set()
    n = 0
    for u, t in links.links.items():
        try:
            if not direct(u):
                continue
            key = jobs.key(u)
        except ValueError:
            continue
        row = DB.execute("select id from jobs where k=?", (key,)).fetchone()
        if row:
            ids.add(row[0])
        elif not kind:
            name = " ".join(t.split())[:180]
            jobs.add(
                urlsplit(u).hostname,
                name if len(name) > 7 else subject,
                u,
                "Email alert · Check job title, location, compensation and eligibility before applying.",
            )
            n += 1
    if kind or not n and not ids:
        DB.execute(
            "insert into inbox3_events(kind,subject,day,job) values(?,?,?,?)",
            (
                kind or "Review in webmail",
                subject,
                jobs.day(),
                next(iter(ids)) if len(ids) == 1 else None,
            ),
        )
        mark(mid)
        return n, 1
    mark(mid)
    return n, 0


def sync():
    n = ev = errors = 0
    for f in folder.glob("*.eml"):
        try:
            if f.stat().st_size > 5000000:
                errors += 1
                continue
            with DB:
                a, b = ingest(f.read_bytes())
                n += a
                ev += b
        except Exception:
            errors += 1
    return f"{n} new links · {ev} new review items · {errors} skipped or unreadable."
