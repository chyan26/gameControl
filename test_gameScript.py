import pytest
from PIL import Image

import gameScript as g


@pytest.fixture
def processor():
    p = g.ImageProcessor()
    yield p
    p.cleanup()


@pytest.mark.parametrize("texts, expected", [
    ([], None),
    (None, None),
    (["abc"], None),
    (["12345"], "12345"),
    (["1,234,567"], "1234567"),
    (["", "42"], "42"),
])
def test_parse_number(texts, expected):
    assert g.parse_number(texts) == expected


def test_prepare_ocr_image_crops_to_configured_box():
    img = Image.new("RGB", (1000, 500), "white")
    out = g.prepare_ocr_image(img)
    assert out.size == (70, 20)  # 7% x 4% of the image


def test_compare_images(processor, tmp_path):
    a, b, c = (tmp_path / n for n in ("a.png", "b.png", "c.png"))
    Image.new("RGB", (20, 20), "black").save(a)
    Image.new("RGB", (20, 20), "black").save(b)
    Image.new("RGB", (20, 20), "white").save(c)
    assert processor.compare_images(str(a), str(b))
    assert not processor.compare_images(str(a), str(c))


def test_compare_images_missing_file_raises(processor, tmp_path):
    with pytest.raises(FileNotFoundError):
        processor.compare_images(str(tmp_path / "x.png"), str(tmp_path / "y.png"))


def _stub_ocr(processor, monkeypatch, numbers):
    results = iter(numbers)
    monkeypatch.setattr(processor, "capture_window", lambda wid, path: Image.new("RGB", (4, 4)).save(path) or True)
    monkeypatch.setattr(processor, "extract_number_from_image", lambda path: next(results))


def test_single_misread_does_not_stop(processor, monkeypatch):
    _stub_ocr(processor, monkeypatch, ["100", None, "120"])
    assert processor.capture_and_process(1, 1)
    assert processor.capture_and_process(1, 2)  # one failed read tolerated
    assert processor.capture_and_process(1, 3)
    assert processor.last_extracted_number == "120"


def test_repeated_decrease_stops(processor, monkeypatch):
    _stub_ocr(processor, monkeypatch, ["100", "50", "40"])
    assert processor.capture_and_process(1, 1)
    assert processor.capture_and_process(1, 2)
    assert not processor.capture_and_process(1, 3)


def test_capture_failure_stops(processor, monkeypatch):
    monkeypatch.setattr(processor, "capture_window", lambda wid, path: False)
    assert not processor.capture_and_process(1, 1)
