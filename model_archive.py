"""Archive explicit, completed LAB model files without polling Cold."""
import argparse
import hashlib
import json
import os
import secrets
import shutil
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

MODELS = Path.home() / ".local/share/basalt-cloud-lab/models"
COLD = Path("/mnt/nas/models")
RECEIPTS = Path.home() / ".local/state/basalt-cloud-lab/cold"
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY


def check_mount(fd):
    """Match the opened directory with the configured server and export."""
    exports = set()
    for line in Path("/etc/fstab").read_text().splitlines():
        fields = line.partition("#")[0].split()
        if (len(fields) >= 3 and fields[1] == str(COLD) and fields[2] in ("nfs", "nfs4")
                and fields[0].endswith(":/mnt/user/models")):
            exports.add(fields[0])
    info = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
    mount = next((s.split()[1] for s in info if s.startswith("mnt_id:")), None)
    for line in Path("/proc/self/mountinfo").read_text(errors="replace").splitlines():
        left, _, right = line.partition(" - ")
        fields = left.split()
        if fields[0] == mount and fields[4] == str(COLD):
            kind, source = right.split()[:2]
            if kind == "nfs4" and exports == {source}:
                return
    raise OSError("Expected the configured Cold NFSv4 export")


@contextmanager
def parent(root, relative, *, cold=False):
    # Pin the mount and traverse one directory at a time without following links.
    fd = os.open(root, DIRECTORY)
    try:
        if cold:
            check_mount(fd)
        for part in relative.parts[:-1]:
            try:
                child = os.open(part, DIRECTORY, dir_fd=fd)
            except FileNotFoundError:
                if not cold:
                    raise
                os.mkdir(part, 0o755, dir_fd=fd)
                child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def reader(fd, name):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    file = os.fdopen(os.open(name, flags, dir_fd=fd), "rb")
    if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
        file.close()
        raise ValueError(f"{name} must be a regular file")
    return file


def verify(file, expected):
    if hashlib.file_digest(file, "sha256").hexdigest() != expected:
        raise ValueError("Cold checksum mismatch. Existing files are preserved.")


def copy_verified(src, fd, name, digest):
    try:
        existing = reader(fd, name)
    except FileNotFoundError:
        pass
    else:
        with existing:
            verify(existing, digest)
        return
    staging = ".archive-" + secrets.token_hex(16)
    out = os.open(staging, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644, dir_fd=fd)
    try:
        with os.fdopen(out, "wb") as target:
            shutil.copyfileobj(src, target, 4 * 1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        with reader(fd, staging) as saved:
            verify(saved, digest)
        # Publication must fail if another writer claimed the path during the copy.
        os.link(staging, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    finally:
        os.unlink(staging, dir_fd=fd)


def archive(relative, *, verified=None, publisher_digest=None):
    relative = Path(relative)
    if (relative.is_absolute() or not relative.parts or any(p.startswith(".") for p in relative.parts)
            or relative.name.lower().endswith((".part", ".partial", ".tmp", ".incomplete", ".crdownload"))):
        raise ValueError("Expected a complete file relative to the LAB models directory")
    with parent(MODELS, relative) as local, reader(local, relative.name) as src:
        before = os.fstat(src.fileno())
        if not before.st_size:
            raise ValueError("Empty model file")
        # The installer has just checked the publisher digest before renaming.
        digest = verified or hashlib.file_digest(src, "sha256").hexdigest()
        if os.fstat(src.fileno()).st_ctime_ns != before.st_ctime_ns:
            raise ValueError("LAB file changed while hashing")
        record = {"path": str(relative), "size": before.st_size, "sha256": digest,
                  "inode": before.st_ino, "ctime_ns": before.st_ctime_ns,
                  "destination": str(COLD / relative)}
        receipt = RECEIPTS / (hashlib.sha256(os.fsencode(relative)).hexdigest() + ".json")
        try:
            previous = json.loads(receipt.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            previous = {}
        if (verified is None and isinstance(previous, dict)
                and previous.get("file") == record and previous.get("verified_utc")):
            return digest
        if verified is None and publisher_digest and digest != publisher_digest():
            raise ValueError("Existing LAB pack does not match the publisher checksum")
        src.seek(0)
        with parent(COLD, relative, cold=True) as dest:
            copy_verified(src, dest, relative.name, digest)
        after = os.stat(relative.name, dir_fd=local, follow_symlinks=False)
        if not os.path.samestat(before, after) or before.st_ctime_ns != after.st_ctime_ns:
            raise ValueError("LAB file changed during archiving")
    RECEIPTS.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RECEIPTS) as work:
        new = Path(work) / "receipt"
        new.write_text(json.dumps({"file": record, "verified_utc": datetime.now(timezone.utc).isoformat()}))
        new.replace(receipt)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="completed paths relative to the LAB models directory")
    args = parser.parse_args()
    for path in args.files:
        try:
            print(f"{archive(path)}  {path}", flush=True)
        except (ValueError, OSError) as exc:
            raise SystemExit(f"Cold archive incomplete for {path}: {exc}") from exc
