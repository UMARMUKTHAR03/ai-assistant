"""Disposable hosted Chromium CI diagnostics, not a production endpoint.

Read a small allowlist of sandbox facts inside the same non-root container.
On the CI runner, classify only known browser-launch signatures from a pipe;
never echo raw Playwright output, page content, environment, URLs or credentials.
This script changes no sandbox, account, sysctl, capability or runtime setting.
"""
import argparse
from collections import Counter
from importlib.metadata import version, PackageNotFoundError
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

# Bounded read and allowlisted numeric fields only. Missing cgroup/sysctl
# files (different Docker/host versions) are expected and reported honestly.
READ_LIMIT = 8192
MEMORY_FILES = {
    "cgroup v2 memory.current": "/sys/fs/cgroup/memory.current",
    "cgroup v2 memory.max": "/sys/fs/cgroup/memory.max",
    "cgroup v2 memory.peak": "/sys/fs/cgroup/memory.peak",
    "cgroup v2 memory.swap.max": "/sys/fs/cgroup/memory.swap.max",
    "cgroup v1 memory.usage_in_bytes": "/sys/fs/cgroup/memory/memory.usage_in_bytes",
    "cgroup v1 memory.limit_in_bytes": "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    "cgroup v1 memory.max_usage_in_bytes": "/sys/fs/cgroup/memory/memory.max_usage_in_bytes",
    "cgroup v1 memory.failcnt": "/sys/fs/cgroup/memory/memory.failcnt",
}
EVENT_FILES = {
    "cgroup v2 memory.events": "/sys/fs/cgroup/memory.events",
    "cgroup v2 memory.events.local": "/sys/fs/cgroup/memory.events.local",
    "cgroup v1 memory.oom_control": "/sys/fs/cgroup/memory/memory.oom_control",
}
SYSCTL_FILES = {
    "unprivileged_userns_clone": "/proc/sys/kernel/unprivileged_userns_clone",
    "max_user_namespaces": "/proc/sys/user/max_user_namespaces",
    "apparmor_restrict_unprivileged_userns": "/proc/sys/kernel/apparmor_restrict_unprivileged_userns",
}


def read_small(path):
    try:
        with open(path, "rb") as stream:
            data = stream.read(READ_LIMIT + 1)
        return data.decode("ascii").strip() if len(data) <= READ_LIMIT else None
    except (OSError, UnicodeError):
        return None


def numeric(value):
    return value if isinstance(value, str) and re.fullmatch(r"(?:[0-9]{1,24}|max)", value) else "unavailable"


def selected_fields(content, names):
    if content is None:
        return {}
    found = {}
    for line in content.splitlines():
        parts = line.replace(":", " ", 1).split()
        if len(parts) == 2 and parts[0] in names and re.fullmatch(r"[0-9]{1,24}", parts[1]):
            found[parts[0]] = parts[1]
    return found


def memory_facts():
    for label, path in MEMORY_FILES.items():
        print(f"{label}: {numeric(read_small(path))}")
    for label, path in EVENT_FILES.items():
        fields = selected_fields(read_small(path), {"low", "high", "max", "oom", "oom_kill",
                             "oom_group_kill", "oom_kill_disable", "under_oom"})
        summary = " ".join(f"{key}={value}" for key, value in sorted(fields.items()))
        print(f"{label}: {summary or 'unavailable'}")


def executable_facts(label, path):
    """Reveal package facts but not arbitrary paths, environment or content."""
    if not path:
        print(f"{label}: absent")
        return
    try:
        target = Path(path).resolve(strict=True)
        info = target.stat()
        with target.open("rb") as stream:
            elf = stream.read(4) == b"\x7fELF"
        try:
            no_suid = bool(os.statvfs(target).f_flag & os.ST_NOSUID)
        except (OSError, AttributeError):
            no_suid = None
        print(f"{label}: regular={stat.S_ISREG(info.st_mode)} ELF={elf} "
              f"uid={info.st_uid} gid={info.st_gid} mode={stat.S_IMODE(info.st_mode):04o} "
              f"executable={os.access(target, os.X_OK)} nosuid_mount={no_suid}")
    except (OSError, ValueError):
        print(f"{label}: unreadable")


def missing_libraries(label, path):
    """Only report safe missing library names from the trusted packaged ELF."""
    if not path or not shutil.which("ldd"):
        print(f"{label} dependencies: unavailable")
        return
    try:
        with open(path, "rb") as stream:
            if stream.read(4) != b"\x7fELF":
                print(f"{label} dependencies: not an ELF executable")
                return
        result = subprocess.run(["ldd", path], text=True, errors="replace",
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        print(f"{label} dependencies: unavailable")
        return
    libraries = sorted(set(re.findall(r"(?m)^\s*([A-Za-z0-9_.+-]{1,100})\s+=>\s+not found\s*$",
                                      result.stdout[:65536])))[:40]
    if libraries:
        print(f"{label} missing dependencies: {', '.join(libraries)}")
    else:
        print(f"{label} missing dependencies: {'none reported' if result.returncode == 0 else 'ldd unsuccessful'}")


def chromium_version(installed):
    try:
        playwright = version("playwright")
        print(f"Playwright version: {playwright}" if re.fullmatch(r"[0-9.]+", playwright) else "Playwright version: unavailable")
    except PackageNotFoundError:
        print("Playwright version: unavailable")
    if installed:
        try:
            result = subprocess.run([installed, "--version"], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=5, check=False)
            match = re.search(rb"Chromium\s+([0-9.]{1,40})", result.stdout[:4096])
            if result.returncode == 0 and match:
                print(f"Chromium version: {match.group(1).decode('ascii')}")
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    print("Chromium version: unavailable")


def inspect_facts():
    assert os.geteuid() != 0, "Diagnostic requires the same non-root service user"
    assert os.getenv("BOT_HOSTED") == "1", "Diagnostic requires hosted mode"
    print(f"Hosted non-root diagnostic: uid={os.geteuid()} gid={os.getegid()}")
    installed = shutil.which("chromium")
    packaged = "/usr/lib/chromium/chromium"
    helper = "/usr/lib/chromium/chrome-sandbox"
    chromium_version(installed)
    # The actual worker selects the Playwright binary if installed, else
    # PATH Chromium. Record which, not arbitrary environment-supplied paths.
    bundled, selection_known = None, False
    try:
        # Driver startup is an isolated probe with deadline and stderr
        # suppressed, so unrelated driver errors do not produce raw CI output.
        probe = subprocess.run([sys.executable, "-c",
            "from playwright.sync_api import sync_playwright\nwith sync_playwright() as p: print(p.chromium.executable_path)"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=False)
        if probe.returncode == 0 and 0 < len(probe.stdout) < 4096:
            candidate = probe.stdout.decode("utf-8").strip()
            if candidate and "\n" not in candidate and "\x00" not in candidate:
                bundled, selection_known = candidate, True
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        pass
    bundle_exists = bool(bundled and os.path.isfile(bundled))
    selection = "Playwright bundled" if bundle_exists else "system Chromium" if selection_known else "unavailable (driver probe failed)"
    print(f"Worker executable selection: {selection}")
    executable_facts("system Chromium launcher", installed)
    executable_facts("packaged Chromium ELF", packaged)
    executable_facts("packaged Chromium sandbox helper", helper)
    if bundle_exists:
        executable_facts("selected bundled Chromium ELF", bundled)
        missing_libraries("selected bundled Chromium", bundled)
    else:
        missing_libraries("packaged Chromium", packaged)
    missing_libraries("packaged Chromium sandbox helper", helper)
    for label, path in SYSCTL_FILES.items():
        print(f"Kernel {label}: {numeric(read_small(path))}")
    fields = selected_fields(read_small("/proc/self/status"), {"NoNewPrivs", "Seccomp", "Seccomp_filters"})
    for field in ("NoNewPrivs", "Seccomp", "Seccomp_filters"):
        print(f"Process {field}: {fields.get(field, 'unavailable')}")
    # A short user-namespace capability check as the same non-root user.
    # No UID-0 mapping, host namespace access or added capabilities; the
    # subprocess merely attempts an empty user namespace and exits.
    if shutil.which("unshare"):
        try:
            probe = subprocess.run(["unshare", "--user", "--", "true"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   timeout=5, check=False)
            detail = probe.stderr[:4096].lower()
            reason = ("operation not permitted" if b"operation not permitted" in detail else
                      "permission denied" if b"permission denied" in detail else
                      "unsupported" if b"invalid argument" in detail or b"not implemented" in detail else
                      "none" if probe.returncode == 0 else "unspecified")
            print(f"User namespace probe: exit={probe.returncode}; reason={reason}")
        except (OSError, subprocess.TimeoutExpired):
            print("User namespace probe: unavailable")
    else:
        print("User namespace probe: tool unavailable")
    memory_facts()


# Fixed vocabulary only. Unknown lines, URLs, path names, page content,
# environment variables, shell commands and arbitrary provider text are
# never forwarded to a CI log. Labels report signatures, not causal claims.
SIGNATURES = {
    "Chromium sandbox namespace setup failed": rb"failed to move to new namespace|failed to create (?:a )?user namespace|cannot create (?:a )?user namespace",
    "Chromium reports no usable sandbox": rb"no usable sandbox",
    "SUID sandbox helper configuration failed": rb"(?:suid|setuid) sandbox helper binary.*(?:not configured correctly|mode 4755)|sandbox helper.*(?:owned by root|wrong permissions)",
    "SUID sandbox cannot run as intended": rb"setuid sandbox is not running as root|suid sandbox.*(?:not supported|failed|not running as root)",
    "Chromium operation not permitted": rb"operation not permitted",
    "Chromium permission denied": rb"permission denied",
    "Chromium AppArmor/namespace restriction reported": rb"apparmor.*(?:denied|restrict|namespace)|unprivileged user namespaces.*(?:disabled|restrict)",
    "Chromium shared-library load failure": rb"error while loading shared libraries|cannot open shared object file",
    "Chromium executable/file not found": rb"no such file or directory|executable (?:does not exist|not found)",
    "Chromium memory allocation failure": rb"out of memory|cannot allocate memory|oom[- _]kill",
    "Chromium sandbox startup fatal": rb"fatal:.*(?:sandbox|namespace|zygote)",
    "Chromium process terminated by signal": rb"signal=(?:sigkill|sigtrap|sigsegv|sigabrt)|(?:sigkill|sigtrap|sigsegv|sigabrt)",
    "Playwright launched browser process": rb"<launched> pid=",
    "Playwright browser process exited": rb"<process did exit",
    "Worker reported TargetClosedError": rb"browser worker stopped \(targetclosederror\)",
    "Worker reported Chromium unavailable": rb"valueerror: chromium is unavailable",
    "Hosted browser fixture passed": rb"pass: non-root sandboxed hosted worker, script restriction, screenshot, cleanup",
}


def classify_log(stream):
    """Consume a raw pipe in bounded chunks, printing only fixed summaries."""
    counts = Counter()
    observed = 0
    truncated = False
    limit = 2 * 1024 * 1024
    # Reading bounded chunks avoids memory blowup from adversarial giant
    # lines. Drain after the inspection cap so the writer can still exit.
    while chunk := stream.readline(8192):
        observed += len(chunk)
        if observed > limit:
            truncated = True
            continue
        for label, pattern in SIGNATURES.items():
            if re.search(pattern, chunk, re.I):
                counts[label] = min(999, counts[label] + 1)
    if not counts:
        print("Browser launch log: no recognized diagnostic signatures; raw output suppressed")
    else:
        for label, count in sorted(counts.items()):
            print(f"Browser launch signature: {label} (count={count})")
    if truncated:
        print("Browser launch log: inspection cap reached; remaining raw output discarded")
    print("Browser launch raw output suppressed (fixed diagnostic labels only)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--memory-only", action="store_true")
    mode.add_argument("--classify-log", action="store_true")
    args = parser.parse_args()
    if args.classify_log:
        classify_log(sys.stdin.buffer)
    elif args.memory_only:
        assert os.geteuid() != 0 and os.getenv("BOT_HOSTED") == "1"
        memory_facts()
    else:
        inspect_facts()


if __name__ == "__main__":
    main()
