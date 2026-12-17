#!/usr/bin/env python3
"""Standard-library-only bootstrap shared by the launcher and Makefile."""
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(root):
    digest = hashlib.sha256(str(root).encode())
    for name in ("pyproject.toml", "requirements.txt"):
        digest.update((root / name).read_bytes())
    return digest.hexdigest()


def ensure_environment(root):
    environment = root / ".venv"
    python = environment / "bin/python"
    stamp = environment / ".lp-bootstrap"
    expected = fingerprint(root)
    # Keep the lock outside .venv so simultaneous first runs share the same lock.
    with (root / ".lp-bootstrap.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not python.is_file():
            print("lp: creating .venv...", file=sys.stderr, flush=True)
            venv.EnvBuilder(with_pip=True).create(environment)
        healthy = subprocess.run(
            [str(python), "-c", "import lp.cli"], cwd=root,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0
        if not healthy or not stamp.is_file() or stamp.read_text() != expected:
            print("lp: installing platform dependencies...", file=sys.stderr, flush=True)
            subprocess.run([str(python), "-m", "pip", "install", "-e", str(root)], check=True)
            stamp.write_text(expected)
    return python


def install_launcher(root, directory):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "lp"
    source = root / "bin/lp"
    if target.is_symlink() and target.resolve() == source.resolve():
        pass
    elif target.exists() or target.is_symlink():
        raise ValueError(f"{target} already exists; refusing to replace it")
    else:
        target.symlink_to(source)
    print(f"Installed {target}")
    print('Ensure this directory precedes /usr/bin on PATH (the system also has a printer command named lp).')
    print(f'  export PATH="{directory}:$PATH"')


def main():
    args = sys.argv[1:]
    if args == ["--install"]:
        install_launcher(ROOT, Path.home() / ".local/bin")
        return
    python_mode = bool(args and args[0] == "--python")
    if python_mode:
        args = args[1:]
    else:
        args = ["-m", "lp", *args]
    python = ensure_environment(ROOT)
    # Import this checkout from any cwd, without changing relative application paths.
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    os.execve(str(python), [str(python), *args], env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"lp bootstrap failed: {exc}", file=sys.stderr)
        print("Check Python 3.10+, Python venv support, and package-index access, then retry.", file=sys.stderr)
        raise SystemExit(1)
