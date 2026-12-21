import datetime, fcntl, os, plistlib, subprocess, sys, time, sqlite3
from pathlib import Path
import jobs

BASE = jobs.root
DATA = jobs.data
PROC = {}
LABEL = {"boards": jobs.label, "mail": "org.applypilot-job-search-automation.community.mail"}
TITLE = {"boards": "Board scan", "mail": "Mail check"}


def ctl(*args):
    return subprocess.run(
        ["launchctl", *args], capture_output=True, text=True, timeout=10
    )


def domain():
    return "gui/" + str(os.getuid())


def file_for(k):
    return jobs.agent.with_name(LABEL[k] + ".plist")


def loaded(k):
    result = ctl("print", domain() + "/" + LABEL[k])
    if (
        result.returncode
        and result.returncode not in (3, 113)
        and not any(
            s in result.stderr.lower()
            for s in ("could not find service", "no such process")
        )
    ):
        raise RuntimeError("Cannot read macOS scheduler. Check launchctl.")
    return not result.returncode


def state(k):
    if sys.platform != "darwin":
        return "Unavailable"
    path = file_for(k)
    try:
        on = loaded(k)
        if not path.exists():
            return "Unknown" if on else "Off"
        info = plistlib.loads(path.read_bytes())
        args = info["ProgramArguments"]
        if info["Label"] != LABEL[k] or Path(args[1]).name not in (
            "control31.py",
            "jobs.py",
            "daily3.py",
        ):
            return "Unknown"
        if not on:
            return "Inactive"
        if Path(args[1]).name == "daily3.py":
            return "Legacy combined"
        if Path(args[1]).name == "jobs.py":
            return "Legacy 8 AM"
        return "On"
    except Exception:
        return "Unknown"


def python(k):
    return sys.executable


def configure(k, enable):
    status = state(k)
    if status in ("Unknown", "Unavailable"):
        raise RuntimeError("Schedule unavailable. No changes made.")
    if k == "mail" and enable and state("boards") == "Legacy combined":
        raise RuntimeError("Stop the legacy combined schedule first.")
    p = file_for(k)
    p.parent.mkdir(exist_ok=True, parents=True)
    if not enable:
        if loaded(k):
            res = ctl("bootout", domain() + "/" + LABEL[k])
            if res.returncode:
                raise RuntimeError("Could not stop schedule. Check launchctl.")
            for _ in range(20):
                if not loaded(k):
                    break
                time.sleep(0.1)
            if loaded(k):
                raise RuntimeError("Still stopping. Refresh in a moment.")
        if p.exists():
            (DATA / ("prior-" + k + ".plist")).write_bytes(p.read_bytes())
            p.unlink()
        if state(k) != "Off":
            raise RuntimeError("Could not verify schedule removal.")
        return "Schedule stopped. No more scheduled runs."
    if status != "Off":
        raise RuntimeError("Schedule changed. Refresh and check its state.")
    cfg = {
        "Label": LABEL[k],
        "ProgramArguments": [python(k), str(BASE / "control31.py"), k],
        "EnvironmentVariables": {"AJ_HOME": str(DATA)},
        "StandardOutPath": str(DATA / (k + ".log")),
        "StandardErrorPath": str(DATA / (k + "-errors.log")),
    }
    if k == "boards":
        cfg["StartCalendarInterval"] = [dict(Hour=h, Minute=0) for h in (8, 13, 19)]
    else:
        cfg["StartInterval"] = 900
    p.write_bytes(plistlib.dumps(cfg))
    if ctl("bootstrap", domain(), str(p)).returncode or state(k) != "On":
        if not loaded(k):
            p.unlink(missing_ok=True)
        raise RuntimeError("Could not verify launchd registration. Refresh to check.")
    return TITLE[k] + " schedule started."


def stamp(k, msg):
    f = DATA / (k + ".result")
    tmp = f.with_suffix(".tmp" + str(os.getpid()))
    tmp.write_text(datetime.datetime.now().strftime("%d %b %H:%M") + " · " + msg)
    tmp.replace(f)


def busy(k):
    with (DATA / (k + ".lock")).open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def worker(k):
    with (DATA / (k + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        try:
            if k == "boards":
                jobs.scan()
                import re

                lines = (DATA / "scan.txt").read_text().splitlines()[1:]
                n = sum(bool(re.search(r": [0-9]+ /", line)) for line in lines)
                msg = f"{n}/{len(lines)} boards reached" + (
                    " · Check scan.txt" if n != len(lines) or not n else ""
                )
            else:
                import inbox3

                msg = inbox3.sync()
            stamp(k, msg)
        except Exception as exc:
            stamp(k, "Failed · " + type(exc).__name__)
            raise


def observe(k):
    p = PROC.get(k)
    if p and p.poll() is not None:
        PROC.pop(k)
        if p.returncode:
            stamp(k, "Failed · see " + k + "-errors.log")
    f = DATA / (k + ".result")
    return dict(
        manual=k in PROC,
        active=k in PROC or busy(k),
        result=f.read_text() if f.exists() else "No completed check yet",
    )


def run(k, on):
    current = observe(k)
    if not on:
        p = PROC.get(k)
        if not p:
            return "Manual check already finished."
        p.terminate()
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        PROC.pop(k)
        if p.returncode == 0:
            return "Check already completed."
        stamp(k, "Stopped · previous results retained")
        return TITLE[k] + " stopped."
    if current["active"]:
        return TITLE[k] + " already running."
    with (DATA / (k + "-errors.log")).open("a") as log:
        PROC[k] = subprocess.Popen(
            [python(k), str(BASE / "control31.py"), k],
            stdout=subprocess.DEVNULL,
            stderr=log,
        )
    return TITLE[k] + " started."


def backup():
    name = "manual-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".db"
    with sqlite3.connect(DATA / name) as dest:
        jobs.db.backup(dest)
        if dest.execute("pragma quick_check").fetchone()[0] != "ok":
            raise RuntimeError("Backup check failed")
    return "Verified backup · " + name


if __name__ == "__main__":
    worker(sys.argv[1])
