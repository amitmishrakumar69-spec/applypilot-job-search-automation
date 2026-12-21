import os, sys, re, sqlite3, json, html, subprocess, plistlib, datetime, shutil, webbrowser, hashlib, csv
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlsplit, parse_qs, urlencode
from concurrent.futures import ThreadPoolExecutor

os.umask(63)
root = Path(__file__).resolve().parent
data = Path(os.getenv("AJ_HOME", str(Path.home() / ".applypilot-job-search-automation-community")))
data.mkdir(exist_ok=True)
db = sqlite3.connect(data / "history.db", timeout=30)
db.execute(
    "create table if not exists jobs(id integer primary key,k text unique,company text,title text,url text,detail text,status text,stamp text,source text)"
)
pdf = data / "resume.pdf"
label = "org.applypilot-job-search-automation.community.scan"
agent = Path.home() / "Library/LaunchAgents" / (label + ".plist")


def day():
    return datetime.date.today().isoformat()


def clean(s):
    return " ".join(re.sub("<[^>]*>", " ", html.unescape(s or "")).split())


def key(u):
    p = urlsplit(u.strip())
    if "\\" in u or any((ord(c) < 32 for c in u)):
        raise ValueError("Unexpected link")
    if (
        p.scheme != "https"
        or not p.hostname
        or p.username is not None
        or any((c.isspace() for c in u))
    ):
        raise ValueError("Use a full HTTPS job link")
    h = p.hostname.lower()
    path = p.path.rstrip("/")
    q = parse_qs(p.query)
    if "gh_jid" in q:
        return "gh:" + q["gh_jid"][0]
    if h in ("boards.greenhouse.io", "job-boards.greenhouse.io") and "/jobs/" in path:
        return "gh:" + path.split("/jobs/")[1].split("/")[0]
    if h.endswith(".linkedin.com") or h == "linkedin.com":
        x = re.search("(\\d{6,})$", path)
        if "currentJobId" in q:
            return "li:" + q["currentJobId"][0]
        if x:
            return "li:" + x[1]
    if h in ["jobs.lever.co", "jobs.ashbyhq.com"]:
        path = re.sub("/apply$", "", path)
    return (
        h
        + path
        + "?"
        + urlencode(
            sorted(
                (
                    (k, v[0])
                    for k, v in q.items()
                    if not k.lower().startswith(
                        (
                            "utm_",
                            "trk",
                            "ref",
                            "source",
                            "tracking",
                            "gh_src",
                            "lever-source",
                        )
                    )
                )
            )
        )
    )


def add(c, t, u, d="", src="manual", state="new"):
    k = key(u)
    db.execute(
        "insert or ignore into jobs(k,company,title,url,detail,status,stamp,source) values(?,?,?,?,?,?,?,?)",
        (k, c, t, u, d, state, day(), src),
    )
    if state == "applied":
        db.execute("update jobs set status='applied',stamp=? where k=?", (day(), k))
    elif src != "manual":
        db.execute(
            "update jobs set title=?,url=?,detail=?,status=case when status='closed' then 'new' else status end where k=?",
            (t, u, d, k),
        )


import ssl

context = ssl.create_default_context()
try:
    import certifi

    context.load_verify_locations(certifi.where())
except ImportError:
    pass


defaults = dict(
    titles="QA, quality, test engineer, SDET",
    locations="",
    skills="automation, testing, API, SQL, strategy",
)
prefs = data / "preferences.json"


def settings():
    return json.loads(prefs.read_text()) if prefs.exists() else defaults.copy()


def terms(s):
    return list(dict.fromkeys(x.strip().lower() for x in s.split(",") if x.strip()))


def matches(text, term):
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(term), text.lower()))


def accept(title, location):
    cfg = settings()
    return all(
        not terms(cfg[k]) or any(matches(v, w) for w in terms(cfg[k]))
        for k, v in [("titles", title), ("locations", location)]
    )


def board(s):
    try:
        a, b = s.split()
        assert re.fullmatch("[a-zA-Z0-9._-]+", b)
        u = {
            "greenhouse": "https://boards-api.greenhouse.io/v1/boards/"
            + b
            + "/jobs?content=true",
            "lever": "https://api.lever.co/v0/postings/" + b + "?mode=json",
            "ashby": "https://api.ashbyhq.com/posting-api/job-board/" + b,
        }[a]
        with urlopen(u, timeout=18, context=context) as f:
            j = json.load(f)
        rows = j if a == "lever" else j["jobs"]
        out = []
        for x in rows:
            t = clean(x.get("title") or x.get("text"))
            loc = x.get("location") or x.get("categories", {}).get("location", "")
            if isinstance(loc, dict):
                loc = loc.get("name", "")
            if not accept(t, loc or ""):
                continue
            d = clean(
                x.get("content")
                or x.get("descriptionPlain")
                or x.get("descriptionHtml")
            )
            u = x.get("absolute_url") or x.get("hostedUrl") or x.get("jobUrl")
            key(u)
            out.append((b, t, u, (loc or "") + " | " + d, s))
        return (s, len(rows), out)
    except Exception as e:
        return (s, str(e), [])


def scan():
    sources = [
        s.strip()
        for s in (root / "boards.txt").read_text().splitlines()
        if s.strip() and (not s.startswith("#"))
    ]
    print("Scanning", len(sources), "boards…", flush=True)
    log = []
    with ThreadPoolExecutor(6) as pool:
        for s, n, rows in pool.map(board, sources):
            log.append(f"{s}: {n} / {len(rows)} relevant")
            if isinstance(n, int):
                db.execute(
                    "update jobs set status='closed' where source=? and status='new'",
                    (s,),
                )
                for row in rows:
                    add(*row)
                db.commit()
    (data / "scan.txt").write_text(day() + "\n" + "\n".join(log))
    print("\n".join(log))
    backup()


def backup():
    p = data / ("backup-" + day() + ".db")
    with sqlite3.connect(p) as dest:
        db.backup(dest)
    for x in sorted(data.glob("backup-*.db"))[:-14]:
        x.unlink()


def rank(t, d):
    skills = terms(settings()["skills"])
    hits = [k for k in skills if matches(t + " " + d, k)]
    return (round(100 * len(hits) / max(1, len(skills))), ", ".join(hits))


if __name__ == "__main__":
    scan()
