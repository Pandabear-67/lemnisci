"""Sends the website's weekly files to GitHub, which makes Vercel update the site.

Only the rankings file and player photos are sent. The commit is built directly
on GitHub's latest version in a separate index, so unfinished, staged or
unpushed work in this folder is never included.
"""

import logging
import os
import subprocess
import tempfile
from pathlib import Path

from . import config

log = logging.getLogger(__name__)

BRANCH = "master"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # the Sunday task has no console


class PublishError(Exception):
    """GitHub could not be updated; the next run tries again."""


def _git(*args: str, **env: str) -> str:
    # Never wait for a password: nobody is there to type it.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", **env}
    try:
        done = subprocess.run(["git", *args], cwd=config.ROOT, env=env, text=True, encoding="utf-8",
                              capture_output=True, timeout=120, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PublishError(f"git {args[0]} did not run: {exc}") from exc
    if done.returncode:
        raise PublishError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def push_site(message: str) -> bool:
    """Send the weekly files. Returns False when GitHub already has them."""
    remote = f"refs/remotes/origin/{BRANCH}"
    _git("fetch", "--quiet", "origin", f"+refs/heads/{BRANCH}:{remote}")
    parent = _git("rev-parse", remote)
    paths = [path.relative_to(config.ROOT).as_posix()
             for path in (config.SITE_DATA, config.SITE_PHOTOS) if path.exists()]

    with tempfile.TemporaryDirectory() as folder:
        index = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        _git("read-tree", parent, **index)
        _git("add", "--", *paths, **index)
        tree = _git("write-tree", **index)
    if tree == _git("rev-parse", f"{parent}^{{tree}}"):
        log.info("The website on GitHub is already up to date")
        return False

    # This PC has no git identity set up, so sign like the latest commit.
    name, email = _git("log", "-1", "--format=%an%n%ae", parent).splitlines()
    commit = _git("commit-tree", tree, "-p", parent, "-m", message, **{
        f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
        for key, value in (("NAME", name), ("EMAIL", email))})
    _git("push", "--quiet", "origin", f"{commit}:refs/heads/{BRANCH}")
    log.info("Sent the new rankings to GitHub (%s)", commit[:7])

    # Keep this folder in step, unless it has moved on by itself.
    if _git("rev-parse", "--abbrev-ref", "HEAD") == BRANCH and _git("rev-parse", "HEAD") == parent:
        _git("update-ref", f"refs/heads/{BRANCH}", commit, parent)
        _git("reset", "--quiet", "--", *paths)
    return True
