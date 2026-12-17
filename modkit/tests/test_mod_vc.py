#!/usr/bin/env python3
"""Tests for mod SOURCE version control (openwrath mod snapshot / history / restore).

CI-safe: a synthetic mod project (mod.toml + src/) in a tmpdir; real git with a NEUTRAL identity (so no
machine git config is needed and the user's email never appears). No EA content. Proves: snapshots commit
source only (a *.big is git-ignored), history lists them, restore reverts source (including removing files
added after the snapshot), and restore is itself reversible.

Runs with pytest if available, else as a plain script:  python3 modkit/tests/test_mod_vc.py
"""
import argparse
import contextlib
import importlib.util
import io
import shutil
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPENWRATH = HERE.parent / "openwrath"

_mod = None


def _cli():
    global _mod
    if _mod is None:
        loader = SourceFileLoader("openwrath_cli", str(OPENWRATH))
        spec = importlib.util.spec_from_loader("openwrath_cli", loader)
        _mod = importlib.util.module_from_spec(spec)
        loader.exec_module(_mod)
    return _mod


@contextlib.contextmanager
def _muted():
    with contextlib.redirect_stdout(io.StringIO()):
        yield


def _project(tmp: Path) -> Path:
    proj = tmp / "mymod"
    (proj / "src").mkdir(parents=True)
    (proj / "mod.toml").write_text('name = "mymod"\ntarget = ""\nstream = "static_mod"\nsources = []\n')
    (proj / "src" / "unit.xml").write_text("<GameObject id=\"X\">v1</GameObject>\n")
    return proj


def _run(cli, func, **kw):
    with _muted():
        return func(argparse.Namespace(**kw))


def _skip_if_no_git():
    if shutil.which("git") is None:
        print("  SKIP (git not on PATH)")
        return True
    return False


def test_snapshot_commits_source_but_not_built_big(tmp_path):
    if _skip_if_no_git():
        return
    cli = _cli()
    proj = _project(tmp_path)
    (proj / "mymod.big").write_bytes(b"BIG4derived-artifact-should-be-ignored")   # a built artifact
    _run(cli, cli.cmd_mod_snapshot, project=str(proj), message="first")
    assert (proj / ".git").is_dir()
    assert (proj / ".gitignore").exists()
    tracked = cli._mod_git(proj, "ls-files").stdout.split()
    assert "src/unit.xml" in tracked and "mod.toml" in tracked and ".gitignore" in tracked
    assert "mymod.big" not in tracked, "a built *.big must be git-ignored (zero-EA / derived)"


def test_history_lists_snapshots_and_neutral_identity(tmp_path):
    if _skip_if_no_git():
        return
    cli = _cli()
    proj = _project(tmp_path)
    _run(cli, cli.cmd_mod_snapshot, project=str(proj), message="first")
    (proj / "src" / "unit.xml").write_text("<GameObject id=\"X\">v2</GameObject>\n")
    _run(cli, cli.cmd_mod_snapshot, project=str(proj), message="second")
    log = cli._mod_git(proj, "log", "--pretty=%s").stdout.split("\n")
    assert log[:2] == ["second", "first"]
    # the user's identity/email never appears — snapshots use a neutral author
    who = cli._mod_git(proj, "log", "-1", "--pretty=%an <%ae>").stdout.strip()
    assert who == "OpenWrath <openwrath@localhost>"


def test_restore_reverts_source_and_removes_later_adds(tmp_path):
    if _skip_if_no_git():
        return
    cli = _cli()
    proj = _project(tmp_path)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.cmd_mod_snapshot(argparse.Namespace(project=str(proj), message="first"))
    first_hash = out.getvalue().split("snapshot saved:")[1].split()[0]
    # evolve: change unit.xml and ADD a new file, snapshot
    (proj / "src" / "unit.xml").write_text("<GameObject id=\"X\">v2</GameObject>\n")
    (proj / "src" / "extra.xml").write_text("<FXList id=\"Y\"/>\n")
    _run(cli, cli.cmd_mod_snapshot, project=str(proj), message="second")
    # restore to the first snapshot
    _run(cli, cli.cmd_mod_restore, project=str(proj), ref=first_hash)
    assert (proj / "src" / "unit.xml").read_text() == "<GameObject id=\"X\">v1</GameObject>\n"
    assert not (proj / "src" / "extra.xml").exists(), "a file added after the snapshot must be removed on restore"
    # restore is reversible: the 'second' state is still in history
    subjects = cli._mod_git(proj, "log", "--pretty=%s").stdout
    assert "second" in subjects


def test_snapshot_noop_when_unchanged(tmp_path):
    if _skip_if_no_git():
        return
    cli = _cli()
    proj = _project(tmp_path)
    _run(cli, cli.cmd_mod_snapshot, project=str(proj), message="first")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cli.cmd_mod_snapshot(argparse.Namespace(project=str(proj), message="again"))
    assert "nothing to save" in out.getvalue()
    assert len(cli._mod_git(proj, "log", "--pretty=%h").stdout.split()) == 1


if __name__ == "__main__":
    import inspect
    import tempfile
    import traceback
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        with tempfile.TemporaryDirectory() as td:
            try:
                t(Path(td)) if "tmp_path" in inspect.signature(t).parameters else t()
                print(f"  PASS {t.__name__}")
                passed += 1
            except Exception:
                print(f"  FAIL {t.__name__}")
                traceback.print_exc()
    print(f"\n{passed}/{len(tests)} passed")
    sys.exit(0 if passed == len(tests) else 1)
