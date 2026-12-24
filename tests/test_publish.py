import subprocess

import pytest

from awards_tracker import config, publish


def git(folder, *args):
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(monkeypatch, tmp_path):
    """A project folder connected to a stand-in for GitHub."""
    hub, root = tmp_path / "hub.git", tmp_path / "project"
    (root / "site" / "data").mkdir(parents=True)
    (root / "site" / "photos").mkdir()
    git(tmp_path, "init", "--quiet", "--bare", "-b", "master", str(hub))
    git(root, "init", "--quiet", "-b", "master")
    git(root, "remote", "add", "origin", str(hub))
    (root / "site" / "data" / "rankings.json").write_text("week 1")
    (root / "code.py").write_text("finished")
    git(root, "add", ".")
    git(root, "commit", "--quiet", "-m", "start")
    git(root, "push", "--quiet", "origin", "master")
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(config, "SITE_DATA", root / "site" / "data" / "rankings.json")
    monkeypatch.setattr(config, "SITE_PHOTOS", root / "site" / "photos")
    return root, hub


def new_week(root):
    (root / "site" / "data" / "rankings.json").write_text("week 2")
    (root / "site" / "photos" / "7.png").write_bytes(b"png")


def test_sends_rankings_and_photos_once(repo):
    root, hub = repo
    assert not publish.push_site("nothing new")
    new_week(root)
    assert publish.push_site("week 2")
    assert git(hub, "show", "master:site/data/rankings.json") == "week 2"
    assert git(hub, "show", "master:site/photos/7.png") == "png"
    assert git(hub, "log", "-1", "--format=%an %s", "master") == "Test week 2"
    assert git(root, "status", "--porcelain") == ""  # this folder is in step
    assert not publish.push_site("again")


def test_never_sends_other_work(repo):
    root, hub = repo
    (root / "code.py").write_text("committed, not pushed")
    git(root, "commit", "--quiet", "-am", "private")
    (root / "code.py").write_text("staged")
    git(root, "add", "code.py")
    before = git(root, "rev-parse", "HEAD")
    new_week(root)
    assert publish.push_site("week 2")
    assert git(hub, "show", "master:code.py") == "finished"
    assert git(hub, "log", "--format=%s", "master").splitlines() == ["week 2", "start"]
    assert git(root, "rev-parse", "HEAD") == before
    assert git(root, "diff", "--cached", "--name-only") == "code.py"


def test_a_failed_push_is_retried(repo):
    root, hub = repo
    new_week(root)
    hub.rename(hub.with_name("offline"))
    with pytest.raises(publish.PublishError):
        publish.push_site("week 2")
    hub.with_name("offline").rename(hub)
    assert publish.push_site("week 2")
