"""Prepare a self-contained Compose project. Never starts a service or edits an existing one."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def provision(parent, name, port):
    if not re.fullmatch("[a-z][a-z0-9-]{1,39}", name) or not 1024 <= port <= 65535:
        raise ValueError("Use a lowercase workspace slug and a port from 1024 to 65535")
    parent = parent.expanduser().resolve()
    if parent.is_relative_to(ROOT):
        raise ValueError("Keep customer installations outside the source checkout")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = parent / name
    if target.exists():
        raise FileExistsError(target)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
        for path in parent.glob("*/workspace.json"):
            previous = json.loads(path.read_text())
            if previous["port"] == port:
                raise ValueError("A workspace already reserves this port")
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            stage = Path(tmp)
            for path in ("backend", "static"):
                shutil.copytree(ROOT/path, stage/path, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for path in ("Dockerfile", "requirements.txt", "snapshot.py", "RELEASE.md"):
                shutil.copyfile(ROOT/path, stage/path)
            compose = (ROOT/"compose.yaml").read_text()
            if compose.count("127.0.0.1:8124:8000") != 1:
                raise ValueError("Review the new Compose port mapping before provisioning")
            compose = compose.replace("127.0.0.1:8124:8000", f"127.0.0.1:{port}:8000")
            (stage/"compose.yaml").write_text(f"name: brain-{name}-{port}\n" + compose)
            (stage/".dockerignore").write_text("*\n!Dockerfile\n!requirements.txt\n!backend/\n!backend/**\n!static/\n!static/**\n")
            config = {
                "ADMIN_PASSWORD": secrets.token_urlsafe(32),
                "ADMIN_TOTP_SECRET": base64.b32encode(secrets.token_bytes(20)).decode(),
                "SECRET_KEY": secrets.token_hex(32),
                "COOKIE_SECURE": "true",
            }
            with (stage/".env").open("x") as output:
                os.fchmod(output.fileno(), 0o600)
                for key, value in config.items():
                    print(f"{key}={value}", file=output)
            (stage/"workspace.json").write_text(json.dumps({"name":name, "port":port}))
            target.mkdir(mode=0o700)
            for item in stage.iterdir():
                item.rename(target/item.name)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--parent", type=Path, default=Path.home()/"building-brain-instances")
    args = parser.parse_args()
    try:
        print("Prepared", provision(args.parent, args.name, args.port))
    except (ValueError, OSError) as error:
        parser.error(str(error))
