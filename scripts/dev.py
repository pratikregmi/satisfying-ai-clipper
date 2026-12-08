#!/usr/bin/env python3

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
RUNTIME = ROOT / ".runtime"
STATE = RUNTIME / "processes.json"
LOGS = ROOT / "logs"

SERVICES = [
    {
        "name": "backend",
        "port": 8000,
        "cwd": ROOT,
        "command": [
            str(ROOT / "venv/bin/uvicorn"),
            "backend.app.main:app",
            "--host", "127.0.0.1",
            "--port", "8000",
        ],
        "log": LOGS / "backend.log",
    },
    {
        "name": "frontend",
        "port": 5173,
        "cwd": FRONTEND,
        "command": [
            "npm", "run", "dev", "--",
            "--host", "127.0.0.1",
        ],
        "log": LOGS / "frontend.log",
    },
]


def port_is_busy(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def process_identity(item):
    pid = item["pid"]

    try:
        result = subprocess.run(
            ["ps", "-ww", "-p", str(pid), "-o", "command="],
            capture_output=True, text=True, timeout=3,
        )
        command = result.stdout.strip()
        if not command:
            return False

        cwd_result = subprocess.run(
            ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
            capture_output=True, text=True, timeout=3,
        )
        cwd = next(
            (line[1:] for line in cwd_result.stdout.splitlines()
             if line.startswith("n")),
            None,
        )

        group_result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "pgid="],
            capture_output=True, text=True, timeout=3,
        )
        pgid = group_result.stdout.strip()

        if cwd != str(item["cwd"]) or pgid != str(pid):
            return False

        if item["name"] == "frontend":
            return "npm run dev" in command

        return "uvicorn" in command and "backend.app.main:app" in command

    except (OSError, subprocess.TimeoutExpired):
        return False


def group_exists(pid):
    try:
        os.killpg(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def terminate_managed(item):
    pid = item["pid"]

    if not process_identity(item):
        if group_exists(pid):
            print(
                f"SAFETY: Cannot verify {item['name']} process group "
                f"{pid}. Leaving it untouched."
            )
            return False

        print(f"{item['name']}: already stopped.")
        return True

    print(f"Stopping {item['name']} (PID {pid})...")
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True

    deadline = time.time() + 10
    while time.time() < deadline:
        if not group_exists(pid):
            print(f"{item['name']}: stopped.")
            return True
        time.sleep(0.25)

    print(
        f"SAFETY: {item['name']} did not stop within 10 seconds. "
        "No force-kill was attempted."
    )
    return False


def write_state(items):
    RUNTIME.mkdir(exist_ok=True)
    STATE.write_text(
        json.dumps({"processes": items}, indent=2) + "\n",
        encoding="utf-8",
    )


def start():
    if not (ROOT / "venv/bin/uvicorn").is_file():
        print("ERROR: venv/bin/uvicorn is missing.")
        return 1

    if not (FRONTEND / "node_modules/.bin/vite").exists():
        print("ERROR: Frontend dependencies are missing.")
        return 1

    if STATE.exists():
        print("Runtime state already exists. Run ./stop.sh first.")
        return 1

    busy = [s["port"] for s in SERVICES if port_is_busy(s["port"])]
    if busy:
        print("SAFE START CANCELLED. Ports already in use:")
        for port in busy:
            print(f"  127.0.0.1:{port}")
        print("No existing processes were changed.")
        return 1

    RUNTIME.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    started = []

    try:
        for service in SERVICES:
            with service["log"].open("a", encoding="utf-8") as log:
                process = subprocess.Popen(
                    service["command"],
                    cwd=service["cwd"],
                    env=os.environ.copy(),
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )

            item = {
                "name": service["name"],
                "pid": process.pid,
                "port": service["port"],
                "cwd": str(service["cwd"]),
            }
            started.append(item)
            write_state(started)
            print(f"Launching {service['name']} (PID {process.pid}).")

        for item in started:
            deadline = time.time() + 15
            while time.time() < deadline:
                if port_is_busy(item["port"]):
                    break
                if not process_identity(item):
                    raise RuntimeError(
                        f"{item['name']} exited or failed identity checks. "
                        f"Check logs/{item['name']}.log"
                    )
                time.sleep(0.25)
            else:
                raise RuntimeError(
                    f"{item['name']} did not open port {item['port']} "
                    "within 15 seconds."
                )

        print("\nSatisfyingAI is running.")
        print("Frontend: http://127.0.0.1:5173")
        print("Backend:  http://127.0.0.1:8000")
        print("Stop with: ./stop.sh")
        return 0

    except Exception as error:
        print(f"\nStartup problem: {error}")
        print("Attempting safe cleanup of this launch...")
        success = True
        for item in reversed(started):
            if not terminate_managed(item):
                success = False

        if success:
            STATE.unlink(missing_ok=True)
            try:
                RUNTIME.rmdir()
            except OSError:
                pass
        else:
            print("Runtime state retained for safety.")
        return 1


def stop():
    if not STATE.exists():
        print("No managed SatisfyingAI processes are recorded.")
        return 0

    try:
        items = json.loads(STATE.read_text(encoding="utf-8"))["processes"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Cannot safely read runtime state: {error}")
        return 1

    success = True
    for item in reversed(items):
        if not terminate_managed(item):
            success = False

    if success:
        STATE.unlink(missing_ok=True)
        try:
            RUNTIME.rmdir()
        except OSError:
            pass
        print("\nManaged SatisfyingAI services stopped.")
        print("Database and media files were not changed.")
        return 0

    print("\nSome processes remain unverified. Runtime state retained.")
    return 1


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("start", "stop"):
        print("Usage: python3 scripts/dev.py start|stop")
        sys.exit(2)

    sys.exit(start() if sys.argv[1] == "start" else stop())
