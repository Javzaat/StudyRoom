import csv
import json
import re
import subprocess
import sys
import time

from pathlib import Path
from datetime import datetime
from urllib.request import urlopen

run = Path(sys.argv[1])
master = int(sys.argv[2])
duration = 1800

url = "http://127.0.0.1:5051/health"

def processes():
    output = subprocess.check_output(
        ["ps", "-axo", "pid=,ppid=,rss="],
        text=True,
    )

    rows = [
        tuple(map(int, line.split()))
        for line in output.splitlines()
        if line.strip()
    ]

    return {
        pid: rss
        for pid, ppid, rss in rows
        if pid == master or ppid == master
    }

initial = processes()

assert master in initial
assert len(initial) == 3, initial

server_log = Path("evidence/reliability/server.log")
log_offset = server_log.stat().st_size

print("StudyRoom | Reliability monitoring")
print("Initial processes:", initial)
print("Waiting for JMeter workload...")

jtl = run / "results.jtl"
deadline = time.monotonic() + 60

while time.monotonic() < deadline:
    if jtl.exists():
        with jtl.open() as f:
            if f.readline() and f.readline():
                break
    time.sleep(0.1)
else:
    raise SystemExit("JMeter workload not detected")

start = time.monotonic()
success = 0
process_changes = 0
latencies = []
max_rss = sum(initial.values())
max_lateness = 0

with (run / "health.csv").open("w", newline="") as f:
    writer = csv.writer(f)

    writer.writerow([
        "sample", "timestamp", "http",
        "success", "latency_ms",
        "process_ids", "rss_kib",
        "process_stable", "lateness_ms",
        "error",
    ])

    for i in range(duration):
        scheduled = start + i

        time.sleep(max(0, scheduled - time.monotonic()))

        t = time.monotonic()
        lateness = max(0, t - scheduled) * 1000
        max_lateness = max(max_lateness, lateness)

        status = 0
        ok = False
        error = ""

        try:
            with urlopen(url, timeout=0.8) as response:
                status = response.status
                body = json.loads(response.read())
                ok = status == 200 and body == {
                    "status": "ok"
                }

        except Exception as exc:
            status = getattr(exc, "code", 0)
            error = str(exc)

        latency = (time.monotonic() - t) * 1000
        current = processes()
        stable = set(current) == set(initial)
        rss = sum(current.values())

        max_rss = max(max_rss, rss)

        success += int(ok)
        process_changes += int(not stable)

        if ok:
            latencies.append(latency)

        writer.writerow([
            i + 1,
            datetime.now().astimezone().isoformat(),
            status,
            int(ok),
            round(latency, 3),
            ";".join(map(str, sorted(current))),
            rss,
            int(stable),
            round(lateness, 3),
            error,
        ])

        f.flush()

        if (i + 1) % 60 == 0:
            print(
                f"Minute {(i+1)//60:02d}/30 | "
                f"Health {success}/{i+1} | "
                f"Process changes {process_changes} | "
                f"RSS {rss/1024:.2f} MiB",
                flush=True,
            )

time.sleep(max(0, start + duration - time.monotonic()))

final = processes()

with server_log.open("rb") as f:
    f.seek(log_offset)
    new_log = f.read().decode(errors="replace")

(run / "server_during_test.log").write_text(
    new_log, encoding="utf-8"
)

events = [
    line for line in new_log.splitlines()
    if re.search(
        r"WORKER TIMEOUT|Worker exiting|Booting worker|"
        r"exited|SIGKILL|SIGSEGV|ERROR|CRITICAL",
        line,
        re.IGNORECASE,
    )
]

availability = 100 * success / duration

report = {
    "health_checks": duration,
    "successful_checks": success,
    "failed_checks": duration - success,
    "availability_percent": availability,
    "duration_seconds": time.monotonic() - start,
    "initial_processes": initial,
    "final_processes": final,
    "process_change_samples": process_changes,
    "unexpected_log_events": events,
    "initial_rss_mib": sum(initial.values()) / 1024,
    "final_rss_mib": sum(final.values()) / 1024,
    "peak_rss_mib": max_rss / 1024,
    "max_schedule_lateness_ms": max_lateness,
}

checks = {
    "availability_at_least_99": availability >= 99,
    "no_process_changes": process_changes == 0,
    "same_final_processes": set(final) == set(initial),
    "no_unexpected_server_events": not events,
    "sampling_schedule": max_lateness < 1000,
}

report["checks"] = checks
report["result"] = (
    "PASS" if all(checks.values()) else "FAIL"
)

(run / "health_summary.json").write_text(
    json.dumps(report, indent=2),
    encoding="utf-8",
)

print()
print("Health checks:", duration)
print("Successful:", success)
print("Failed:", duration - success)
print(f"Availability: {availability:.4f}%")
print("Process change samples:", process_changes)
print("Unexpected server events:", len(events))

for name, passed in checks.items():
    print(name + ":", "PASS" if passed else "FAIL")

print("Monitoring result:", report["result"])

sys.exit(0 if report["result"] == "PASS" else 1)
