"""Manage the lab's native Basalt installation from the regular lab account."""
import argparse
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

VERSION = "v0.12.0"
ARCHIVE_SHA256 = "c8366c300cf896b3bf5221b9a15a52dae27735c1429af51ae7b4712e5f948244"
RELEASE = f"basalt-{VERSION}-linux-x64"
ROOT = Path.home() / ".local/share/basalt-cloud-lab"
APP = ROOT / RELEASE
BIN = APP / "bin/basalt"
KEY = ROOT / "api-key"
MODELS = {
    "deepseek": ("florian862-art/DeepSeek-V4.1-Flash-1214-STQ-Basalt",
                 ROOT / "models/DeepSeek-V4.1-Flash-1214-STQ-3.250bpw.basalt"),
    "mistral": ("jesdga/Mistral-5-Nano-Basalt",
                ROOT / "models/Mistral-5-Nano-Preview-MXFP4.basalt"),
}
ENGINE = "basalt-cloud-lab.service"
SERVE = "basalt-cloud-lab-serve.service"
PORT = 18080  # Horizon already uses Tailscale port 8080.
TARGET = f"127.0.0.1:{PORT}"
MAX_CONTEXT = 1_048_576


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def active(unit):
    state = output("systemctl", "show", "-p", "ActiveState", "--value", unit)
    return state not in ("inactive", "failed")


def install(name):
    repo, model = MODELS[name]
    if active(ENGINE) or active(SERVE):
        raise SystemExit("Stop Basalt before installing.")
    run("nvidia-smi", "-L")
    run("sudo", "apt-get", "update")
    run("sudo", "apt-get", "install", "-y", "python3-venv", "curl", "ffmpeg")
    model.parent.mkdir(parents=True, exist_ok=True)
    uv = ROOT / "tools/bin/uv"
    if not uv.exists():
        run("python3", "-m", "venv", ROOT / "tools")
        run(ROOT / "tools/bin/pip", "install", "uv")
    if not APP.exists():
        archive = ROOT / f"{RELEASE}.tar.gz"
        url = f"https://github.com/jesdga95/basalt/releases/download/{VERSION}/{archive.name}"
        run("curl", "-fL", "--retry", "3", "-o", archive, url)
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != ARCHIVE_SHA256:
                raise SystemExit(f"Engine checksum mismatch for {archive}. Verify the release before retrying.")
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            run("tar", "-xzf", archive, "-C", temp)
            (Path(temp) / RELEASE).rename(APP)
        archive.unlink()
    run(uv, "sync", "--frozen", cwd=APP)
    run(BIN, "doctor", cwd=APP)
    if not KEY.exists():
        with KEY.open("x") as f:
            f.write(secrets.token_hex(32) + "\n")
    if not model.exists():
        # Resolve one immutable revision and verify the completed file before use.
        info = json.loads(output("curl", "-fsSL", "--retry", "3",
                                 f"https://huggingface.co/api/models/{repo}?blobs=true"))
        file = next((s for s in info["siblings"] if s["rfilename"] == model.name), None)
        if not file or "lfs" not in file:
            raise SystemExit("Missing model or checksum in Hugging Face metadata.")
        size = file["size"]
        partial = model.with_suffix(".basalt.part")
        used = partial.stat().st_size if partial.exists() else 0
        if shutil.disk_usage(ROOT).free < size - used + 5 * 2**30:
            raise SystemExit("Insufficient space for the model plus 5 GiB spare.")
        if used < size:
            url = f"https://huggingface.co/{repo}/resolve/{info['sha']}/{model.name}"
            run("curl", "-fL", "--retry", "5", "-C", "-", "-o", partial, url)
        print("Verifying model SHA-256...", flush=True)
        with partial.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != file["lfs"]["sha256"]:
                raise SystemExit(f"Checksum mismatch. Move aside {partial} and retry.")
        partial.rename(model)
    print(f"Installed. Run python3 basalt.py start {name}")


def loaded():
    req = urllib.request.Request(f"http://{TARGET}/health",
        headers={"Authorization": "Bearer " + KEY.read_text().strip()})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=4) as response:
            return json.load(response).get("loaded") is True
    except (OSError, ValueError):
        return False


def listener():
    # Foreground Serve rules live under the client's session ID.
    config = json.loads(output("sudo", "tailscale", "serve", "status", "--json")) or {}
    for entry in [config, *(config.get("Foreground") or {}).values()]:
        rule = (entry.get("TCP") or {}).get(str(PORT))
        if rule is not None:
            return rule.get("TCPForward", "occupied")
    return None


def stop():
    for unit in (SERVE, ENGINE):
        if active(unit):
            run("sudo", "systemctl", "stop", unit)
    if active(ENGINE) or active(SERVE):
        raise SystemExit("Basalt shutdown incomplete.")
    for _ in range(10):
        if listener() != TARGET:
            break
        time.sleep(1)
    else:
        raise SystemExit(f"Engine stopped but a forward on port {PORT} remains. Inspect tailscale serve status.")
    print("Stopped. Model and key retained.")


def start(name, peer=False):
    _, model = MODELS[name]
    if name == "mistral":
        if peer:
            raise SystemExit("--peer is only available for DeepSeek.")
        mode = "tensor"
        options = ("--kv", "int8", "--spec", "4", "--max-running", "1")
    else:
        mode = "peer" if peer else "split"
        options = ("--ple-io", "direct")
    description = f"Basalt {VERSION} {name} ({mode}, {MAX_CONTEXT} tokens)"
    if not all(p.is_file() for p in (model, BIN, KEY)):
        raise SystemExit(f"Expected {model} and the Basalt installation. "
                         f"Run python3 basalt.py install {name} first.")
    ip = output("tailscale", "ip", "-4")
    host = output("hostname", "-s")
    if active(SERVE):
        if not active(ENGINE):
            raise SystemExit("Existing service is not ready. Check logs and run stop.")
        current = output("systemctl", "show", "-p", "Description", "--value", ENGINE)
        directory = output("systemctl", "show", "-p", "WorkingDirectory", "--value", ENGINE)
        if current != description or directory != str(APP):
            raise SystemExit("Another Basalt version or configuration is active. "
                             "Run python3 basalt.py stop before switching.")
        if not loaded() or listener() != TARGET:
            raise SystemExit("Existing service is not ready. Check logs and run stop.")
        print(f"{description} is already running.")
        print(f"Ready at http://{host}:{PORT} or http://{ip}:{PORT}")
        return
    if listener() is not None:
        raise SystemExit(f"Tailscale port {PORT} already in use. No changes made.")
    if active(ENGINE):
        raise SystemExit("Engine already running. Check logs or run stop.")
    # Avoid sending the health-check key to an existing local listener.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", PORT))
        except OSError as error:
            raise SystemExit(f"Cannot use {TARGET}: {error}") from error
    run("sudo", "systemd-run", "--collect", "--service-type=exec", "--unit", ENGINE,
        "--description=" + description, "--uid", str(os.getuid()), "--working-directory", APP,
        "--property=LimitMEMLOCK=infinity", BIN, "serve", model,
        "--gpu", "0,1", "--gpu-mode", mode, *options,
        "--max-context", str(MAX_CONTEXT), "--host", "127.0.0.1", "--port", str(PORT),
        "--allowed-host", host, "--allowed-host", ip, "--api-key-file", KEY)
    try:
        print(f"Loading {name} in {mode} mode with {MAX_CONTEXT:,} tokens of context...", flush=True)
        deadline = time.monotonic() + 1800
        while not loaded():
            if not active(ENGINE) or time.monotonic() >= deadline:
                raise SystemExit("Model failed to load. Check journalctl -u " + ENGINE)
            time.sleep(5)
        # Keep Serve tied to the engine, including on crashes and host shutdown.
        run("sudo", "systemd-run", "--collect", "--service-type=exec", "--unit", SERVE,
            "--property=BindsTo=" + ENGINE, "--property=After=" + ENGINE,
            "/usr/bin/tailscale", "serve", f"--tcp={PORT}", "tcp://" + TARGET)
        for _ in range(15):
            if active(SERVE) and listener() == TARGET and active(ENGINE) and loaded():
                print(f"Ready at http://{host}:{PORT} or http://{ip}:{PORT}")
                return
            time.sleep(1)
        raise SystemExit("Serve failed. Check journalctl -u " + SERVE)
    except BaseException:
        stop()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("install", "start"):
        sub = commands.add_parser(action)
        sub.add_argument("model", nargs="?", choices=MODELS, default="deepseek",
                         help="model to use (default: deepseek)")
        if action == "start":
            sub.add_argument("--peer", action="store_true", help="DeepSeek peer mode")
    commands.add_parser("stop")
    args = parser.parse_args()

    os.umask(0o077)
    if not os.getuid():
        sys.exit("Run from the regular lab account without sudo.")
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Another Basalt command is running.")
        try:
            if args.command == "install":
                install(args.model)
            elif args.command == "start":
                start(args.model, args.peer)
            else:
                stop()
        except subprocess.CalledProcessError as error:
            sys.exit(str(error))


if __name__ == "__main__":
    main()
