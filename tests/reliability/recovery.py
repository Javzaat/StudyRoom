#!/usr/bin/env python3
"""REC-01: controlled database unavailability and recovery on an isolated local server."""
import csv
import json
import os
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
PORT = 5052
URL = f"http://127.0.0.1:{PORT}/health"
TRIALS = 3
HOLD = 3.0
INTERVAL = 0.25
TIMEOUT = 10.0


def probe():
    started = time.monotonic()
    code, body = 0, None
    try:
        with urlopen(URL, timeout=1.0) as response:
            code = response.status
            body = json.loads(response.read())
    except HTTPError as exc:
        code = exc.code
        try:
            body = json.loads(exc.read())
        except (ValueError, OSError):
            pass
        finally:
            exc.close()
    except (URLError, OSError, ValueError):
        pass
    return time.monotonic(), code, body, (time.monotonic() - started) * 1000


def ok(result):
    return result[1] == 200 and result[2] == {"status": "ok"}


def database_snapshot(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                  for table in ("users", "rooms", "bookings")}
    return {"integrity": integrity, "counts": counts}


def main():
    assert (ROOT / "app" / "__init__.py").is_file(), "Run from tests/reliability/recovery.py"
    source = ROOT / "instance" / "performance.db"
    assert source.is_file(), "Missing performance.db"
    # Refuse to run if the dedicated port is occupied; never stop an existing server.
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", PORT))
        except OSError as exc:
            raise SystemExit(f"Port {PORT} is occupied. No server or database changed: {exc}")
    run = ROOT / "evidence" / "reliability" / ("recovery_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    run.mkdir(parents=True)
    (run.parent / "latest_recovery.txt").write_text(str(run.relative_to(ROOT)) + "\n")
    records, results = [], []
    summary = {"test_id": "REC-01", "scenario": "temporary database file unavailability; manual restoration",
               "port": PORT, "planned_trials": TRIALS, "fault_hold_seconds": HOLD,
               "probe_interval_seconds": INTERVAL, "trials": results, "result": "FAIL"}
    try:
        with tempfile.TemporaryDirectory(prefix="recovery_", dir=ROOT / "instance") as temp:
            database = Path(temp) / "recovery.db"
            hidden = Path(temp) / "recovery.db.offline"
            with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(database)) as dest:
                    src.backup(dest)
                    dest.commit()
            config = {"TESTING": False, "DATABASE": str(database),
                      "SECRET_KEY": secrets.token_hex(32), "SESSION_COOKIE_SECURE": False}
            command = [sys.executable, "-m", "gunicorn", "--bind", f"127.0.0.1:{PORT}",
                       "--workers", "2", "--threads", "4", "--worker-class", "gthread", "--preload",
                       f"app:create_app({config!r})"]
            with (run / "server.log").open("w") as log:
                process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                           start_new_session=True)
                try:
                    deadline = time.monotonic() + TIMEOUT
                    while True:
                        if process.poll() is not None:
                            raise RuntimeError("Isolated server exited; inspect server.log")
                        if ok(probe()):
                            break
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Isolated server did not become healthy")
                        time.sleep(INTERVAL)
                    before = database_snapshot(database)
                    summary["database_before"] = before
                    assert before["integrity"] == "ok", "Initial database integrity failed"
                    print("StudyRoom | REC-01 controlled recovery", flush=True)
                    print(f"Isolated server: {URL} | PID: {process.pid}", flush=True)
                    print("Original performance server and database are not modified.", flush=True)
                    for trial in range(1, TRIALS + 1):
                        assert process.poll() is None and ok(probe()), "Pre-fault health failed"
                        # A fresh read-only connection will see a missing database file.
                        # No booking writes are made; only the disposable copy is renamed.
                        database.rename(hidden)
                        fault_at = time.monotonic()
                        failed_at = None
                        observed = []
                        try:
                            while time.monotonic() - fault_at < HOLD:
                                p = probe()
                                observed.append(p[1])
                                records.append([trial, "fault", round((p[0]-fault_at)*1000, 3), p[1],
                                                json.dumps(p[2]), round(p[3], 3)])
                                if p[1] == 503 and failed_at is None:
                                    failed_at = p[0]
                                time.sleep(INTERVAL)
                        finally:
                            hidden.rename(database)
                        restored_at = time.monotonic()
                        first_ok = None
                        consecutive = 0
                        deadline = restored_at + TIMEOUT
                        while time.monotonic() < deadline:
                            p = probe()
                            records.append([trial, "recovery", round((p[0]-fault_at)*1000, 3), p[1],
                                            json.dumps(p[2]), round(p[3], 3)])
                            if ok(p):
                                if consecutive == 0:
                                    first_ok = p[0]
                                consecutive += 1
                                if consecutive == 3:
                                    break
                            else:
                                consecutive, first_ok = 0, None
                            time.sleep(INTERVAL)
                        recovered = consecutive == 3
                        entry = {"trial": trial, "fault_probes": len(observed),
                                 "http_503_probes": observed.count(503),
                                 "fault_observed": bool(observed) and all(c == 503 for c in observed),
                                 "recovered": recovered,
                                 "fault_to_recovery_seconds": round(first_ok-fault_at, 6) if recovered else None,
                                 "detection_to_recovery_seconds": round(first_ok-failed_at, 6) if recovered and failed_at is not None else None,
                                 "restore_to_recovery_seconds": round(first_ok-restored_at, 6) if recovered else None,
                                 "server_alive": process.poll() is None}
                        entry["result"] = "PASS" if entry["fault_observed"] and recovered and entry["server_alive"] else "FAIL"
                        results.append(entry)
                        print(f"Trial {trial}: HTTP 503 {entry['http_503_probes']}/{entry['fault_probes']} | "
                              f"fault-to-recovery {entry['fault_to_recovery_seconds']} s | "
                              f"restore-to-recovery {entry['restore_to_recovery_seconds']} s | {entry['result']}", flush=True)
                    after = database_snapshot(database)
                    summary["database_after"] = after
                    summary["database_integrity_preserved"] = before == after and after["integrity"] == "ok"
                    passed = sum(r["result"] == "PASS" for r in results)
                    summary["passed_trials"] = passed
                    if passed == TRIALS:
                        summary["controlled_mttr_seconds"] = sum(r["fault_to_recovery_seconds"] for r in results)/TRIALS
                        summary["mean_restore_to_recovery_seconds"] = sum(r["restore_to_recovery_seconds"] for r in results)/TRIALS
                    if passed == TRIALS and summary["database_integrity_preserved"]:
                        summary["result"] = "PASS"
                finally:
                    if hidden.exists() and not database.exists():
                        hidden.rename(database)
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid, signal.SIGKILL)
                            process.wait()
    except Exception as exc:
        summary["error"] = str(exc)
    finally:
        with (run / "probes.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["trial", "phase", "elapsed_since_fault_ms", "http_status", "body", "request_ms"])
            writer.writerows(records)
        (run / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"Passed trials: {summary.get('passed_trials', 0)}/{TRIALS}")
        print(f"Controlled MTTR (includes planned fault hold): {summary.get('controlled_mttr_seconds')} s")
        print(f"Mean restore-to-health: {summary.get('mean_restore_to_recovery_seconds')} s")
        print(f"Database integrity and row counts preserved: {summary.get('database_integrity_preserved')}")
        if "error" in summary:
            print("Error:", summary["error"])
        print("Result:", summary["result"])
        print("Evidence:", run.relative_to(ROOT))
    return 0 if summary["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
