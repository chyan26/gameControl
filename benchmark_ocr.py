"""Compares the speed of pytesseract and easyOCR on the rune counter region.

Usage: python benchmark_ocr.py [image_path]
"""
import os
import sys
import time

# Must be set before pytesseract is imported; keep any value already exported.
os.environ.setdefault("TESSDATA_PREFIX", "/opt/local/share/tessdata")

import easyocr
import pytesseract
from PIL import Image

from gameScript import parse_number, prepare_ocr_image

DEFAULT_IMAGE = "test_data/example.png"
CROPPED_PATH = "cropped_image.png"


def evaluate_ocr_speed(image_path):
    with Image.open(image_path) as img:
        cropped = prepare_ocr_image(img)
    cropped.save(CROPPED_PATH)  # Saved for debugging

    start = time.perf_counter()
    text = pytesseract.image_to_string(cropped, config='--oem 1 --psm 6 digits')
    tesseract_time = time.perf_counter() - start
    print(f"pytesseract: {parse_number([text])!r} in {tesseract_time:.3f}s")

    reader = easyocr.Reader(['en'], gpu=False)
    start = time.perf_counter()
    texts = reader.readtext(CROPPED_PATH, detail=0, allowlist="0123456789,.")
    easyocr_time = time.perf_counter() - start
    print(f"easyOCR:     {parse_number(texts)!r} in {easyocr_time:.3f}s")

    print(f"Faster OCR: {'pytesseract' if tesseract_time < easyocr_time else 'easyOCR'}")


if __name__ == "__main__":
    evaluate_ocr_speed(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_IMAGE)
