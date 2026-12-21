"""Local job tracker by Amit Mishra. Run with python3 dashboard.py."""

import email.policy
import html
import re
import secrets
import subprocess
import sys
import threading
import webbrowser
from email.message import EmailMessage
from email.parser import BytesParser
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit
import jobs, control31 as ctl, json

HOST = "127.0.0.1:8787"
TOKEN = secrets.token_hex(24)
DB = jobs.db
ALERTS = jobs.data / "EmailAlerts"
ALERTS.mkdir(exist_ok=True)
e = html.escape
states = ["new", "pending", "applied", "skipped", "closed"]
notice = ""
SCRIPT = """
const flash=document.querySelector('#flash');
let timer;
function toast(text){
 if(!text)return;
 flash.hidden=false;flash.textContent=text;
 clearTimeout(timer); timer=setTimeout(()=>flash.hidden=true,4800);
}
flash.onclick=()=>flash.hidden=true;
toast(flash.textContent);
const cache={};
let tick=0,waiting=false;
async function poll(){
 if(waiting)return;
 waiting=true;
 try{
 const r=await fetch('/live'+(tick++%6===0?'?schedule=1':''));
 if(!r.ok)throw Error();
 const data=await r.json();
 document.querySelector('#offline').hidden=true;
 for(const [key,record] of Object.entries(data)){
 const box=document.getElementById(key),button=box.querySelector('button');
 if(record.schedule){
  const s=record.schedule,b=box.querySelectorAll('button')[1];
  box.querySelector('.mode').textContent=s;
  b.disabled=['Unavailable','Unknown'].includes(s);
  b.value=(s==='Off'?'enable':'disable')+key;
  b.textContent=b.disabled?'Schedule unavailable':s==='Off'?'Enable schedule':s==='Inactive'?'Remove inactive schedule':'Stop schedule';
  b.className=s==='Off'?'good':'stop';
 }
 button.value=(record.manual?'cancel':'run')+key;
 button.textContent=record.manual?'Stop now':record.active?'Scheduled run…':key==='mail'?'Check job mail':'Scan boards now';
 button.className=record.manual?'stop':'primary';
 button.disabled=record.active&&!record.manual;
 box.querySelector('.last').textContent=record.active?'Running…':record.result;
 if(cache[key]!==undefined && (cache[key].active&&!record.active||cache[key].result!==record.result)){
    toast(record.result);
    document.querySelector('#refresh').hidden=false;
    if(!document.querySelector('details[open]')&&!document.querySelector('#filter').value){
     const doc=new DOMParser().parseFromString(await (await fetch(location.href)).text(),'text/html');
     for(const id of ['stats','results','review']) document.getElementById(id).replaceWith(doc.getElementById(id));
     document.querySelector('#refresh').hidden=true;
    }
 }
 cache[key]=record;
 }
 }catch(err){document.querySelector('#offline').hidden=false}finally{waiting=false}
}
document.querySelector('#filter').oninput=function(){
 for(const a of document.querySelectorAll('#results article')) a.hidden=!a.textContent.toLowerCase().includes(this.value.toLowerCase())
};
document.addEventListener('submit',evt=>{
 const b=evt.submitter;
 if(b && b.value==='applied' && !confirm('Did the employer confirm your submission?')){evt.preventDefault();return}
 if(b)setTimeout(()=>b.disabled=true,0);
});
poll();setInterval(poll,1700);
"""

portals = [
    ("LinkedIn", "Browse jobs", "www.linkedin.com/jobs/", "#095cac"),
    ("Naukri", "Open homepage", "www.naukri.com/", "#3948be"),
    ("Indeed", "Browse jobs", "www.indeed.com/", "#183999"),
    ("Instahyre", "Open homepage", "www.instahyre.com/", "#006a60"),
    ("Cutshort", "Open homepage", "cutshort.io/", "#a33148"),
    ("Foundit", "Open homepage", "www.foundit.in/", "#702e93"),
    ("Wellfound", "Browse jobs", "wellfound.com/jobs", "#253049"),
    ("Greenhouse", "Candidate portal", "my.greenhouse.io/", "#106541"),
]
style = """
*{box-sizing:border-box}body{margin:0;background:#f2f5fb;color:#14233e;font:15px/1.5 system-ui,sans-serif}
main,header>div{max-width:1160px;margin:auto;padding:0 24px}
header{background:linear-gradient(112deg,#112345,#293882 65%,#4231a0);color:white;padding:28px 0 49px}
.top,.bar,.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.top{justify-content:space-between}
.logo{display:inline-grid;place-items:center;background:#9debdc;color:#122547;width:38px;height:38px;border-radius:12px;margin-right:12px;font-size:19px}
h1{font-size:25px;margin:0;letter-spacing:-.7px}header small{color:#d6dfff}
h2{font-size:19px;margin:0 0 10px;letter-spacing:-.35px}h3{margin:0 0 5px}
.stats,.sites{display:grid;gap:12px;grid-template-columns:repeat(5,1fr)}
.stats{margin-top:-27px}.stats a,section,article{background:white;border-radius:15px;border:1px solid #dae1ef;box-shadow:0 3px 9px #14285306;padding:18px}
a{text-decoration:none}.stats a{color:#435372;padding:12px 20px;font-weight:600}.stats b{font-size:26px;display:block;color:var(--ink)}
.stats a[aria-current=true]{outline:2px solid #4054d1;background:#f5f6ff}
.bar{margin:21px 0;gap:8px}button,.cta,summary{cursor:pointer;font:600 14px system-ui}
button,.cta{display:inline-block;border-radius:9px;border:1px solid #cbd5e4;padding:11px 14px;background:white;color:#23375a}
.primary,.cta{background:#3248c6;color:white;border-color:#3248c6}.good{background:#006957;color:white;border-color:#006957}
.stop{color:#a12440;background:#fff5f7;border-color:#efbfc8}
button:hover,.cta:hover,.sites a:hover{filter:brightness(.9);transform:translateY(-1px)}
:focus-visible{outline:3px solid #e08414;outline-offset:3px}
section,article{margin:14px 0;padding:21px}.sites{grid-template-columns:repeat(4,1fr)}
.sites a,.sites a:visited{display:block;color:#fff;background:var(--ink);border-radius:11px;padding:13px 16px;font-weight:700;font-size:16px}
.sites small{display:block;font-size:12px;font-weight:500;margin-top:3px;color:white}
.sites span{float:right;font-size:19px}summary{color:#2a409e}p{margin:6px 0 14px;color:#52617b}
.notice{padding:12px 15px;background:#dcf6f1;color:#15534a;border-radius:10px;margin:12px 0}
input,textarea{width:100%;font:inherit;padding:10px;margin:7px 0;border:1px solid #abbad1;border-radius:7px}
.badge{float:right;background:#e4ebff;color:#2c439c;padding:6px 12px;border-radius:20px;font-weight:700}
details{overflow-wrap:anywhere}article details{margin-bottom:14px}.row form{margin:0}footer{padding:20px 0;color:#52617b}
@media(max-width:760px){.sites,.stats{grid-template-columns:repeat(2,1fr)}main,header>div{padding:0 14px}.stats a{padding:10px}.sites a{padding:10px;font-size:14px}section,article{padding:14px}.sites span{font-size:14px}}
"""


def form(action, title, i=0, kind=""):
    return f'<form method="post"><input type=hidden name=token value="{TOKEN}"><input type=hidden name=id value="{i}"><button name=action value="{action}" class="{kind}">{title}</button></form>'


def page(state, feedback=""):
    if state not in states:
        state = "new"
    out = [
        f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
    <title>Apply Pilot · Job tracker</title><style>{style}#flash{{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);max-width:90%;background:#102748;color:white;z-index:9;box-shadow:0 6px 22px #14223c33;padding:15px 22px}}#flash[hidden]{{display:none}}
.ops{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,370px),1fr));gap:14px}}.ops section{{margin:0}}.mode{{float:right;padding:4px 11px;border-radius:16px;color:#16459e;background:#e6efff;font-weight:650}}.last{{font-size:13px;margin:10px 0 0}}button:disabled{{opacity:.65;cursor:wait}}#results article[hidden]{{display:none}}
</style>
    <header><div class=top><h1><span class=logo>AJ</span>Apply Pilot</h1>
    <small>Job search &nbsp; / &nbsp; Community edition &nbsp; · &nbsp; Local workspace</small></div></header>
    <main><nav id=stats class=stats aria-label="Filter by status">"""
    ]
    for s, color in zip(
        states, ["#3248c6", "#995200", "#00735e", "#92447f", "#50617a"]
    ):
        count = DB.execute("select count(*) from jobs where status=?", (s,)).fetchone()[
            0
        ]
        out.append(
            f'<a href="/?status={s}" style="--ink:{color}" aria-current="{str(state==s).lower()}"><b>{count}</b>{s.title()}</a>'
        )
    out.append("</nav><div class=bar>")
    out.append(
        form("resume", "Show résumé")
        + form("backup", "Back up history")
        + form("folder", "Open email folder")
        + "</div>"
    )
    out.append(
        f'<button hidden id=flash role=status title="Dismiss">{e(feedback)}</button><div id=offline hidden>Disconnected. Restart the dashboard and refresh.</div><div class=ops>'
    )
    for k, title, desc, button in [
        ("boards", "Employer boards", "8 AM · 1 PM · 7 PM", "Scan boards now"),
        ("mail", "Job mail", "Every 15 minutes · Local .eml files", "Check job mail"),
    ]:
        s = ctl.state(k)
        if s.startswith("Legacy"):
            desc = "Earlier schedule · Stop before enabling separate schedules"
        item = ctl.observe(k)
        out.append(
            f'<section id="{k}"><span class=mode>{e(s)}</span><h2>{title}</h2><p>{desc}</p><div class=row>'
        )
        out.append(
            form(
                "cancel" + k if item["manual"] else "run" + k,
                "Stop now" if item["manual"] else button,
                0,
                "primary",
            )
        )
        if s in ("Unknown", "Unavailable"):
            out.append("<button disabled>Schedule unavailable</button>")
        else:
            out.append(
                form(
                    ("enable" if s == "Off" else "disable") + k,
                    "Enable schedule" if s == "Off" else "Stop schedule",
                    0,
                    "good" if s == "Off" else "stop",
                )
            )
        out.append(
            "</div><p class=last>"
            + e("Running…" if item["active"] else item["result"])
            + "</p></section>"
        )
    out.append(
        '</div><a id=refresh hidden href="?status='
        + state
        + '">Results changed · Refresh list</a>'
    )
    cfg = jobs.settings()
    out.append(
        f"""<section><details><summary>Search preferences · {e(cfg['titles'] or 'All roles')} / {e(cfg['locations'] or 'All locations')}</summary><form method=post>
    <p>Separate terms with commas. Leave a filter empty to include all. Rescan after changing filters.</p>
    <input type=hidden name=token value="{TOKEN}">"""
    )
    for k, title in [
        ("titles", "Job title contains any"),
        ("locations", "Location contains any"),
        ("skills", "Skills for keyword scoring"),
    ]:
        out.append(
            f'<label>{title}<input type=text name="{k}" maxlength=400 value="{e(cfg[k])}"></label>'
        )
    out.append(
        "<button name=action value=settings class=primary>Save preferences</button></form></details></section>"
    )
    out.append(
        "<section id=review><h2>Mail review</h2><p>Save job alerts as .eml files in your local email folder. Check every link before opening it.</p>"
    )
    if DB.execute("select 1 from sqlite_master where name='inbox3_events'").fetchone():
        for eid, kind, subject, day, jid in DB.execute(
            "select id,kind,subject,day,job from inbox3_events where done=0 order by id desc limit 15"
        ):
            out.append(
                f"<div class=row><b>{e(kind)}</b> {e(subject)} · imported {e(day)}"
            )
            if kind == "Application receipt" and jid:
                row = DB.execute(
                    "select title,status from jobs where id=?", (jid,)
                ).fetchone()
                if row and row[1] in ("new", "pending"):
                    out.append(
                        form("receipt", "Confirm applied · " + e(row[0]), eid, "good")
                    )
            out.append(form("dismiss", "Dismiss", eid) + "</div>")
    out.append("</section>")
    out.append(
        "<section><h2>Job portals</h2><p>Open a site in a new tab using your current browser profile.</p><div class=sites>"
    )
    for name, desc, url, color in portals:
        out.append(
            f'<a style="--ink:{color}" href="https://{e(url)}" target="_blank" rel="noopener noreferrer"><span>↗</span>{name}<small>{desc}</small></a>'
        )
    out.append(
        f"""</div></section><section><details><summary>＋ Add a job from any website</summary>
    <form method=post><input type=hidden name=token value="{TOKEN}">
    <input name=company required placeholder="Company"><input name=title required placeholder="Job title">
    <input name=url type=url required placeholder="https://…"><textarea name=detail placeholder="Job description"></textarea>
    <button name=action value=add class=primary>Save job</button></form></details></section>
    <h2>{state.title()} opportunities</h2><input id=filter type=text placeholder="Filter by company, role or keyword" aria-label="Filter jobs"><div id=results>"""
    )
    rows = DB.execute(
        "select id,company,title,url,detail,stamp from jobs where status=? order by id desc",
        (state,),
    ).fetchall()
    if not rows:
        out.append(
            "<article>No jobs in this view. Scan employer boards or add a job link above.</article>"
        )
    for i, c, t, u, d, date in sorted(rows, key=lambda r: -jobs.rank(r[2], r[4])[0]):
        score, reasons = jobs.rank(t, d)
        flags = ["Verify eligibility and compensation"]
        out.append(
            f'<article><span class=badge>{score}/100</span><h3>{e(t)}</h3>{e(c)} · {e(date)}<p>Keyword matches · {e(reasons or "Review needed")}</p><p>{e(" · ".join(flags))}</p><details><summary>Read job description</summary>{e(d[:20000])}</details><div class=row>'
        )
        if state in ("new", "pending"):
            if u.startswith("https://") and chr(92) not in u:
                out.append(
                    f'<a class=cta target="_blank" rel="noopener noreferrer" href="{e(u)}">Open job ↗</a>'
                )
            if state == "new":
                out.append(form("pending", "Mark pending", i))
            out.extend(
                [
                    form("applied", "Mark applied", i, "good"),
                    form("draft", "Create email draft", i),
                    form("skipped", "Skip", i),
                ]
            )
        else:
            out.append(form("restore", "Restore to New", i))
        out.append("</div></article>")
    return (
        "".join(out)
        + '</div><footer>Check eligibility and fixed pay before applying. Mark applied only after confirmation. · Built by Amit Mishra</footer></main><script nonce="'
        + TOKEN
        + '">'
        + SCRIPT
        + "</script></html>"
    )


def reveal(path):
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)], check=True)
    return str(path)


def handle(action, fields):
    for key in ("boards", "mail"):
        if action in ("run" + key, "cancel" + key):
            return ctl.run(key, action == "run" + key)
        if action in ("enable" + key, "disable" + key):
            return ctl.configure(key, action == "enable" + key)
    if action == "settings":
        new = {k: fields.get(k, "").strip()[:400] for k in jobs.defaults}
        tmp = jobs.prefs.with_suffix(".tmp")
        tmp.write_text(json.dumps(new))
        tmp.replace(jobs.prefs)
        return "Preferences saved. Scan again to apply the filters."
    if action == "folder":
        if sys.platform != "darwin":
            return str(ALERTS)
        subprocess.run(["open", str(ALERTS)], check=True)
        return "Opened EmailAlerts in Finder."
    if action == "backup":
        return ctl.backup()
    if action == "resume":
        if not jobs.pdf.exists():
            return "Save your private résumé as " + str(jobs.pdf)
        return reveal(jobs.pdf)
    if action == "add":
        u = fields["url"].strip()
        if chr(92) in u or not u.startswith("https://"):
            raise ValueError("Enter an HTTPS job URL.")
        row = DB.execute("select status from jobs where k=?", (jobs.key(u),)).fetchone()
        if row:
            return "Already tracked as " + row[0]
        jobs.add(fields["company"], fields["title"], u, fields.get("detail", ""))
        return "Saved in New."

    if action in ("receipt", "dismiss"):
        event = int(fields["id"])
        if action == "receipt":
            DB.execute(
                "update jobs set status='applied',stamp=? where status in ('new','pending') and id=(select job from inbox3_events where id=? and done=0 and kind='Application receipt')",
                (jobs.day(), event),
            )
        DB.execute("update inbox3_events set done=1 where id=?", (event,))
        return "Review updated."
    i = int(fields["id"])
    if action == "draft":
        c, t = DB.execute("select company,title from jobs where id=?", (i,)).fetchone()
        if not jobs.pdf.exists():
            return "Save your private résumé as " + str(jobs.pdf)
        if hasattr(jobs, "draft"):
            jobs.draft(i, c, t)
        else:
            msg = EmailMessage()
            msg["X-Unsent"] = "1"
            msg["Subject"] = "Application for " + " ".join(t.split())
            msg.set_content(
                f"Dear Hiring Team,\n\nI am applying for the {t} position at {c}. Please find my résumé attached.\n\nBest regards,\n[Your name]"
            )
            msg.add_attachment(
                jobs.pdf.read_bytes(),
                maintype="application",
                subtype="pdf",
                filename="resume.pdf",
            )
            (jobs.data / f"application-{i}.eml").write_bytes(msg.as_bytes())
        return "Review and personalise before sending. " + reveal(
            jobs.data / f"application-{i}.eml"
        )
    if action not in ("restore", "applied", "pending", "skipped"):
        raise ValueError("Unknown action")
    state = "new" if action == "restore" else action
    DB.execute("update jobs set status=?,stamp=? where id=?", (state, jobs.day(), i))
    return "Moved to " + state.title() + "."


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.send_error(403)
        state = parse_qs(urlsplit(self.path).query).get("status", ["new"])[0]
        if self.path.startswith("/live"):
            results = {k: ctl.observe(k) for k in ctl.TITLE}
            if "?" in self.path:
                for k in results:
                    results[k]["schedule"] = ctl.state(k)
            body = json.dumps(results).encode()
        else:
            global notice
            body = page(state, notice).encode()
            notice = ""
        self.send_response(200)
        self.send_header(
            "Content-Type",
            (
                "application/json"
                if self.path.startswith("/live")
                else "text/html; charset=utf-8"
            ),
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; connect-src 'self'; script-src 'nonce-"
            + TOKEN
            + "'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        global notice
        size = int(self.headers.get("Content-Length", "0"))
        if self.headers.get("Host") != HOST or not 0 < size <= 1000000:
            return self.send_error(403)
        fields = {k: v[0] for k, v in parse_qs(self.rfile.read(size).decode()).items()}
        if fields.get("token") != TOKEN:
            return self.send_error(403)
        try:
            with DB:
                notice = handle(fields["action"], fields)
            if fields["action"] in (
                "applied",
                "pending",
                "skipped",
                "restore",
                "receipt",
            ):
                jobs.backup()
        except Exception as exc:
            notice = "Check your data and retry. " + str(exc)
        self.send_response(303)
        self.send_header(
            "Location",
            (
                self.path
                if self.path in ["/?status=" + s for s in states]
                and fields.get("action") != "add"
                else "/"
            ),
        )
        self.end_headers()


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 8787), Handler) as server:
        print("http://" + HOST + " • Press Control+C to quit")
        threading.Timer(1, webbrowser.open, args=["http://" + HOST]).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            for key in list(ctl.PROC):
                ctl.run(key, False)
