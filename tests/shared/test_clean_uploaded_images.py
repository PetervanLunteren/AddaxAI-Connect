"""The choice in scripts/clean_uploaded_images.py, without a database."""
import importlib.util
import os

_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "clean_uploaded_images.py")
_spec = importlib.util.spec_from_file_location("clean_uploaded_images", _PATH)
clean_uploaded_images = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(clean_uploaded_images)
sort_files = clean_uploaded_images.sort_files


def test_a_file_no_row_names_is_a_leftover():
    on_disk = ["camera_1.jpg", "camera_1_thumb.jpg", "camera_2.jpg", "camera_2_thumb.jpg"]
    in_use = {"camera_1.jpg", "camera_1_thumb.jpg"}

    assert sort_files(on_disk, in_use) == (["camera_2.jpg", "camera_2_thumb.jpg"], [])


def test_files_in_use_are_never_leftovers():
    names = ["project_3.png", "project_3_thumb.jpg"]

    assert sort_files(names, set(names)) == ([], [])


def test_a_row_without_its_file_changes_nothing():
    assert sort_files([], {"camera_9.jpg"}) == ([], [])


def test_other_extensions_are_listed_in_use_or_not():
    on_disk = ["camera_3.html", "camera_5.js", "camera_6.JPG", "camera_7.jpeg", "camera_8"]
    in_use = {"camera_3.html", "camera_6.JPG", "camera_7.jpeg"}

    leftovers, odd = sort_files(on_disk, in_use)

    assert leftovers == ["camera_5.js", "camera_8"]
    assert odd == ["camera_3.html", "camera_5.js", "camera_8"]
