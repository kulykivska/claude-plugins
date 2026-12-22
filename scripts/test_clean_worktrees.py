#!/usr/bin/env python3
"""clean-worktrees.py on real git worktrees, with fake gh and lsof."""
import json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "janitor", "hooks", "clean-worktrees.py")
tmp = os.path.realpath(tempfile.mkdtemp())
work, bins, main = (os.path.join(tmp, d) for d in ("work", "bin", "work/main"))
os.makedirs(bins); os.makedirs(main)
env = {**os.environ, "PATH": bins + ":" + os.environ["PATH"], "XDG_CACHE_HOME": os.path.join(tmp, "cache"),
       "JANITOR_WORKTREE_ROOTS": work, "GIT_CONFIG_GLOBAL": os.devnull}


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, env=env,
                          check=True, capture_output=True, text=True).stdout.strip()


def write(path, text, mode=0o644):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


git(main, "init", "-q", "-b", "main")
write(os.path.join(main, ".gitignore"), "node_modules/\n.env\n")
git(main, "add", "."); git(main, "commit", "-qm", "init")
prs = {}
#        name           PR state   sha matches  keep
CASES = [("merged",     "MERGED",  True,        False),
         ("open",       "OPEN",    True,        True),
         ("no-pr",      None,      True,        True),
         ("new-commit", "MERGED",  False,       True),
         ("dirty",      "MERGED",  True,        True),
         ("env-file",   "MERGED",  True,        True),
         ("nested-env", "MERGED",  True,        True),
         ("gh-fails",   "MERGED",  True,        True),
         ("in-use",     "MERGED",  True,        True)]
for name, state, same, _ in CASES:
    path = os.path.join(work, name)
    git(main, "worktree", "add", "-q", "-b", name, path)
    git(path, "commit", "-q", "--allow-empty", "-m", name)
    sha = git(path, "rev-parse", "HEAD")
    prs[name] = [{"state": state, "headRefOid": sha if same else "0" * 40}] if state else []
os.makedirs(os.path.join(work, "merged", "node_modules")); write(os.path.join(work, "merged", "node_modules", "x"), "")
write(os.path.join(work, "dirty", "new.txt"), "x")
write(os.path.join(work, "env-file", ".env"), "x")
os.makedirs(os.path.join(work, "nested-env", "build"))
write(os.path.join(work, "nested-env", "build", "keep"), "")
git(os.path.join(work, "nested-env"), "add", "."); git(os.path.join(work, "nested-env"), "commit", "-qm", "build")
prs["nested-env"][0]["headRefOid"] = git(os.path.join(work, "nested-env"), "rev-parse", "HEAD")
write(os.path.join(work, "nested-env", "build", ".env"), "x")
del prs["gh-fails"]
write(os.path.join(tmp, "prs.json"), json.dumps(prs))
write(os.path.join(bins, "gh"), f"#!{sys.executable}\nimport json,sys\n"
      f"print(json.dumps(json.load(open({tmp + '/prs.json'!r}))[sys.argv[sys.argv.index('--head') + 1]]))\n", 0o755)
write(os.path.join(bins, "lsof"), f"#!/bin/sh\necho p1\necho n{work}/in-use/src\n", 0o755)

subprocess.run([sys.executable, HOOK, "--sweep"], env=env, check=True)
bad = [n for n, _, _, keep in CASES if os.path.isdir(os.path.join(work, n)) != keep]
if not os.path.isdir(main):
    bad.append("main clone removed")


def hook(event, **extra):
    stamp = os.path.join(tmp, "cache", "janitor", "clean-worktrees.stamp")
    if os.path.exists(stamp):
        os.remove(stamp)
    subprocess.run([sys.executable, HOOK], input=json.dumps(event), text=True, env={**env, **extra}, check=True)
    return os.path.exists(stamp)


bash = lambda c: {"hook_event_name": "PostToolUse", "tool_input": {"command": c}}
for label, got, want in (("merge triggers", hook(bash("cd x && gh pr merge 5 --squash")), True),
                         ("other command", hook(bash("gh pr view 5")), False),
                         ("session start", hook({"hook_event_name": "SessionStart"}), True),
                         ("off by default", hook({"hook_event_name": "SessionStart"}, JANITOR_WORKTREE_ROOTS=""), False)):
    if got != want:
        bad.append(label)
print("FAIL: " + ", ".join(bad) if bad else f"OK: {len(CASES)} worktrees, 4 triggers")
sys.exit(bool(bad))
