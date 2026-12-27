# gameControl

A specialized keyboard macro for rune farming in Elden Ring.

## Overview

This project automates repetitive tasks in Elden Ring to optimize rune farming. It uses Python to simulate keyboard inputs, capture screenshots of the Chiaki-ng window, and perform OCR (Optical Character Recognition) to monitor the rune count and reset the sequence when necessary.

## Features

- Automated keyboard macros for rune farming (key sequences are defined as data in `gameScript.py`).
- Image comparison to detect changes in the game state.
- OCR-based number extraction (easyOCR) to track rune counts, tolerant of occasional misreads.
- Sequence reset logic for efficient farming.
- Stops safely if the Chiaki-ng window disappears or cannot be captured.

## Requirements

- macOS (window capture uses Quartz) and Python 3.8 or higher
- Python libraries listed in `requirements.txt`
- Chiaki-ng streaming the game (see `chiaki-ng-setting.ini`, `control.png`, `keyMapping.png`)

## Installation

```bash
git clone https://github.com/chyan26/gameControl.git
cd gameControl
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

For development (tests and the OCR benchmark) also run `pip install -r requirements-dev.txt`. The benchmark additionally needs Tesseract OCR installed; set `TESSDATA_PREFIX` if your tessdata is not in `/opt/local/share/tessdata`.

## Usage

1. Grant your terminal **Accessibility** (keyboard control) and **Screen Recording** permissions in System Settings → Privacy & Security.
2. Start Chiaki-ng and make sure its window is visible on screen.
3. Run `python gameScript.py`. The macro starts after a short delay; click the Chiaki-ng window so it has keyboard focus.
4. Press `Ctrl+C` to stop. Progress is written to `extracted_numbers.log`.

Tunable values (crop region, image tolerance, OCR retry limit, key timings) are constants near the top of `gameScript.py`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Notes

This macro is designed specifically for rune farming and may not work for other tasks in Elden Ring.
Ensure the game window is visible and accessible for the macro to function correctly.

## Disclaimer

This project is intended for educational purposes only. Use at your own risk.
