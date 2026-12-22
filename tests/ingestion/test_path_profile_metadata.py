"""
A photo from a path profile (INSTAR, SPARROW) has no EXIF, so ingestion
records its size itself. Classification needs width and height to turn the
detection boxes into crops, and failed every such photo without them.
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
