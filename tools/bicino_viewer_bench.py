#!/usr/bin/env python3
"""Matched Bicino replay with and without the browser viewer: where does live wall time go?

    python3 tools/bicino_viewer_bench.py --rounds 5 --seconds 20

Runs the cached firmware snapshot (tools/bicino.py setup) with the same guest-time script in
four arms, interleaved per round:

  capture   no web server, unpaced: pure execution cost (what `bicino.py run` does)
  realtime  no web server, paced to real time (--realtime): the pacing clock alone
  web       --web, nobody connected: pacing plus the per-push display/console snapshot work
  viewer    --web plus a headless Chrome on the live page: streaming and in-page handling

Each arm reports wall time, emulator CPU time (wait4 rusage), retired instructions and the
guest's own stop line; the viewer arm adds the page's frame arrivals, message-handler time,
display-frame-to-animation-frame delay, the emulator's realtime `stat` messages (behind,
resyncs, speed) and Chrome's CPU time. Raw output stays in .local/bicino/viewer-bench/; the
summary carries numbers and hashes only, no serial text or pixels.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

import bicino as capture

ARMS = ("capture", "realtime", "web", "viewer")
STOP = re.compile(r"stop: (?P<reason>[^—]+)— core0 (?P<c0>\d+) \+ core1 (?P<c1>\d+) insns in (?P<wall>[\d.]+)s wall.*?emulated (?P<emu>[\d.]+)s")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url, process, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"process exited before serving {url}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                return response.read()
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"timed out waiting for {url}")


def group_cpu_seconds(pgid):
    # Every Chrome process (browser, renderer, GPU, utility) shares the session's process group.
    out = subprocess.run(["ps", "-g", str(pgid), "-o", "time="], capture_output=True, text=True).stdout.split()
    total = 0.0
    for field in out:
        parts = [float(p) for p in re.split(r"[:]", field)]
        total += sum(v * 60 ** i for i, v in enumerate(reversed(parts)))
    return total


def quiet(limit):
    started = time.monotonic()
    while limit is not None and os.getloadavg()[0] >= limit:
        time.sleep(5)
    return round(time.monotonic() - started, 1)


def run_arm(arm, args, firmware, rom, manifest, storage, directory):
    directory.mkdir(parents=True)
    ns = argparse.Namespace(seconds=args.seconds, script=args.script, emulator_arg=list(args.emulator_arg))
    command = capture.command_for(ns, firmware, rom, directory, manifest, storage)
    port = None
    if arm == "realtime":
        command.append("--realtime")
    elif arm in ("web", "viewer"):
        port = free_port()
        command += ["--web", str(port), "--web-dir", str(capture.ROOT / "web")]
    (directory / "command.json").write_text(json.dumps(command, indent=2) + "\n")
    chrome = viewer = profile = None
    record = {"arm": arm, "loadBefore": os.getloadavg()}
    try:
        if arm == "viewer":
            # Chrome is up before the emulator starts, so its startup is not charged to the replay.
            debug = free_port()
            profile = tempfile.mkdtemp(prefix="bicino-viewer-chrome-")
            chrome = subprocess.Popen([args.chrome, "--headless=new", "--no-first-run", "--no-default-browser-check",
                                       "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                                       "--remote-debugging-address=127.0.0.1", f"--remote-debugging-port={debug}",
                                       f"--user-data-dir={profile}", "about:blank"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            wait_http(f"http://127.0.0.1:{debug}/json/version", chrome)
            chrome_cpu_before = group_cpu_seconds(chrome.pid)
        with (directory / "serial.log").open("wb") as serial, (directory / "emulator.log").open("wb") as emulator:
            started = time.monotonic()
            process = subprocess.Popen(command, cwd=capture.ROOT, stdout=serial, stderr=emulator)
            if arm == "viewer":
                wait_http(f"http://127.0.0.1:{port}/", process)
                record["viewerStartSeconds"] = round(time.monotonic() - started, 3)
                viewer = subprocess.Popen(["node", str(Path(__file__).with_name("bicino_viewer.mjs")), str(debug),
                                           f"http://127.0.0.1:{port}/{args.page}", str(directory / "viewer.json")],
                                          stdout=subprocess.DEVNULL, stderr=(directory / "viewer.log").open("wb"))
            _, status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
            wall = time.monotonic() - started
        if viewer is not None:
            viewer.send_signal(signal.SIGTERM)
            viewer.wait(timeout=30)
        if chrome is not None:
            record["chromeCpuSeconds"] = round(group_cpu_seconds(chrome.pid) - chrome_cpu_before, 3)
    finally:
        for child in (viewer, chrome):
            if child is not None and child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        if profile:
            shutil.rmtree(profile, ignore_errors=True)
    log = (directory / "emulator.log").read_text(errors="replace")
    stop = STOP.search(log)
    serial = (directory / "serial.log").read_text(errors="replace")
    record.update({
        "returncode": process.returncode, "wallSeconds": round(wall, 3),
        "cpuSeconds": round(usage.ru_utime + usage.ru_stime, 3), "userSeconds": round(usage.ru_utime, 3),
        "systemSeconds": round(usage.ru_stime, 3), "maxRssMiB": round(usage.ru_maxrss / 2**20, 1),
        "stop": stop.group("reason").strip() if stop else None,
        "instructions": int(stop.group("c0")) + int(stop.group("c1")) if stop else None,
        "emulatedSeconds": float(stop.group("emu")) if stop else None,
        "bootReady": bool(re.search(r"BOOT_STAGE .*event=ready .*name=ready", serial)),
        "guestPanic": bool(re.search(r"assert failed:|Guru Meditation|panic'ed|abort\(\) was called|Stack smashing", serial)),
        "loadAfter": os.getloadavg(),
    })
    record["realtimeRatio"] = round(record["emulatedSeconds"] / wall, 4) if record["emulatedSeconds"] else None
    if arm == "viewer":
        record["viewer"] = viewer_summary(json.loads((directory / "viewer.json").read_text()))
    return record


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 3)


def viewer_summary(raw):
    b, m = raw["bench"], raw["metrics"]
    frames = b["frames"]
    gaps = [later["at"] - earlier["at"] for earlier, later in zip(frames, frames[1:])]
    to_raf = [f["toAnimationFrameMs"] for f in frames if "toAnimationFrameMs" in f]
    stats = b["stats"]
    span = (stats[-1][0] - stats[0][0]) / 1000 if len(stats) > 1 else None
    return {"browser": raw["version"]["browser"], "messages": b["messages"], "bytes": b["bytes"],
            "displayFrames": len(frames), "displayFrameBytes": frames[0]["bytes"] if frames else None,
            "frameGapMs": {"p50": pct(gaps, .5), "p95": pct(gaps, .95), "max": pct(gaps, 1)},
            "frameHandlerMs": {"p50": pct([f["handlerMs"] for f in frames], .5), "p95": pct([f["handlerMs"] for f in frames], .95),
                               "max": pct([f["handlerMs"] for f in frames], 1)},
            "frameToAnimationFrameMs": {"p50": pct(to_raf, .5), "p95": pct(to_raf, .95), "max": pct(to_raf, 1)},
            "allHandlersMs": round(sum(b["handlerMs"]), 1), "longTasks": b["longTasks"],
            "rendererTaskSeconds": round(m.get("TaskDuration", 0), 3), "rendererScriptSeconds": round(m.get("ScriptDuration", 0), 3),
            "statGuestSeconds": [stats[0][1], stats[-1][1]] if stats else None, "statWallSeconds": round(span, 3) if span else None,
            "finalBehindSeconds": stats[-1][2] if stats else None, "maxBehindSeconds": max((s[2] for s in stats), default=None),
            "resyncs": stats[-1][3] if stats else None,
            "speedMedian": statistics.median([s[4] for s in stats if s[4] is not None]) if any(s[4] is not None for s in stats) else None}


def spread(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"median": round(statistics.median(values), 3), "min": round(min(values), 3), "max": round(max(values), 3),
            "stdev": round(statistics.stdev(values), 3) if len(values) > 1 else 0.0}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--seconds", type=float, default=20, help="Guest seconds per arm")
    parser.add_argument("--script", type=Path, default=capture.ROOT / "examples/bicino175/touch.txt")
    parser.add_argument("--arms", nargs="+", default=list(ARMS), choices=ARMS)
    parser.add_argument("--page", default="run.html", help="Live page path under the emulator's web server")
    parser.add_argument("--max-load", type=float, help="Wait for the 1-minute load average to drop below this before each arm")
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--emulator-arg", action="append", default=[])
    parser.add_argument("--chrome", default=os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
    args = parser.parse_args()
    storage = {"mode": "no-card-substitution"}
    manifest, firmware, rom = capture.prepare(argparse.Namespace(firmware_dir=None, no_build=args.no_build))
    out = capture.LOCAL / "viewer-bench" / dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rows = []
    for round_ in range(1, args.rounds + 1):
        # Rotate the arm order so no arm always follows the same neighbour.
        order = args.arms[round_ - 1:] + args.arms[:round_ - 1]
        for arm in order:
            waited = quiet(args.max_load)
            print(f"round {round_}/{args.rounds} {arm}", flush=True)
            row = {"round": round_, "loadWaitSeconds": waited,
                   **run_arm(arm, args, firmware, rom, manifest, storage, out / f"{round_}-{arm}")}
            rows.append(row)
            (out / "runs.json").write_text(json.dumps(rows, indent=2) + "\n")
            print(json.dumps({k: row.get(k) for k in ("arm", "wallSeconds", "cpuSeconds", "realtimeRatio", "instructions", "bootReady")}), flush=True)
    arms = {}
    for arm in args.arms:
        mine = [r for r in rows if r["arm"] == arm]
        arms[arm] = {"runs": len(mine), "allBootReady": all(r["bootReady"] for r in mine), "anyPanic": any(r["guestPanic"] for r in mine),
                     "instructions": sorted({r["instructions"] for r in mine}),
                     **{key: spread([r[key] for r in mine]) for key in ("wallSeconds", "cpuSeconds", "realtimeRatio", "maxRssMiB")}}
        if arm == "viewer":
            v = [r["viewer"] for r in mine]
            arms[arm]["chromeCpuSeconds"] = spread([r.get("chromeCpuSeconds") for r in mine])
            arms[arm]["viewer"] = {key: spread([x[key] for x in v]) for key in
                                   ("displayFrames", "bytes", "allHandlersMs", "rendererTaskSeconds", "longTasks", "resyncs", "maxBehindSeconds", "speedMedian")}
            for key in ("frameGapMs", "frameHandlerMs", "frameToAnimationFrameMs"):
                arms[arm]["viewer"][key] = {q: spread([x[key][q] for x in v]) for q in ("p50", "p95", "max")}
            arms[arm]["viewer"]["displayFrameBytes"] = v[0]["displayFrameBytes"]
            arms[arm]["viewer"]["browser"] = v[0]["browser"]
    summary = {"schema": 1, "rounds": args.rounds, "guestSeconds": args.seconds, "maxLoad": args.max_load,
               "script": {"path": str(args.script.relative_to(capture.ROOT)) if args.script.is_relative_to(capture.ROOT) else args.script.name,
                          "sha256": capture.sha(args.script)},
               "firmwareSha256": manifest["sha256"].get("firmware.bin"), "emulatorCommit": capture.git("rev-parse", "HEAD"),
               "emulatorDirty": bool(capture.git("status", "--porcelain")),
               "emulatorBinarySha256": capture.sha(capture.ROOT / "target/release/esp32sim"),
               "host": {"machine": os.uname().machine, "cpu": subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()},
               "arms": arms, "runs": rows}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    for arm, r in arms.items():
        print(f"{arm:>9}: wall {r['wallSeconds']['median']:.2f} s, CPU {r['cpuSeconds']['median']:.2f} s, "
              f"realtime {r['realtimeRatio']['median']:.3f}x, insns {r['instructions']}")
    print(f"summary: {out / 'summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
