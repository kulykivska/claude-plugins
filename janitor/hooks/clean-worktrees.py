#!/usr/bin/env python3
"""Remove linked git worktrees whose pull request is merged. Off until
JANITOR_WORKTREE_ROOTS lists the folders to sweep (colon separated).

SessionStart sweeps at most once a day; a `gh pr merge` in Bash sweeps right away.
The work runs in a detached process, so a session never waits for it."""
import json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

STATE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "janitor")
STAMP = os.path.join(STATE, "clean-worktrees.stamp")
LOG = os.path.join(STATE, "clean-worktrees.log")
DAY = 86400
# Ignored files that a build recreates. Anything else ignored (.env, local data) keeps the worktree.
REBUILT = {"node_modules", "dist", "build", ".build", "DerivedData", ".gradle", ".kotlin", ".nx", ".turbo", ".next",
           ".vite", ".cache", ".husky", "coverage", "__pycache__", ".pytest_cache", ".ruff_cache", ".DS_Store",
           ".eslintcache"}


def log(message):
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%F %T')} {message}\n")


def run(*args, cwd=None):
    """stdout, or None when the command failed: callers treat None as 'keep it'."""
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip("\n") if r.returncode == 0 else None


def git(path, *args):
    return run("git", "--no-optional-locks", "-C", path, *args)


def busy_dirs():
    try:
        r = subprocess.run(["lsof", "-w", "-d", "cwd", "-Fn"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    # lsof exits 1 when it cannot read some process, so trust the output, not the code.
    return [line[1:] for line in r.stdout.splitlines() if line.startswith("n/")] or None


def rebuilt(entry):
    parts = entry.strip('"').rstrip("/").split("/")
    if parts[-1].startswith(".env"):
        return False
    return any(p in REBUILT for p in parts) or entry.endswith(".tsbuildinfo")


def removable(path):
    branch, head = git(path, "branch", "--show-current"), git(path, "rev-parse", "HEAD")
    status = git(path, "status", "--porcelain", "--ignored")
    if not branch or not head or status is None:
        return False
    if not all(l.startswith("!! ") and rebuilt(l[3:]) for l in status.splitlines()):
        return False
    out = run("gh", "pr", "list", "--head", branch, "--state", "all", "--limit", "20",
              "--json", "state,headRefOid", cwd=path)
    try:
        prs = json.loads(out or "")
    except ValueError:
        log(f"kept, gh could not list pull requests: {path}")
        return False
    return not any(p["state"] == "OPEN" for p in prs) and any(
        p["state"] == "MERGED" and p["headRefOid"] == head for p in prs)


def sweep(roots):
    busy = busy_dirs()
    if busy is None:
        log("sweep skipped, lsof gave no answer")
        return
    paths = []
    for root in roots:
        root = os.path.realpath(os.path.expanduser(root))
        if os.path.isdir(root):
            # A linked worktree has a .git file; a clone has a .git folder and is never touched.
            paths += [e.path for e in os.scandir(root)
                      if e.is_dir(follow_symlinks=False) and os.path.isfile(os.path.join(e.path, ".git"))]
    paths = [p for p in paths if not any(b == p or b.startswith(p + "/") for b in busy)]
    with ThreadPoolExecutor(6) as pool:
        merged = [p for p, ok in zip(paths, pool.map(removable, paths)) if ok]
    for path in merged:
        common = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
        # No --force: git itself refuses when something is uncommitted.
        ok = common and run("git", "--git-dir", common, "worktree", "remove", path) is not None
        log(f"{'removed' if ok else 'kept, git refused'}: {path}")


def main():
    roots = [r for r in os.environ.get("JANITOR_WORKTREE_ROOTS", "").split(":") if r]
    if not roots:
        return
    os.makedirs(STATE, exist_ok=True)
    if sys.argv[1:] == ["--sweep"]:
        sweep(roots)
        return
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if event.get("hook_event_name") == "PostToolUse":
        command = (event.get("tool_input") or {}).get("command", "")
        if not re.search(r"\bgh\s+pr\s+merge\b", command):
            return
    elif os.path.exists(STAMP) and time.time() - os.path.getmtime(STAMP) < DAY:
        return
    open(STAMP, "w").close()
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--sweep"], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
