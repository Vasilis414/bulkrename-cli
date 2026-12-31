import json
from pathlib import Path

import pytest

from bulkrename_cli import engine
from bulkrename_cli.cli import main


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    return root


def fill(folder, *names):
    """Create files that contain their own original name."""
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)


def contents(folder):
    """Map current names to original names, ignoring undo logs."""
    return {
        path.relative_to(folder).as_posix(): path.read_text()
        for path in folder.rglob("*")
        if path.is_file() and not path.name.startswith(engine.LOG_PREFIX)
    }


def logs(folder):
    return sorted(folder.glob(engine.LOG_PREFIX + "*"))


def bulkrename(folder, *options):
    return main([str(folder), *options])


def test_dry_run_is_the_default_and_changes_nothing(folder, capsys):
    fill(folder, "a.txt", "b.txt")
    assert bulkrename(folder, "--prefix", "x_") == 0
    assert contents(folder) == {"a.txt": "a.txt", "b.txt": "b.txt"}
    assert logs(folder) == []
    out = capsys.readouterr().out
    assert "a.txt -> x_a.txt" in out and "Dry run: 2 files" in out


def test_apply(folder, capsys):
    fill(folder, "IMG_1.jpg", "IMG_2.jpg", "notes.txt")
    assert bulkrename(folder, "-f", "IMG_", "-t", "photo-", "--apply") == 0
    assert contents(folder) == {
        "photo-1.jpg": "IMG_1.jpg", "photo-2.jpg": "IMG_2.jpg", "notes.txt": "notes.txt",
    }
    assert len(logs(folder)) == 1
    assert "Renamed 2 files" in capsys.readouterr().out


def test_numbering_uses_natural_order(folder):
    fill(folder, "p10.jpg", "p2.jpg", "p1.jpg")
    assert bulkrename(folder, "--name", "trip_{n}", "--pad", "2", "--apply") == 0
    assert contents(folder) == {
        "trip_01.jpg": "p1.jpg", "trip_02.jpg": "p2.jpg", "trip_03.jpg": "p10.jpg",
    }


def test_only_matching_files_are_numbered(folder):
    fill(folder, "a.txt", "img-x.txt", "img-y.txt")
    assert bulkrename(folder, "-f", "img-.", "-t", "{n}", "--apply") == 0
    assert set(contents(folder)) == {"a.txt", "1.txt", "2.txt"}


def test_extension_filter(folder):
    fill(folder, "a.JPG", "b.png", "c.txt", "jpg")
    assert bulkrename(folder, "-e", "jpg,.png", "--prefix", "x_", "--apply") == 0
    assert set(contents(folder)) == {"x_a.JPG", "x_b.png", "c.txt", "jpg"}


def test_subfolders_need_recursive_and_hidden_files_need_hidden(folder):
    fill(folder, "a.txt", ".secret", "sub/b.txt", ".git/config")
    bulkrename(folder, "--prefix", "x_", "--apply")
    assert set(contents(folder)) == {"x_a.txt", ".secret", "sub/b.txt", ".git/config"}
    bulkrename(folder, "--prefix", "y_", "--recursive", "--apply")
    assert set(contents(folder)) == {"y_x_a.txt", ".secret", "sub/y_b.txt", ".git/config"}
    bulkrename(folder, "--suffix", "_z", "--hidden", "--apply")
    assert set(contents(folder)) == {"y_x_a_z.txt", ".secret_z", "sub/y_b.txt", ".git/config"}


# --- collisions ----------------------------------------------------------


@pytest.mark.parametrize("mode", [[], ["--apply"]])
def test_two_files_with_the_same_target_abort_everything(folder, capsys, mode):
    fill(folder, "a1.txt", "a2.txt", "b1.md")
    before = contents(folder)
    assert bulkrename(folder, "-f", r"\d", *mode) == 1
    assert contents(folder) == before and logs(folder) == []
    assert "would both become 'a.txt'" in capsys.readouterr().err


def test_existing_file_is_never_overwritten(folder, capsys):
    fill(folder, "a.txt", "b.txt")
    before = contents(folder)
    assert bulkrename(folder, "-f", "a", "-t", "b", "--apply") == 1
    assert contents(folder) == before and logs(folder) == []
    assert "would overwrite the existing 'b.txt'" in capsys.readouterr().err


def test_chain_is_not_a_collision(folder):
    fill(folder, "1.txt", "2.txt", "3.txt")
    assert bulkrename(folder, "--name", "{n}", "--start", "2", "--apply") == 0
    assert contents(folder) == {"2.txt": "1.txt", "3.txt": "2.txt", "4.txt": "3.txt"}
    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == {"1.txt": "1.txt", "2.txt": "2.txt", "3.txt": "3.txt"}


def test_case_only_change(folder):
    # Meaningful on case-insensitive systems, where the target "exists".
    fill(folder, "Photo.txt")
    assert bulkrename(folder, "--case", "lower", "--apply") == 0
    assert contents(folder) == {"photo.txt": "Photo.txt"}
    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == {"Photo.txt": "Photo.txt"}


def test_swap(folder):
    fill(folder, "a", "b")
    a, b = folder / "a", folder / "b"
    engine.execute([engine.make_rename(a, b), engine.make_rename(b, a)])
    assert contents(folder) == {"a": "b", "b": "a"}


def test_failure_halfway_rolls_back(folder, monkeypatch, capsys):
    fill(folder, "1.txt", "2.txt", "3.txt")
    before = contents(folder)
    real_rename = engine._move

    def flaky(source, target):
        if Path(target).name == "4.txt":
            raise PermissionError("disk says no")
        real_rename(source, target)

    monkeypatch.setattr(engine, "_move", flaky)
    assert bulkrename(folder, "--name", "{n}", "--start", "2", "--apply") == 1
    assert contents(folder) == before and logs(folder) == []
    assert "rolled back" in capsys.readouterr().err


# --- undo ----------------------------------------------------------------


def test_undo_previews_then_restores(folder, capsys):
    fill(folder, "a.txt", "sub/b.txt")
    before = contents(folder)
    bulkrename(folder, "--prefix", "x_", "-r", "--apply")
    renamed = contents(folder)

    assert bulkrename(folder, "--undo") == 0
    assert contents(folder) == renamed and len(logs(folder)) == 1
    assert "Dry run: 2 files would be restored" in capsys.readouterr().out

    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == before and logs(folder) == []


def test_undo_steps_back_one_run_at_a_time(folder):
    fill(folder, "a.txt")
    bulkrename(folder, "--prefix", "1", "--apply")
    bulkrename(folder, "--prefix", "2", "--apply")
    bulkrename(folder, "--undo", "--apply")
    assert set(contents(folder)) == {"1a.txt"}
    bulkrename(folder, "--undo", "--apply")
    assert set(contents(folder)) == {"a.txt"}
    assert bulkrename(folder, "--undo", "--apply") == 1


def test_undo_does_not_overwrite_a_new_file(folder):
    fill(folder, "a.txt")
    bulkrename(folder, "--prefix", "x_", "--apply")
    (folder / "a.txt").write_text("newer")
    assert bulkrename(folder, "--undo", "--apply") == 1
    assert contents(folder) == {"x_a.txt": "a.txt", "a.txt": "newer"}
    assert len(logs(folder)) == 1


def test_undo_skips_deleted_files(folder, capsys):
    fill(folder, "a.txt", "b.txt")
    bulkrename(folder, "--prefix", "x_", "--apply")
    (folder / "x_a.txt").unlink()
    assert bulkrename(folder, "--undo", "--apply") == 0
    assert set(contents(folder)) == {"b.txt"}
    assert "x_a.txt no longer exists" in capsys.readouterr().err


def test_undo_after_a_crash_between_moves(folder):
    fill(folder, "1.txt", "2.txt")
    bulkrename(folder, "--name", "{n}", "--start", "2", "--apply")
    # Recreate the moment where one file is still under its temporary name.
    log = logs(folder)[0]
    data = json.loads(log.read_text())
    data["complete"] = False
    log.write_text(json.dumps(data))
    (folder / "3.txt").rename(folder / data["renames"][1]["temp"])
    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == {"1.txt": "1.txt", "2.txt": "2.txt"}


def test_failed_rollback_keeps_the_log_for_undo(folder, monkeypatch, capsys):
    fill(folder, "a.txt", "b.txt")
    before = contents(folder)
    real_rename = engine._move

    def broken(source, target):
        if Path(source).name != "a.txt":
            raise PermissionError("disk says no")
        real_rename(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(engine, "_move", broken)
        assert bulkrename(folder, "--prefix", "x_", "--apply") == 1
    assert "could not restore" in capsys.readouterr().err
    assert set(contents(folder)) == {"x_a.txt", "b.txt"}
    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == before


@pytest.mark.parametrize(
    "change, message",
    [
        ({"folder": ".."}, "unsafe folder"),
        ({"old": "../a"}, "unsafe file name"),
        ({"new": ".."}, "unsafe file name"),
    ],
)
def test_undo_refuses_a_log_pointing_elsewhere(folder, capsys, change, message):
    entry = {"folder": ".", "old": "a", "new": "b", "temp": "c", **change}
    log = folder / (engine.LOG_PREFIX + "1.json")
    log.write_text(json.dumps({"version": 1, "complete": True, "renames": [entry]}))
    assert bulkrename(folder, "--undo", "--apply") == 1
    assert message in capsys.readouterr().err


# --- errors --------------------------------------------------------------


@pytest.mark.parametrize("template", ["a/b", "", "a\\b", "x" * 300])
def test_unusable_names(folder, template):
    fill(folder, "file")
    assert bulkrename(folder, "--name", template, "--apply") == 1
    assert set(contents(folder)) == {"file"}


def test_windows_name_rules():
    assert engine.name_problem("a:b", windows=True)
    assert engine.name_problem("nul.txt", windows=True)
    assert engine.name_problem("a.", windows=True)
    assert engine.name_problem("a:b", windows=False) is None
    assert engine.name_problem("console.txt", windows=True) is None


def test_missing_folder(tmp_path, capsys):
    assert bulkrename(tmp_path / "nope", "--prefix", "x") == 1
    assert "not a folder" in capsys.readouterr().err


@pytest.mark.parametrize("options", [[], ["--undo", "--prefix", "x"], ["-f", "["]])
def test_usage_errors(folder, options):
    with pytest.raises(SystemExit) as info:
        bulkrename(folder, *options)
    assert info.value.code == 2


def test_nothing_to_rename(folder, capsys):
    fill(folder, "a.txt")
    assert bulkrename(folder, "-f", "zzz", "--apply") == 0
    assert "Nothing to rename" in capsys.readouterr().out
    assert logs(folder) == []


@pytest.mark.parametrize("finalized", [1, 2, 3])
def test_undo_recovers_interrupted_cycle(folder, finalized):
    fill(folder, "a", "b", "c")
    a, b, c = (folder / name for name in ("a", "b", "c"))
    moves = [engine.make_rename(source, target) for source, target in ((a, b), (b, c), (c, a))]
    before = contents(folder)
    log = folder / (engine.LOG_PREFIX + "1.json")
    engine._write_log(log, folder, moves)
    for move in moves:
        engine._move(move.source, move.temp)
    for move in moves[:finalized]:
        engine._move(move.temp, move.target)

    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == before
    assert logs(folder) == []


def test_new_destination_after_preflight_is_never_overwritten(folder, monkeypatch):
    fill(folder, "a")
    source, target = folder / "a", folder / "b"
    original_move = engine._move

    def late_file(old, new):
        target.write_text("created during the run")
        original_move(old, new)

    monkeypatch.setattr(engine, "_move", late_file)
    with pytest.raises(engine.RenameError, match="rolled back"):
        engine.execute([engine.make_rename(source, target)])
    assert contents(folder) == {"a": "a", "b": "created during the run"}


def test_legacy_completed_log_can_still_be_undone(folder):
    fill(folder, "new")
    log = folder / (engine.LOG_PREFIX + "1.json")
    log.write_text(json.dumps({
        "version": 1, "complete": True,
        "renames": [{"folder": ".", "old": "old", "new": "new", "temp": ".temp"}],
    }))
    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == {"old": "new"}


def test_retry_after_interrupted_undo_of_swap(folder):
    fill(folder, "a", "b")
    before = contents(folder)
    a, b = folder / "a", folder / "b"
    log = engine.apply_renames(folder, [engine.make_rename(a, b), engine.make_rename(b, a)])
    planned, missing = engine.plan_undo(log)
    assert not missing
    for move in planned:
        engine._move(move.source, move.temp)
    engine._move(planned[0].temp, planned[0].target)

    assert bulkrename(folder, "--undo", "--apply") == 0
    assert contents(folder) == before
    assert logs(folder) == []
