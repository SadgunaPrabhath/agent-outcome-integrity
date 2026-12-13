"""Start a loopback-only AOIE workspace with an ephemeral operator credential."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
UI = ROOT / "apps" / "dashboard"


def main() -> None:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    node = shutil.which("node")
    if not npm or not node:
        raise SystemExit("Install Node.js with npm before launching.")
    env = dict(
        os.environ, NEXT_PUBLIC_API_BASE="http://127.0.0.1:8000", NEXT_TELEMETRY_DISABLED="1"
    )
    env.pop("AOIE_API_TOKEN", None)
    for port in (3000, 8000):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                raise SystemExit(f"Port {port} is busy. Stop the existing service first.") from None
    if not (UI / "node_modules/next/dist/bin/next").exists():
        subprocess.run([npm, "ci"], cwd=UI, env=env, check=True)
    subprocess.run([npm, "run", "build"], cwd=UI, env=env, check=True)
    token = secrets.token_hex(32)
    children = []
    try:
        for command, cwd, child_env, url in [
            (
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "apps.api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                ],
                ROOT,
                dict(env, AOIE_API_TOKEN=token),
                "http://127.0.0.1:8000/healthz",
            ),
            (
                [node, "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3000"],
                UI,
                env,
                "http://127.0.0.1:3000",
            ),
        ]:
            proc = subprocess.Popen(command, cwd=cwd, env=child_env)
            children.append(proc)
            for _ in range(120):
                if proc.poll() is not None:
                    raise SystemExit(f"Service exited while starting {url}")
                try:
                    with urlopen(url, timeout=1):
                        break
                except OSError:
                    time.sleep(0.25)
            else:
                raise SystemExit(f"Service unavailable at {url}")
        print("Open http://127.0.0.1:3000  |  Ctrl+C to stop")
        print(f"Private operator token: {token}", flush=True)
        while all(proc.poll() is None for proc in children):
            time.sleep(1)
        raise SystemExit("A service stopped unexpectedly.")
    except KeyboardInterrupt:
        pass
    finally:
        for proc in reversed(children):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    main()
