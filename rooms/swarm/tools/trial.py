#!/usr/bin/env python3
# rooms/swarm/tools/trial.py — tries the whole Swarm room on your workstation
# with the real programs (the pinned PostgreSQL and bitmagnet, the room's own two
# programs in the pinned Python image), without the internet.
#
#   python3 rooms/swarm/tools/trial.py            run it all, then clean up
#   python3 rooms/swarm/tools/trial.py --keep     leave the containers running afterwards
#   python3 rooms/swarm/tools/trial.py --clean    only remove what a run left behind
#
# The run's files (database, archives, the room's state) go into a fresh
# temporary folder, or into the folder SWARM_TRIAL_DIR names; a folder named
# there is emptied before the run. After --keep the run prints its folder;
# `SWARM_TRIAL_DIR=<folder> ... --clean` removes it with the containers.
#
# Everything runs in one network namespace that has a loopback and nothing
# else: no route leads out of it, so nothing here can reach the internet or
# this machine's network, whatever the programs try. The loopback is given a
# few addresses that look like the open internet (45.0.0.x, used only inside
# this sealed namespace, because net/addr.py rejects the documentation
# ranges), and the prober is told to start its DHT node from them, so it
# runs with its address fence as on the server; nobody answers there, so
# checks of torrents against real peers are not tried here. bitmagnet's crawler finds nobody (there is
# nobody), so the index is filled the way an archive is merged: with made-up
# torrents, which bitmagnet then classifies itself.
#
# What is tried, in this order: the database on its socket alone; the valve
# (bitmagnet starts when the keeper says run); bitmagnet's ports and pages;
# the room's own tables; the prober holds no secret; the merge; the search;
# a check of something that is no hash is refused; the findings; the cap (a
# generation ends, is archived, and an empty one begins); the merge of that
# archive into a larger index; the breaker (the disk rule); and the valve's
# last rule (no keeper, no crawl). At the end it prints what the made-up
# index cost: bytes a torrent, the archive's share of its database, each
# container's memory.
#
# PASS/FAIL lines and one RESULT line; exits 1 when anything failed. It
# refuses to run on the server (the containers carry the house's names so
# that the house's own sampler and the findings read them unchanged).
# Standard library only; needs docker.

import hashlib
import json
import lzma
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = os.path.dirname(HERE)
PYTHON = "python:3.14.8-alpine"
POSTGRES = "postgres:16.16-alpine3.24"
BITMAGNET = "ghcr.io/bitmagnet-io/bitmagnet:v0.10.1"
NS = "spielhaus-trial-ns"
NAMES = (NS, "spielhaus-swarm-db", "spielhaus-swarm-crawl", "spielhaus-swarm", "spielhaus-swarm-probe")
KEY, PASSWORD, DB_PASSWORD = "trial-key", "trial-password", "trialdbpw"
PIECES = 700
SIZE = PIECES * (1 << 20)
# the six known torrents the search must find among the made-up ones
KNOWN = ("seeded", "field", "lazy", "partial", "unreachable", "silent")
SYLLABLES = "ka lo mi ren ta vu sol dan pe ri no qua zet bor lin fa gu hesh ito mar".split()
FAILS = []


def say(ok, what, why=""):
    print("%s swarm-trial %s%s" % ("PASS" if ok else "FAIL", what, (": " + why) if why and not ok else ""), flush=True)
    if not ok:
        FAILS.append(what)
    return ok


def docker(*args, check=True, stdin=None, timeout=300):
    done = subprocess.run(["docker", *args], input=stdin, capture_output=True, timeout=timeout)
    if check and done.returncode != 0:
        raise RuntimeError("docker %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace")[-300:]))
    return done.stdout.decode("utf-8", "replace")


def clean(folder):
    docker("rm", "-f", *NAMES, check=False)
    # the database's files belong to this user, but some lie in folders of mode 700 made inside a container
    if os.path.isdir(folder):
        docker("run", "--rm", "--network", "none", "-v", "%s:/trial" % folder, PYTHON, "sh", "-c",
               "rm -rf /trial/* /trial/.[!.]* 2>/dev/null; true", check=False)
        shutil.rmtree(folder, ignore_errors=True)


def wait(what, test, seconds=90, step=1.0):
    deadline = time.monotonic() + seconds
    last = None
    while time.monotonic() < deadline:
        try:
            last = test()
        except Exception as error:  # a test that cannot run yet is "not yet"
            last = None
            why = type(error).__name__
        else:
            why = "not within %d s" % seconds
            if last:
                say(True, what)
                return last
        time.sleep(step)
    say(False, what, why)
    return None


CALL = r"""
import http.client, json, sys
ask = json.load(sys.stdin)
conn = http.client.HTTPConnection("127.0.0.1", 8098, timeout=ask.get("timeout", 60))
headers = {"Authorization": "Bearer " + ask["key"]} if ask.get("key") else {}
body = None
if "body" in ask:
    body = json.dumps(ask["body"]).encode()
    headers["Content-Type"] = "application/json"
conn.request(ask["method"], ask["path"], body=body, headers=headers)
answer = conn.getresponse()
text = answer.read().decode("utf-8", "replace")
try:
    told = json.loads(text)
except ValueError:
    told = None
print(json.dumps({"status": answer.status, "json": told}))
"""


def call(method, path, body=None, key=KEY, timeout=60):
    """(status, JSON) of one call to the room's page, made inside its namespace."""
    ask = {"method": method, "path": path, "key": key, "timeout": timeout}
    if body is not None:
        ask["body"] = body
    out = docker("exec", "-i", NS, "python3", "-I", "-S", "-c", CALL, stdin=json.dumps(ask).encode(),
                 check=False, timeout=timeout + 20)
    try:
        told = json.loads(out)
        return told["status"], told["json"]
    except (ValueError, KeyError):
        return 0, None


def common(name, image):
    return ["run", "-d", "--name", name, "--network", "container:" + NS, "--user",
            "%d:%d" % (os.getuid(), os.getgid()), "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
            "-e", "TZ=UTC"]


def start_database(folder):
    docker(*common("spielhaus-swarm-db", POSTGRES), "-e", "POSTGRES_USER=swarm",
           "-e", "POSTGRES_PASSWORD=" + DB_PASSWORD, "-e", "POSTGRES_DB=bitmagnet",
           "-e", "POSTGRES_INITDB_ARGS=--auth=scram-sha-256", "-e", "PGDATA=/var/lib/postgresql/data/cluster",
           "-v", folder + "/pg:/var/lib/postgresql/data", "-v", folder + "/sock:/var/run/postgresql",
           "--tmpfs", "/dev/shm:size=1g,mode=1777,nosuid,nodev,noexec",
           "--tmpfs", "/tmp:size=64m,mode=1777,nosuid,nodev,noexec", POSTGRES,
           "postgres", "-c", "listen_addresses=", "-c", "unix_socket_directories=/var/run/postgresql",
           "-c", "unix_socket_permissions=0700", "-c", "password_encryption=scram-sha-256")


def start_crawler(folder):
    docker(*common("spielhaus-swarm-crawl", BITMAGNET), "-w", "/tmp", "--entrypoint", "/bin/sh",
           "-e", "HOME=/tmp", "-e", "SWARM_CTL=/ctl",
           "-e", "POSTGRES_DSN=host=/var/run/postgresql user=swarm dbname=bitmagnet password=" + DB_PASSWORD,
           "-e", "HTTP_SERVER_LOCAL_ADDRESS=127.0.0.1:3333", "-e", "HTTP_SERVER_OPTIONS=health,prometheus",
           "-e", "DHT_SERVER_PORT=3334", "-e", "DHT_CRAWLER_SCALING_FACTOR=10", "-e", "TMDB_API_KEY=",
           "-e", "LOG_JSON=true", "-e", "LOG_LEVEL=info",
           "-v", ROOM + "/crawl:/swarm:ro", "-v", folder + "/ctl:/ctl:ro",
           "-v", folder + "/sock:/var/run/postgresql:ro",
           "--tmpfs", "/tmp:size=32m,mode=1777,nosuid,nodev,noexec", BITMAGNET, "/swarm/run.sh")


def start_keeper(folder, cap="0.15", floor="1", hold="5"):
    docker("rm", "-f", "spielhaus-swarm", check=False)
    docker(*common("spielhaus-swarm", PYTHON), "-w", "/app",
           "-e", "SWARM_DATA=/data", "-e", "SWARM_PASSWORD=" + PASSWORD, "-e", "SWARM_API_KEY=" + KEY,
           "-e", "SWARM_DB_PASSWORD=" + DB_PASSWORD, "-e", "SWARM_CAP_GB=" + cap, "-e", "SWARM_ARCHIVE_GB=1",
           "-e", "SWARM_DISK_FLOOR_GB=" + floor, "-e", "SWARM_BASELINE_HOURS=0", "-e", "SWARM_SAMPLE_SECONDS=3",
           "-e", "SWARM_BREAKER_HOLD_SECONDS=" + hold,
           "-v", folder + "/data:/data", "-v", ROOM + "/app:/app:ro", "-v", ROOM + "/www:/www:ro",
           "-v", folder + "/sock:/sock:ro", "-v", folder + "/ctl:/ctl", "-v", folder + "/door:/door",
           "-v", folder + "/archive:/archive", "-v", folder + "/host:/host:ro",
           "--tmpfs", "/tmp:size=64m,mode=1777,nosuid,nodev,noexec", PYTHON,
           "python3", "-B", "-E", "-s", "/app/main.py")
    return wait("the room's page answers", lambda: call("GET", "/swarm/ping", key=None)[0] == 200, 40)


def start_prober(folder):
    docker(*common("spielhaus-swarm-probe", PYTHON), "-w", "/app", "-e", "SWARM_DOOR=/door/door.sock",
           "-e", "SWARM_PROBE_PORT=3336", "-e", "SWARM_PROBE_BOOTSTRAP=45.0.0.1:6881,45.0.0.2:6881",
           "-v", ROOM + "/app:/app:ro", "-v", folder + "/door:/door:ro",
           "--tmpfs", "/tmp:size=16m,mode=1777,nosuid,nodev,noexec", PYTHON,
           "python3", "-B", "-E", "-s", "/app/probe.py")


def info_hash(name):
    return hashlib.sha1(("swarm trial " + name).encode()).hexdigest()


def made_up(count, seed):
    """`count` made-up torrents as archive lines."""
    rng = random.Random(seed)
    now = int(time.time())
    shapes = ("{t}.S{a:02d}E{b:02d}.1080p.WEB.x264-{g}", "{t} ({y}) 720p BluRay x265 {g}", "{t} - {u} [FLAC]",
              "{t}.{y}.2160p.UHD.HDR-{g}", "{t} {u} (epub)", "{t}.v{a}.{b}.Linux.x64")
    lines = []
    for _ in range(count):
        title = " ".join("".join(rng.choice(SYLLABLES) for _ in range(rng.randint(1, 3))).capitalize()
                         for _ in range(rng.randint(1, 3)))
        name = rng.choice(shapes).format(t=title.replace(" ", "."), u=title[::-1].title(), a=rng.randint(1, 9),
                                         b=rng.randint(1, 24), y=rng.randint(1995, 2026),
                                         g="".join(rng.choice("ABCDEFGHKLMNPRSTX") for _ in range(4)))
        files = rng.choice((0, 0, 1, 3, 8, 25, 60))
        size = rng.randint(5 << 20, 30 << 30)
        line = {"h": "%040x" % rng.getrandbits(160), "n": name, "s": size, "c": now - rng.randint(0, 86400),
                "fs": "multi" if files else "single",
                "src": [rng.choice((0, 0, 1, 2, 5, 40)), rng.randint(0, 9), now - rng.randint(0, 86400)]}
        if files:
            line["fc"] = files
            line["f"] = [["%s/%s.%03d.%s" % (name, title.split()[0].lower(), index,
                                             rng.choice(("mkv", "mp4", "flac", "nfo", "srt", "jpg"))),
                          max(1, size // files)] for index in range(files)]
        lines.append(line)
    return lines


def write_archive(folder, generation, lines):
    """Lay a torrents file into the archive folder as the room writes one (its .json too)."""
    stem = os.path.join(folder, "archive", "gen-%04d" % generation)
    with lzma.open(stem + ".torrents.jsonl.xz", "wt", encoding="utf-8", preset=1) as packed:
        packed.write(json.dumps({"swarm_archive": 1, "generation": generation, "what": "torrents"}) + "\n")
        for line in lines:
            packed.write(json.dumps(line, ensure_ascii=False) + "\n")
    with lzma.open(stem + ".checks.jsonl.xz", "wt", encoding="utf-8", preset=1) as packed:
        packed.write(json.dumps({"swarm_archive": 1, "generation": generation, "what": "checks"}) + "\n")
    sizes = [os.path.getsize(stem + part) for part in (".torrents.jsonl.xz", ".checks.jsonl.xz")]
    with open(stem + ".json", "w", encoding="ascii") as handle:
        json.dump({"swarm_archive": 1, "generation": generation, "torrents": len(lines), "checks": 0,
                   "torrents_bytes": sizes[0], "checks_bytes": sizes[1], "db_bytes": 0, "ended": int(time.time())},
                  handle)


def merge(generation, seconds=600):
    status, _ = call("POST", "/swarm/api/archives/%d/merge" % generation)
    if status != 200:
        return None
    return wait("the merge of archive %d ends" % generation,
                lambda: (lambda m: m if m and m.get("running") is False and m.get("generation") == generation
                         else None)(call("GET", "/swarm/api/state")[1]["merge"]), seconds, 2.0)


def latest():
    return (call("GET", "/swarm/api/state")[1] or {}).get("latest", {})


def events(kind):
    return [event for event in (call("GET", "/swarm/api/events")[1] or {}).get("events", [])
            if event["kind"] == kind]


def crawler_held():
    return docker("exec", "spielhaus-swarm-crawl", "cat", "/tmp/swarm-crawl.state", check=False).strip() == "held"


def memory():
    out = docker("stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", check=False)
    return {line.split()[0].replace("spielhaus-", ""): line.split()[1] for line in out.splitlines() if line.split()}


def run(folder):
    began = time.monotonic()
    for part in ("pg", "sock", "ctl", "door", "archive", "host", "data"):
        os.makedirs(os.path.join(folder, part), mode=0o700)
    os.chmod(os.path.join(folder, "host"), 0o755)

    # --- the closed namespace -----------------------------------------------------------
    docker("run", "-d", "--name", NS, "--network", "none", "--cap-add", "NET_ADMIN", PYTHON, "sleep", "infinity")
    # 45.0.0.x only inside this sealed namespace: net/addr.py rejects the documentation ranges
    docker("exec", NS, "sh", "-c", "for i in $(seq 1 30); do ip addr add 45.0.0.$i/32 dev lo; done")
    docker("exec", "-d", NS, "python3", "-m", "http.server", "9999", "--bind", "127.0.0.1")   # the tunnel's probe
    shape = docker("exec", NS, "sh", "-c", "ls /sys/class/net | tr '\\n' ' '; ip route | wc -l").split()
    say(shape == ["lo", "0"], "the namespace has a loopback and no route out", " ".join(shape))

    # --- the database ---------------------------------------------------------------------
    start_database(folder)
    ready = "wget -q -S -T 4 -O /dev/null http://127.0.0.1:9999 2>&1 | grep -q 'HTTP/' && " \
            "pg_isready -q -h /var/run/postgresql -U swarm -d postgres"
    wait("the database is ready (the compose file's own health check)",
         lambda: subprocess.run(["docker", "exec", "spielhaus-swarm-db", "sh", "-c", ready]).returncode == 0, 60)
    listening = docker("exec", NS, "sh", "-c", "netstat -ltn | tail -n +3 | awk '{print $4}' | sort | tr '\\n' ' '")
    say(listening.split() == ["127.0.0.1:9999"], "the database listens on no network port", listening)

    # --- the room's program, the crawler, the valve ----------------------------------------
    start_crawler(folder)
    time.sleep(3)
    say(crawler_held(), "without a valve bitmagnet is not started")
    if not start_keeper(folder):
        return
    say(call("GET", "/swarm/api/state", key=None)[0] == 401 and call("GET", "/swarm/api/state", key="wrong")[0] == 401,
        "the room's calls refuse a missing and a wrong key")
    wait("the keeper opens the valve and bitmagnet starts", lambda: not crawler_held(), 60)
    wait("bitmagnet made its tables and the room its own",
         lambda: (call("GET", "/swarm/api/state")[1] or {}).get("schema_ok"), 120)
    pages = docker("exec", "spielhaus-swarm-crawl", "sh", "-c",
                   "for p in status metrics graphql webui import torznab/ debug/pprof/; do "
                   "printf '%s ' $(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:3333/$p); done")
    say(pages.split() == ["200", "200", "404", "404", "404", "404", "404"],
        "bitmagnet offers its health page and its numbers and nothing else", pages)
    ports = docker("exec", NS, "sh", "-c", "netstat -lntu | tail -n +3 | awk '{print $1 \":\" $4}' | sort | tr '\\n' ' '")
    say(set(ports.split()) == {"tcp:0.0.0.0:8098", "tcp:127.0.0.1:3333", "tcp:127.0.0.1:9999", "udp:0.0.0.0:3334"},
        "the namespace listens on the page's port, bitmagnet's two and nothing else", ports)

    # --- the prober ---------------------------------------------------------------------------
    start_prober(folder)
    wait("the prober runs", lambda: docker("inspect", "-f", "{{.State.Running}}", "spielhaus-swarm-probe",
                                           check=False).strip() == "true", 30)
    secrets = docker("exec", "spielhaus-swarm-probe", "python3", "-I", "-S", "-c",
                     "import os; print(sum(1 for k in os.environ if 'PASSWORD' in k or 'KEY' in k))").strip()
    say(secrets == "0", "the prober holds no password and no key", secrets)

    # --- the merge, the classifier, the search -----------------------------------------------
    known = [{"h": info_hash(name), "n": "Trialword %s Sample.2024.1080p.WEB.x264-TEST" % name, "s": SIZE,
              "c": int(time.time()) - 7200, "fs": "single",
              "src": [3 if name in ("seeded", "partial", "unreachable", "silent") else 0, 1, int(time.time()) - 7200]}
             for name in KNOWN]
    write_archive(folder, 9000, known + made_up(3000, 1))
    told = merge(9000)
    say(bool(told) and told.get("new") == 3006 and told.get("jobs", 0) >= 15, "an archive is merged into the index",
        json.dumps(told))
    wait("bitmagnet classified what was merged",
         lambda: latest().get("n_torrent_contents", 0) >= 2900, 300, 3.0)
    status, found = call("GET", "/swarm/api/search?q=trialword+sample&order=claim&limit=50")
    hits = {row["h"] for row in (found or {}).get("results", [])}
    say(status == 200 and hits == {info_hash(name) for name in KNOWN}, "the search finds the six known torrents",
        "HTTP %d, %d found" % (status, len(hits)))
    say(call("GET", "/swarm/api/search?q=" + info_hash("seeded"))[1]["how"] == "hash",
        "a full hash finds its torrent")
    odd = call("GET", "/swarm/api/search?q=%27%3B+DROP+TABLE+torrents%3B--")
    say(odd[0] == 200 and latest().get("n_torrents", 0) >= 3000, "what is typed never becomes a statement")

    # --- the checks -----------------------------------------------------------------------------
    say(call("POST", "/swarm/api/checks", {"hashes": ["nonsense"]})[0] == 400, "a check of something that is no hash is refused")

    # --- the house's sampler and the findings -----------------------------------------------------
    for _ in range(3):
        subprocess.run([sys.executable, "-I", "-S", "-B", os.path.join(HERE, "hostsample.py"),
                        os.path.join(folder, "host"), os.path.join(folder, "data", "events.jsonl")],
                       capture_output=True, timeout=60)
        time.sleep(2)
    host_lines = [json.loads(line) for name in os.listdir(os.path.join(folder, "host")) if name.endswith(".jsonl")
                  for line in open(os.path.join(folder, "host", name), encoding="ascii")]
    say(len(host_lines) == 3 and {"swarm", "swarm-db", "swarm-crawl", "swarm-probe"} <= set(host_lines[-1]["c"])
        and host_lines[-1]["c"]["swarm-db"].get("mem", 0) > 0,
        "the house's sampler writes a line about every container", "%d line(s)" % len(host_lines))
    status, found = call("GET", "/swarm/api/findings?days=1", timeout=120)
    say(status == 200 and found["host_lines"] == 3 and "swarm-db" in found["room"] and found["advice"],
        "the findings read the notebook and the sampler's lines", "HTTP %d" % status)
    kept = [os.path.isfile(os.path.join(folder, part, "before.json")) for part in ("data", "host")]
    say(kept == [True, True] and found["before"] in ("since_boot", "none")
        and (found["before"] == "none" or found["house"]["baseline"]["hours"] > 1),
        "the room and the sampler each kept a picture of the time before the room", "%s, %s" % (kept, found.get("before")))

    # --- the cap: a generation ends ---------------------------------------------------------------
    size = lambda: latest().get("db_bytes", 0) + latest().get("wal_bytes", 0)
    before = latest()
    batch = 9001
    while size() <= 0.15 * 1024 ** 3 and batch < 9012 and not events("rotation_begin"):
        write_archive(folder, batch, made_up(6000, batch))
        merge(batch)
        batch += 1
    full = latest()
    wait("the cap ends the generation", lambda: events("generation_started"), 240, 3.0)
    state = call("GET", "/swarm/api/state")[1]
    archived = [meta for meta in state["archives"] if meta["generation"] == 1]
    say(state["generation"] == 2 and len(archived) == 1 and archived[0]["torrents"] >= 3000,
        "generation 1 was archived and generation 2 began", json.dumps(state["history"][-1:]))
    wait("the new generation's index is empty and bitmagnet runs again",
         lambda: (lambda s: s["schema_ok"] and s["latest"].get("n_torrents", 1) == 0 and s["valve"][0] == "run")(
             call("GET", "/swarm/api/state")[1]), 180, 3.0)
    say(call("POST", "/swarm/api/control", {"do": "rotate", "generation": 1})[0] == 409,
        "ending a generation by hand wants the right generation named")
    say(call("POST", "/swarm/api/archives/1/merge")[0] == 409,
        "an archive that would not fit under the cap is not merged")

    # --- the archive is good for a merge ------------------------------------------------------------
    for name in os.listdir(os.path.join(folder, "archive")):
        if name.startswith("gen-9"):
            os.unlink(os.path.join(folder, "archive", name))
    start_keeper(folder, cap="4")
    wait("the room is ready again", lambda: (call("GET", "/swarm/api/state")[1] or {}).get("schema_ok"), 120, 2.0)
    told = merge(1)
    say(bool(told) and told.get("new") == archived[0]["torrents"],
        "the archived generation is merged back, torrent for torrent", json.dumps(told))

    # --- the breaker (the disk rule) and the valve's last rule ---------------------------------------
    start_keeper(folder, cap="4", floor="90000")
    wait("the breaker opens when the disk is below its floor",
         lambda: (call("GET", "/swarm/api/state")[1] or {}).get("breaker", {}).get("state") == "open", 60, 2.0)
    wait("an open breaker ends bitmagnet", crawler_held, 60)
    start_keeper(folder, cap="4")
    wait("the breaker closes when the server is well and its hold time is over",
         lambda: (call("GET", "/swarm/api/state")[1] or {}).get("breaker", {}).get("state") == "closed", 90, 2.0)
    wait("bitmagnet runs again", lambda: not crawler_held(), 60)
    docker("stop", "-t", "5", "spielhaus-swarm")
    waited = time.monotonic()
    wait("without the keeper the crawl ends by itself", crawler_held, 130, 3.0)
    print("swarm-trial: note: the crawler stopped %d s after the keeper" % (time.monotonic() - waited))

    # --- what it cost -------------------------------------------------------------------------------
    torrents = max(1, full.get("n_torrents", 1))
    print("swarm-trial: note: %d made-up torrents took %.0f MB of database (%.0f bytes a torrent, with files "
          "%.0f MB, search rows %.0f MB) and %.0f MB of journal" % (
              torrents, full.get("db_bytes", 0) / 1e6, (full.get("db_bytes", 0) - before.get("db_bytes", 0))
              / max(1, torrents - before.get("n_torrents", 0)), full.get("sz_torrent_files", 0) / 1e6,
              full.get("sz_torrent_contents", 0) / 1e6, full.get("wal_bytes", 0) / 1e6))
    if archived:
        print("swarm-trial: note: the archive of generation 1 is %.2f MB for a database of %.0f MB (%.1f %%)" % (
            archived[0]["bytes"] / 1e6, archived[0]["db_bytes"] / 1e6,
            100.0 * archived[0]["bytes"] / max(1, archived[0]["db_bytes"])))
    print("swarm-trial: note: memory now: %s" % ", ".join("%s %s" % item for item in sorted(memory().items())))
    print("swarm-trial: note: %d s in all" % (time.monotonic() - began))


def main(argv):
    if os.path.isdir("/etc/server"):
        print("swarm-trial: this is the server: the trial is for a local machine")
        return 2
    folder = os.environ.get("SWARM_TRIAL_DIR", "")
    folder = os.path.abspath(folder) if folder else ""
    clean(folder)                     # the containers of an earlier run, and the folder SWARM_TRIAL_DIR names
    if argv == ["--clean"]:
        return 0
    if not folder:
        folder = tempfile.mkdtemp(prefix="spielhaus-swarm-trial.")
    try:
        run(folder)
    except Exception as error:  # the trial's own failure is a FAIL line, and the cleanup still runs
        say(False, "the trial itself", "%s: %s" % (type(error).__name__, str(error)[:300]))
    finally:
        if "--keep" not in argv:
            clean(folder)
        else:
            print("swarm-trial: note: kept the containers and the folder %s (SWARM_TRIAL_DIR=%s ... --clean "
                  "removes them)" % (folder, folder))
    print("RESULT swarm-trial %s" % ("pass" if not FAILS else "fail=%d" % len(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
