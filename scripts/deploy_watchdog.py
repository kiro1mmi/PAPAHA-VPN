#!/usr/bin/env python3
"""
Deploy papaha-vpn/scripts/watchdog.sh to VPS and install cron.
Credentials via environment (never commit secrets):

  set PAPAHA_SSH_HOST=147.45.43.252
  set PAPAHA_SSH_USER=root
  set PAPAHA_SSH_PASSWORD=...   OR  set PAPAHA_SSH_KEY=C:\\path\\to\\key

Usage:
  python scripts/deploy_watchdog.py
  python scripts/deploy_watchdog.py --dry-run
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

try:
    import paramiko
except ImportError:
    print("Install paramiko: pip install paramiko", file=sys.stderr)
    sys.exit(1)

ROOT = Path(__file__).resolve().parents[1]
LOCAL_SCRIPTS = ROOT / "papaha-vpn" / "scripts"
REMOTE_BASE = os.environ.get("PAPAHA_REMOTE_BASE", "/root/papaha-vpn/papaha-vpn/scripts")


def _load_dotenv_local() -> None:
    """Load scripts/.env.local into os.environ (gitignored, local only)."""
    env_file = Path(__file__).resolve().parent / ".env.local"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv_local()


def connect() -> paramiko.SSHClient:
    host = os.environ.get("PAPAHA_SSH_HOST", "147.45.43.252")
    user = os.environ.get("PAPAHA_SSH_USER", "root")
    password = os.environ.get("PAPAHA_SSH_PASSWORD")
    key_path = os.environ.get("PAPAHA_SSH_KEY")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    kwargs: dict = {"hostname": host, "username": user, "timeout": 25, "banner_timeout": 25}
    if key_path:
        kwargs["key_filename"] = key_path
    elif password:
        kwargs["password"] = password
    else:
        print(
            "Set PAPAHA_SSH_PASSWORD or PAPAHA_SSH_KEY before running.",
            file=sys.stderr,
        )
        sys.exit(1)

    client.connect(**kwargs)
    return client


def run(client: paramiko.SSHClient, cmd: str, timeout: int = 30) -> str:
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    stdout.channel.settimeout(timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    return (out + err).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy watchdog scripts to VPS")
    parser.add_argument("--dry-run", action="store_true", help="Print actions only")
    args = parser.parse_args()

    files = ["watchdog.sh", "install-watchdog-cron.sh"]
    for name in files:
        if not (LOCAL_SCRIPTS / name).is_file():
            print(f"Missing local file: {LOCAL_SCRIPTS / name}", file=sys.stderr)
            sys.exit(1)

    if args.dry_run:
        print(f"Would upload to {REMOTE_BASE}:")
        for name in files:
            print(f"  - {name}")
        print("Would run: bash install-watchdog-cron.sh && bash watchdog.sh")
        return

    client = connect()
    run(client, f"mkdir -p {REMOTE_BASE}")

    sftp = client.open_sftp()
    for name in files:
        local = str(LOCAL_SCRIPTS / name)
        remote = f"{REMOTE_BASE}/{name}"
        sftp.put(local, remote)
        run(client, f"chmod +x {remote}")
        print(f"Uploaded {name} -> {remote}")
    sftp.close()

    install_out = run(client, f"bash {REMOTE_BASE}/install-watchdog-cron.sh", timeout=60)
    print(install_out)

    time.sleep(2)
    test_out = run(client, f"bash {REMOTE_BASE}/watchdog.sh", timeout=90)
    print("Watchdog test run:\n", test_out)

    status = run(client, "systemctl is-active papaha-bot papaha-flask 2>/dev/null; crontab -l 2>/dev/null | grep papaha || cat /etc/cron.d/papaha-watchdog 2>/dev/null | head -3")
    print("Status:\n", status)
    client.close()
    print("Deploy complete.")


if __name__ == "__main__":
    main()
