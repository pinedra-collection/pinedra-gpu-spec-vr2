#!/usr/bin/env python3
"""own_pool.py - fitter seeds of this tree on a build server as a pool: SLOTS compiles at a time, each slot taking
the next seed as soon as its last one is done, until a seed has positive timing on every clock.

    tools/probe/own_pool.py HOST FIRST LAST --out DIR [--slots N] [--limit MINUTES] [--quiet H-H]

    HOST          the build server, as for own_sweep.sh (REMOTE_DIR names the directory there, as for own_sweep.sh)
    FIRST LAST    the seeds, in order
    --out DIR     where the log and the results go; a second start with the same DIR goes on where the first stopped
    --slots N     compiles at a time (8)
    --limit MIN   a compile that takes longer is ended (no limit)
    --quiet H-H   on weekdays no seed is started between these hours (a server others use by day): 5-17

Each seed is one call of own_sweep.sh, so everything that script says holds here (the seeds' copies on the server,
where a seed's core file is, the table: `own_sweep.sh HOST` prints all of it at any time). DIR/log.txt gets a line a
seed, DIR/results.txt the seed's row of the table. The pool ends when a seed's worst setup slack and worst hold slack
are both not below 0 (DIR/found names it; the compiles still running are left to finish), when the seeds are used up,
or when a file DIR/stop appears.

A compile goes on on the server when the connection to it is lost, so the pool does not count on the connection: a
seed whose call came back without the server's word that the compile ended is looked for on the server (its container
has the seed's copy mounted) and waited for there, and its row is read from the table afterwards. A second start does
the same with the compiles it finds running, and takes the rows of those that ended meanwhile. So a pool can be
ended (kill it; `own_sweep.sh`'s calls end by themselves) and started again at any time without a compile lost.

Why a pool and a limit (doc/VR2_RTL.md section 22): own_sweep.sh with a list of seeds waits for its slowest compile,
and of this design, which fills the device, about four seeds in ten do not route and some take hours over it. The
long compiles are the congested ones; none of them came out near the target. Run it from a copy of the tree if the
tree is worked on meanwhile: every seed copies the tree as it is then."""
import calendar
import datetime
import os
import re
import signal
import subprocess
import sys
import threading
import time

TREE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SWEEP = os.path.join("tools", "probe", "own_sweep.sh")
REMOTE = os.environ.get("REMOTE_DIR") or os.environ.get("PND_BUILD_DIR") or "pinedra-fw"
ENV = dict(os.environ, PAR="1", LC_ALL="C")
SSH = ["ssh", "-o", "ConnectTimeout=20", "-o", "BatchMode=yes"]
lock = threading.Lock()
halt = threading.Event()
best = [None]
seen = {}                               # compiles(): a server's last answer and when it came


def log(out, text):
    with lock:
        with open(os.path.join(out, "log.txt"), "a") as f:
            f.write("%s %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), text))


def run(cmd, seconds, **kw):
    """a command's (exit code, output); (None, "") when it takes longer than that"""
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         start_new_session=True, **kw)
    try:
        text = p.communicate(timeout=seconds)[0]
        return p.returncode, text
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        return None, ""


def compiles(host):
    """the seeds of this directory that the server is compiling now and the minutes each has run: {seed: minutes};
    None when the server does not answer. A compile is its container, which has the seed's copy mounted."""
    with lock:
        if host in seen and time.time() - seen[host][0] < 40:
            return dict(seen[host][1])
    code, text = run(SSH + [host, "for c in $(docker ps -q); do docker inspect -f"
                                  " '{{.State.StartedAt}} {{range .Mounts}}{{.Source}} {{end}}' $c; done;"
                                  " echo now $(date -u +%s)"], 120)
    now = re.search(r"^now (\d+)$", text, re.M)
    if code != 0 or not now:
        return None
    c = {}
    for start, seed in re.findall(r"^(\S{19})\S* .*/%s/seeds/s(\d+) " % re.escape(REMOTE), text, re.M):
        c[int(seed)] = (int(now.group(1)) - calendar.timegm(time.strptime(start, "%Y-%m-%dT%H:%M:%S"))) / 60
    with lock:
        seen[host] = (time.time(), c)
    return dict(c)


def table(host):
    """own_sweep.sh's table as {seed: row}; None when the server does not answer (or has no seed yet)"""
    code, text = run([SWEEP, host], 300, cwd=TREE, env=ENV)
    if code != 0 or not text.startswith("seed "):
        return None
    return {int(line.split()[0][1:]): line.rstrip() for line in text.splitlines() if re.match(r"s\d+ ", line)}


def values(row):
    """a row's (worst setup slack, worst hold slack); None for a row without them"""
    v = row.split()
    return (float(v[3]), float(v[4])) if len(v) >= 6 and "(" not in row else None       # seed core hdmi worst hold ALMs


def quiet_now(quiet):
    if not quiet:
        return False
    now = datetime.datetime.now()
    return now.isoweekday() < 6 and quiet[0] <= now.hour < quiet[1]


def take(out, last):
    with lock:
        path = os.path.join(out, "next")
        n = int(open(path).read())
        if n > last:
            return None
        with open(path, "w") as f:
            f.write("%d\n" % (n + 1))
        return n


def end_remote(host, seed):
    """end the seed's compile on the server"""
    run(SSH + [host, "for c in $(docker ps -q); do docker inspect -f '{{range .Mounts}}{{.Source}} {{end}}' $c"
                     " | grep -q '/%s/seeds/s%d ' && docker kill $c; done" % (REMOTE, seed)], 120)
    with lock:
        seen.pop(host, None)


def one(host, seed, out, limit, ran):
    """a seed's compile to its end: (its row of the table, the minutes it took), or (None, 0) when it cannot be
    started. ran: None for a new compile, else the minutes that a compile found running on the server has behind it."""
    seedlog = os.path.join(out, "seeds", "s%d.log" % seed)
    for attempt in range(3):
        t0 = time.time() - (ran or 0) * 60
        over = lambda: limit and time.time() - t0 > limit * 60
        text, state = "", "lost"
        if ran is None:
            with open(seedlog, "w") as f:
                p = subprocess.Popen([SWEEP, host, str(seed)], cwd=TREE, env=ENV, stdin=subprocess.DEVNULL, stdout=f,
                                     stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    p.wait(timeout=limit * 60 if limit else None)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
                    state = "over"
            text = open(seedlog).read()
            if state != "over" and "seed %d: build.sh exit" % seed in text:
                state = "said"                              # the server's word that the compile ended
        while state == "lost":                              # the connection went, or the compile was found running
            c = compiles(host)
            if c is not None and seed not in c:
                state = "gone"
            elif c is not None and over():
                state = "over"
            else:
                time.sleep(60)
        if state == "over":
            end_remote(host, seed)
            return "s%-5d (over %d minutes, ended)" % (seed, limit), (time.time() - t0) / 60
        row = None
        if state == "said":
            for line in text.splitlines():
                if line.split()[:1] == ["s%d" % seed]:
                    row = line.rstrip()
        for _ in range(30):
            if row is not None:
                break
            rows = table(host)
            if rows is None:
                time.sleep(60)
            else:
                row = rows.get(seed, "s%-5d (no reports)" % seed)
        row = row or "s%-5d (no row in the table: %s)" % (seed, seedlog)
        minutes = (time.time() - t0) / 60
        if values(row) or minutes >= 3:
            return row, minutes
        # nothing within three minutes is no compile: the server was not reached, or something is wrong there
        log(out, "s%d: not compiled (%s), try %d of 3" % (seed, seedlog, attempt + 1))
        while compiles(host) is None:
            time.sleep(60)
        time.sleep(30)
        ran = None
    halt.set()
    log(out, "s%d could not be compiled: the pool stops" % seed)
    return None, 0


def record(out, seed, row, note):
    with lock:
        with open(os.path.join(out, "results.txt"), "a") as f:
            f.write(row + "\n")
    v = values(row)
    text = row.split(None, 1)[1] if len(row.split()) > 1 else ""
    if v:
        text = "worst setup %.3f, hold %.3f" % v
        with lock:
            if v[1] >= 0 and (best[0] is None or v[0] > best[0][0]):
                best[0] = (v[0], "s%d" % seed)
    log(out, "s%d: %s%s%s" % (seed, text, note, "; the best with hold met: %.3f %s" % best[0] if best[0] else ""))
    if v and v[0] >= 0 and v[1] >= 0:
        with lock:
            with open(os.path.join(out, "found"), "a") as f:
                f.write("s%d\n" % seed)
        log(out, "s%d has positive timing: no further seed is started" % seed)


def worker(host, last, out, limit, quiet, adopt):
    stopped = lambda: os.path.exists(os.path.join(out, "stop")) or os.path.exists(os.path.join(out, "found"))
    while not stopped() and not halt.is_set():
        with lock:
            job = adopt.pop(0) if adopt else None
        if job:
            seed, ran = job
        else:
            if quiet_now(quiet):
                time.sleep(300)
                continue
            seed, ran = take(out, last), None
            if seed is None:
                return
        row, minutes = one(host, seed, out, limit, ran)
        if row is None:
            return
        record(out, seed, row, ", %.0f min" % minutes)


def main():
    args = sys.argv[1:]

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            v = args[i + 1]
            del args[i:i + 2]
            return v
        return default

    out = opt("--out")
    slots = int(opt("--slots", "8"))
    limit = int(opt("--limit", "0"))
    quiet = opt("--quiet")
    quiet = tuple(int(h) for h in quiet.split("-")) if quiet else None
    if len(args) != 3 or not out:
        print(__doc__)
        return 1
    host, first, last = args[0], int(args[1]), int(args[2])
    out = os.path.abspath(out)
    os.makedirs(os.path.join(out, "seeds"), exist_ok=True)
    if not os.path.exists(os.path.join(out, "next")):
        with open(os.path.join(out, "next"), "w") as f:
            f.write("%d\n" % first)
    have = set()
    for line in open(os.path.join(out, "results.txt")) if os.path.exists(os.path.join(out, "results.txt")) else ():
        if re.match(r"s\d+ ", line):
            have.add(int(line.split()[0][1:]))
            v = values(line)
            if v and v[1] >= 0 and (best[0] is None or v[0] > best[0][0]):
                best[0] = (v[0], line.split()[0])
    nxt = int(open(os.path.join(out, "next")).read())
    log(out, "%s: a pool of %d from seed %d to %d%s" % (host, slots, nxt, last,
                                                    ", a compile at most %d minutes" % limit if limit else ""))
    # what an earlier start left: the compiles still running are taken up, the rows of those that ended are read
    running = compiles(host)
    while running is None:
        time.sleep(60)
        running = compiles(host)
    for seed, row in sorted((table(host) or {}).items()):
        if first <= seed < nxt and seed not in have and seed not in running and values(row):
            record(out, seed, row, " (ended while no pool ran)")
            have.add(seed)
    adopt = sorted((seed, ran) for seed, ran in running.items() if first <= seed <= last and seed not in have)
    if adopt:
        log(out, "%d compiles found running: %s" % (len(adopt), " ".join("s%d" % seed for seed, _ in adopt)))
        if adopt[-1][0] >= nxt:
            with open(os.path.join(out, "next"), "w") as f:
                f.write("%d\n" % (adopt[-1][0] + 1))
    threads = [threading.Thread(target=worker, args=(host, last, out, limit, quiet, adopt)) for _ in range(slots)]
    for t in threads:
        with lock:
            new = not adopt
        t.start()
        if new:
            time.sleep(45)              # the starts apart, so that the compiles' busiest minutes do not fall together
    for t in threads:
        t.join()
    log(out, "%s: the pool has ended" % host)
    return 0


if __name__ == "__main__":
    sys.exit(main())
