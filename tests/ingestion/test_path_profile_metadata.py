"""
A photo from a path profile (INSTAR, SPARROW) has no EXIF, so ingestion
records its size itself. Classification needs width and height to turn the
detection boxes into crops, and failed every such photo without them.

A damaged photo is rejected like any other bad file, not left in the upload
folder.
"""
from PIL import Image

import main


def test_path_profile_photo_records_its_size(tmp_path, monkeypatch):
    photo = tmp_path / "SPARROW" / "9527000OM7L01FUM_00_20261222161912.jpg"
    photo.parent.mkdir()
    Image.new("RGB", (640, 360)).save(photo)

    stored = {}
    monkeypatch.setattr(main.settings, "ftps_upload_dir", str(tmp_path))
    monkeypatch.setattr(main, "get_camera_by_device_id", lambda device_id: 55)
    monkeypatch.setattr(main, "_store_image", lambda *args: stored.update(exif=args[-1]))

    main.process_image(str(photo))

    assert stored["exif"] == {
        "source": "path",
        "relative_path": "SPARROW/9527000OM7L01FUM_00_20261222161912.jpg",
        "width": 640,
        "height": 360,
    }


def test_damaged_path_profile_photo_is_rejected(tmp_path, monkeypatch):
    # The file check before this only reads the first three bytes.
    photo = tmp_path / "SPARROW" / "9527000OM7L01FUM_00_20261222161912.jpg"
    photo.parent.mkdir()
    photo.write_bytes(b"\xff\xd8\xff" + b"not a photo" * 20)

    rejected, stored = [], []
    monkeypatch.setattr(main.settings, "ftps_upload_dir", str(tmp_path))
    monkeypatch.setattr(main, "_reject", lambda path, reason, *a, **kw: rejected.append((reason, kw)))
    monkeypatch.setattr(main, "_store_image", lambda *args: stored.append(args))

    main.process_image(str(photo))

    assert not stored
    assert len(rejected) == 1
    reason, fields = rejected[0]
    assert reason == "validation_failed"
    assert fields["device_id"] == "9527000OM7L01FUM"
