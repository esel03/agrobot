"""One fixed SSH operation. Only the disposable, offline child imports project code."""
import ctypes as C
import errno
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import resource
import runpy
import stat
import subprocess
import sys
import tempfile
import time

BASE = Path("/srv/agrobot")
ENGINE = "85e0d0574d5cf7a6ef0a284c7889e609971c5e46275555f58811ad83d00bfa72"
MAX_REQUEST, MAX_SOURCE, MAX_LOG, MAX_REPLY = 24 << 20, 12 << 20, 2 << 20, 5 << 20
NAME = re.compile(r"(?:agrobot|tests)/[a-zA-Z_]\w*\.py", re.ASCII)


def need(ok):
    if not ok:
        raise ValueError("cloud check rejected")


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def request():
    raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
    need(0 < len(raw) <= MAX_REQUEST)
    data = json.loads(raw)
    need(type(data) is dict and set(data) == {"v", "engine", "nonce", "digest", "source"}
         and data["v"] == 1 and data["engine"] == ENGINE and raw == encode(data)
         and re.fullmatch("[0-9a-f]{32}", data["nonce"]))
    source = data.pop("source")
    need(type(source) is dict and 0 < len(source) <= 1024
         and len({name.casefold() for name in source}) == len(source)
         and data["digest"] == digest(encode(source)))
    remaining = MAX_SOURCE
    for name, value in source.items():
        need(NAME.fullmatch(name) and type(value) is str and "\x00" not in value)
        size = len(value.encode())
        need(size <= min(remaining, 1 << 20))
        remaining -= size
    need(any(name.startswith("tests/test_") for name in source)
         and any(name.startswith("agrobot/") for name in source))
    return data, source


def private(path):
    info = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode)
         and info.st_uid == os.getuid() and not info.st_mode & 0o077)
    return path


def checked_file(path, limit):
    info = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
         and info.st_nlink == 1 and info.st_uid in {0, os.getuid()}
         and not info.st_mode & 0o022 and 0 < info.st_size <= limit)
    return path.read_bytes()


def sandbox(folder, source):
    """Only trusted libraries, two pinned entrypoints, read-only sources and fresh scratch."""
    binary = Path(sys.executable).resolve(strict=True)
    prefix = Path(sys.base_prefix).resolve(strict=True)
    packages = BASE / "qa/lib/python3.11/site-packages/phonenumbers"
    need(prefix.is_relative_to(BASE / ".local/share/uv/python") and binary.parent == prefix / "bin"
         and packages.resolve(strict=True) == packages and packages.is_dir())
    args = ["/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns",
            "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--dev", "/dev", "--size", str(128 << 20), "--tmpfs", "/tmp",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "HOME", "/tmp",
            "--setenv", "TMPDIR", "/tmp", "--setenv", "PATH", "/nonexistent"]

    def bind(path, dest=None):
        path = Path(path)
        need(path.resolve(strict=True) == path)
        args.extend(["--ro-bind", str(path), str(dest or path)])

    for item in ("/usr/lib", "/usr/lib64", "/usr/share/zoneinfo", "/etc/ld.so.cache"):
        if Path(item).exists():
            bind(Path(item).resolve(), item)
    for name in ("lib", "lib64"):
        args += ["--symlink", "usr/" + name, "/" + name]
    bind(binary)
    bind(prefix / "lib")
    bind(packages, "/pkgs/phonenumbers")
    bind(BASE / "bin/worker.py", "/runner/worker.py")
    bind(BASE / "bin/engine.py", "/runner/engine.py")
    bind(folder / "agrobot", "/src/agrobot")
    # Several real SQLite tests use TemporaryDirectory(dir=Path(__file__).parent).
    # Make their temporary siblings writable, never the source files themselves.
    args += ["--size", str(256 << 20), "--tmpfs", "/src/tests"]
    for name in sorted(source):
        if name.startswith("tests/"):
            bind(folder / name, "/src/" + name)
    args += ["--bind", str(folder / "out"), "/out", "--remount-ro", "/", "--chdir", "/src",
             "--", str(binary), "-I", "-S", "-B", "/runner/worker.py", "--inside"]
    return args


def seal():
    """Disallow process creation, networking, namespace changes and inter-process access."""
    lib = C.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = C.c_void_p
    ctx = C.c_void_p(lib.seccomp_init(0x7fff0000))
    need(ctx.value)

    class Compare(C.Structure):
        _fields_ = [("arg", C.c_uint), ("op", C.c_uint),
                    ("mask", C.c_uint64), ("value", C.c_uint64)]

    def deny(name, error=errno.EPERM, compare=None):
        code = lib.seccomp_syscall_resolve_name(name.encode())
        need(code >= 0 and lib.seccomp_rule_add_array(ctx, 0x50000 | error, code,
             int(compare is not None), C.byref(compare) if compare is not None else None) == 0)

    try:
        for name in ("socket connect bind listen accept accept4 fork vfork execve execveat "
                     "ptrace process_vm_readv process_vm_writev pidfd_getfd pidfd_send_signal "
                     "kill tkill tgkill unshare setns mount umount2 pivot_root open_by_handle_at "
                     "keyctl add_key request_key bpf io_uring_setup io_uring_enter io_uring_register "
                     "mknod mknodat symlink symlinkat link linkat mount_setattr move_mount fsopen "
                     "open_tree fsmount fsconfig fspick").split():
            deny(name)
        deny("clone3", errno.ENOSYS)
        deny("clone", compare=Compare(0, 7, 0x10000, 0))  # !CLONE_THREAD
        need(lib.seccomp_load(ctx) == 0)
    finally:
        lib.seccomp_release(ctx)


def inside():
    need(sys.flags.no_site and sys.flags.isolated and Path.cwd() == Path("/src")
         and Path(__file__) == Path("/runner/worker.py") and not BASE.joinpath(".ssh").exists())
    for key, limit in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_CPU, 210),
                       (resource.RLIMIT_FSIZE, 64 << 20), (resource.RLIMIT_AS, 2 << 30),
                       (resource.RLIMIT_NOFILE, 512)):
        hard = resource.getrlimit(key)[1]
        bound = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
        resource.setrlimit(key, (bound, bound))
    sys.path.append("/pkgs")
    seal()
    need(digest(Path("/runner/engine.py").read_bytes()) == ENGINE)
    sys.argv[:] = ["/runner/engine.py", "/out/report.json"]
    runpy.run_path(sys.argv[0], run_name="__main__")


def result(folder, source):
    with tempfile.TemporaryFile(dir=folder) as out:
        child = subprocess.run(sandbox(folder, source), cwd=folder, stdin=subprocess.DEVNULL,
                               stdout=out, stderr=sys.stderr, timeout=220, close_fds=True,
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        need(child.returncode in (0, 1))
        out.seek(0)
        raw = out.read(MAX_LOG + 1)
    need(0 < len(raw) <= MAX_LOG)
    log = raw.decode("utf-8")
    lines = log.splitlines()
    markers = [line for line in lines if line.startswith("AGRO_CHECK ")]
    need(len(markers) == 1 and markers[0] == lines[-1])
    summary = json.loads(lines[-1].removeprefix("AGRO_CHECK "))
    report = json.loads(checked_file(folder / "out/report.json", 1 << 20))
    need(type(report) is dict and set(report) == {"ids", "errors", "failures", "skipped", "withheld_ids"})
    for items in report.values():
        need(type(items) is list and all(type(i) is str and i for i in items)
             and len(set(items)) == len(items))
    ids = set(report["ids"])
    need(ids and ids.isdisjoint(report["withheld_ids"])
         and all(set(report[key]) <= ids for key in ("errors", "failures", "skipped")))
    ok = not (report["failures"] or report["errors"] or report["skipped"])
    need(summary == {"ok": ok, "tests": len(ids)} and child.returncode == int(not ok))
    return report, log, child.returncode


def main():
    os.umask(0o077)
    need(sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 11)
         and os.getuid() == os.geteuid() != 0 and sys.platform == "linux"
         and os.uname().machine == "x86_64" and Path(sys.prefix) == BASE / "qa"
         and version("phonenumberslite") == "9.0.45" and len(sys.argv) == 1)
    jobs, reports = (private(BASE / sub) for sub in ("jobs", "reports"))
    need(digest(checked_file(BASE / "bin/engine.py", 1 << 20)) == ENGINE)
    worker = digest(checked_file(BASE / "bin/worker.py", 1 << 20))
    metadata, source = request()
    with tempfile.TemporaryDirectory(prefix="run-", dir=jobs) as tmp:
        folder = private(Path(tmp))
        for sub in ("agrobot", "tests", "out"):
            (folder / sub).mkdir(mode=0o700)
        for name, value in source.items():
            with (folder / name).open("xb") as file:
                file.write(value.encode())
        report, log, rc = result(folder, source)
        need(all((folder / name).read_bytes() == value.encode() for name, value in source.items()))
    proof = dict(metadata, worker=worker, rc=rc, report=report)
    reply = encode(dict(proof, log=log))
    need(len(reply) <= MAX_REPLY)
    # No uploaded sources, file paths, exception text or test log in durable evidence.
    with (reports / (metadata["nonce"] + ".json")).open("xb") as file:
        file.write(encode(dict(proof, completed=int(time.time()), log_sha256=digest(log.encode()))))
        file.flush()
        os.fsync(file.fileno())
    sys.stdout.buffer.write(reply)


if __name__ == "__main__":
    if sys.argv[1:] == ["--inside"]:
        inside()
    else:
        try:
            main()
        except Exception as exc:
            print("AGRO_CLOUD_ERROR", type(exc).__name__, file=sys.stderr)
            raise SystemExit(2)
