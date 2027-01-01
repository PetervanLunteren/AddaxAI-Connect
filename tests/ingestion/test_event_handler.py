"""
Tests for how a file in the upload directory is picked up.

Files reach the handler two ways: written straight into the upload dir, or
renamed into it. Pure-FTPd renames its atomic upload into place, and the API
renames a file back when an admin reprocesses a rejection. Both must be
processed, and the reject path itself must never come back in.

A file that came in while the service was down is picked up by the scan at
start-up. It must be treated exactly like a live upload.
"""
from pathlib import Path

import pytest
from watchdog.events import FileCreatedEvent, FileMovedEvent

import main


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    """Upload root with a rejected/ subtree, wired into the handler's settings."""
    (tmp_path / "rejected" / "unknown_camera").mkdir(parents=True)
    monkeypatch.setattr(main.settings, "ftps_upload_dir", str(tmp_path))
    monkeypatch.setattr(main.time, "sleep", lambda _: None)
    return tmp_path


@pytest.fixture
def dispatched(monkeypatch):
    """Record what the handler routes, instead of running the real pipeline."""
    calls = []
    monkeypatch.setattr(main, "_dispatch_file", lambda path, ext: calls.append((path, ext)))
    return calls


def test_reprocessed_file_is_handled(uploads, dispatched):
    """A rejection moved back to the upload dir is picked up without a restart."""
    source = uploads / "rejected" / "unknown_camera" / "E1000381.JPG"
    source.touch()
    destination = uploads / "E1000381.JPG"
    source.rename(destination)

    main.IngestionEventHandler().on_moved(
        FileMovedEvent(src_path=str(source), dest_path=str(destination))
    )

    assert dispatched == [(str(destination), "jpg")]


def test_pureftpd_atomic_upload_is_handled(uploads, dispatched):
    """The camera upload path still works, including the AutoRename suffix."""
    source = uploads / ".pureftpd-upload.abc123"
    destination = uploads / "IMG001.JPG.1"
    destination.touch()

    main.IngestionEventHandler().on_moved(
        FileMovedEvent(src_path=str(source), dest_path=str(destination))
    )

    assert dispatched == [(str(destination), "jpg")]


def test_reject_move_is_ignored(uploads, dispatched):
    """Moving a file into rejected/ must not feed it back into the pipeline."""
    source = uploads / "E1000381.JPG"
    destination = uploads / "rejected" / "unknown_camera" / "E1000381.JPG"
    destination.touch()

    main.IngestionEventHandler().on_moved(
        FileMovedEvent(src_path=str(source), dest_path=str(destination))
    )

    assert dispatched == []


def test_move_into_held_is_ignored(uploads, dispatched):
    """A photo put on hold is released by the scheduler, not by the watcher."""
    source = uploads / "E1000381.JPG"
    destination = uploads / "held" / "1763400000__861943071188840__20261117T162652__E1000381.JPG"
    destination.parent.mkdir()
    destination.touch()

    main.IngestionEventHandler().on_moved(
        FileMovedEvent(src_path=str(source), dest_path=str(destination))
    )

    assert dispatched == []


def test_hidden_upload_in_progress_is_ignored(uploads, dispatched):
    """The temp file of an upload is skipped; its visible rename follows."""
    temp = uploads / ".pureftpd-upload.abc123"
    temp.touch()

    main.IngestionEventHandler().on_created(FileCreatedEvent(src_path=str(temp)))

    assert dispatched == []


def test_created_file_with_autorename_suffix_is_handled(uploads, dispatched):
    """A collision name arriving as a new file routes on the real extension."""
    image = uploads / "IMG001.JPG.2"
    image.touch()

    main.IngestionEventHandler().on_created(FileCreatedEvent(src_path=str(image)))

    assert dispatched == [(str(image), "jpg")]


def test_symlink_is_ignored(uploads, dispatched):
    """A link is never followed. It can point at any file on the server."""
    target = uploads.parent / "outside.txt"
    target.write_text("secret")
    link = uploads / "report.txt"
    link.symlink_to(target)

    main.IngestionEventHandler().on_created(FileCreatedEvent(src_path=str(link)))

    assert dispatched == []


def test_symlink_in_rejected_is_ignored(uploads, dispatched):
    """The loop this guards against: a link in rejected/ points outside it, so
    the rejected/ check alone lets it through and it is rejected again, each
    round under a longer name, until the move fails and the watcher dies."""
    target = uploads.parent / "outside.txt"
    target.write_text("secret")
    link = uploads / "rejected" / "unknown_camera" / "report.txt"
    link.symlink_to(target)

    main.IngestionEventHandler().on_moved(
        FileMovedEvent(src_path=str(uploads / "report.txt"), dest_path=str(link))
    )

    assert dispatched == []


def test_directory_events_are_ignored(uploads, dispatched):
    """Nested camera trees create directories; those are not files to process."""
    folder = uploads / "INSTAR"
    folder.mkdir()

    event = FileCreatedEvent(src_path=str(folder))
    event.is_directory = True
    main.IngestionEventHandler().on_created(event)

    assert dispatched == []


def _waiting(uploads, *names):
    paths = [uploads / name for name in names]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return paths


def test_waiting_files_are_routed_like_live_uploads(uploads, dispatched):
    """Pure-FTPd renames a second IMG.JPG to IMG.JPG.1 while the first still
    waits, so the renamed file shows up exactly when the service was down.
    The scan used to read its extension as ".1" and leave it for good."""
    _waiting(uploads, "IMG.JPG", "IMG.JPG.1", "DailyReport.txt.3", "clip.mp4", "x.gif", "noextension")

    main.process_waiting_files(uploads)

    assert sorted((Path(path).name, ext) for path, ext in dispatched) == [
        ("DailyReport.txt.3", "txt"),
        ("IMG.JPG", "jpg"),
        ("IMG.JPG.1", "jpg"),
        ("clip.mp4", "mp4"),
        ("noextension", ""),
        ("x.gif", "gif"),
    ]


def test_waiting_file_in_a_nested_camera_folder_is_found(uploads, dispatched):
    (photo,) = _waiting(uploads, "INSTAR/lat52.02_lon12.98/20260409/images/A.jpeg")

    main.process_waiting_files(uploads)

    assert dispatched == [(str(photo), "jpeg")]


def test_scan_leaves_what_the_handler_leaves(uploads, dispatched):
    """Rejected and held files, upload temp files and links are not new input."""
    _waiting(
        uploads,
        "rejected/unknown_camera/E1000381.JPG",
        "held/1763400000__861943071188840__20261117T162652__E1000381.JPG",
        ".pureftpd-upload.abc123",
    )
    target = uploads.parent / "outside.txt"
    target.write_text("secret")
    (uploads / "report.txt").symlink_to(target)

    main.process_waiting_files(uploads)

    assert dispatched == []


def test_one_failing_file_does_not_stop_the_scan(uploads, monkeypatch):
    _waiting(uploads, "A.JPG", "B.JPG")
    seen = []

    def dispatch(path, ext):
        seen.append(Path(path).name)
        raise RuntimeError("broken file")

    monkeypatch.setattr(main, "_dispatch_file", dispatch)

    main.process_waiting_files(uploads)

    assert sorted(seen) == ["A.JPG", "B.JPG"]
