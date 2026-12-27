import glob
import logging
import os
import re
import shutil
import tempfile
import time

from PIL import Image, ImageChops, ImageStat, ImageFilter, ImageEnhance

try:  # macOS-only window capture APIs
    import Quartz
    import Quartz.CoreGraphics as CG
    from CoreServices import kUTTypePNG
except ImportError:
    Quartz = CG = kUTTypePNG = None

# Logging (handlers are attached in setup_logging() so importing has no side effects)
LOG_FILE = "extracted_numbers.log"
logger = logging.getLogger("gameScript")
logger.setLevel(logging.INFO)


def setup_logging():
    formatter = logging.Formatter('%(asctime)s - %(message)s')
    file_handler = logging.FileHandler(LOG_FILE, mode='w')  # Overwrite on each start
    console_handler = logging.StreamHandler()
    for handler in (file_handler, console_handler):
        handler.setFormatter(formatter)
        logger.addHandler(handler)


# Configuration
CROP_BOX = (0.86, 0.86, 0.93, 0.90)  # left, top, right, bottom as image fractions
IMAGE_TOLERANCE = 10  # RMS difference above which the screen counts as changed
START_DELAY = 3  # seconds before the macro starts
OCR_RETRY_LIMIT = 2  # consecutive suspect OCR readings before the macro stops

_keyboard = None


def get_keyboard():
    """Lazily create the pynput keyboard controller."""
    global _keyboard
    if _keyboard is None:
        from pynput.keyboard import Controller
        _keyboard = Controller()
    return _keyboard


def press_key(key, duration: float) -> None:
    """
    Press and hold a key for a specified duration using a timing loop.
    """
    from pynput.keyboard import Key
    keyboard = get_keyboard()
    # Multi-character names such as "up" or "enter" map to pynput Key members
    if isinstance(key, str) and len(key) > 1:
        key = getattr(Key, key)
    key_name = key.name if isinstance(key, Key) else key.upper()
    logger.info(f"Pressing {key_name} for {duration} seconds...")
    start_time = time.perf_counter()
    keyboard.press(key)
    try:
        while time.perf_counter() - start_time < duration:
            time.sleep(0.01)  # Reduce CPU usage
    finally:
        keyboard.release(key)


def run_steps(steps: list, final_wait: float = 0.0) -> None:
    """
    Runs (key, hold_seconds, wait_after_seconds) steps in order.
    """
    for key, hold, wait in steps:
        press_key(key, hold)
        if wait:
            time.sleep(wait)
    if final_wait:
        logger.info(f"Waiting for {final_wait} seconds...")
        time.sleep(final_wait)


# Key sequences: (key, hold_seconds, wait_after_seconds)
GOBACK_STEPS = [
    ('t', 0.5, 0),
    ('c', 0.5, 0),
    ('up', 0.1, 0.2),
    ('up', 0.1, 0.2),
    ('up', 0.1, 0.2),
    ('up', 0.1, 0.2),
    ('enter', 0.5, 0.2),
    ('enter', 0.2, 0.2),
    ('enter', 0.2, 0),
]
RUN_STEPS = [
    ('w', 4.7, 0),
    ('a', 1.0, 0),
    ('w', 0.5, 0),
    ('1', 0.5, 4),
]
RESET_STEPS = [
    ('t', 0.5, 0),
    ('c', 0.5, 0),
    ('enter', 0.5, 0.2),
    ('enter', 0.2, 0.2),
    ('enter', 0.2, 0),
]
RELOAD_WAIT = 6  # seconds to wait for the game to reload


def goback_to_start():
    """
    Returns to the start position in the game.
    """
    run_steps(GOBACK_STEPS, RELOAD_WAIT)


def execute_sequence():
    """
    Runs to the farming spot and reloads the area.
    """
    run_steps(RUN_STEPS)
    run_steps(RESET_STEPS, RELOAD_WAIT)



def prepare_ocr_image(img: Image.Image) -> Image.Image:
    """
    Crops the rune counter region and enhances it for OCR.
    """
    img = img.convert("L")
    width, height = img.size
    box = (width * CROP_BOX[0], height * CROP_BOX[1],
           width * CROP_BOX[2], height * CROP_BOX[3])
    cropped = img.crop(box).filter(ImageFilter.SHARPEN)
    return ImageEnhance.Contrast(cropped).enhance(2.0)


def parse_number(texts) -> "str | None":
    """
    Returns the first number found in a list of OCR strings (thousand
    separators removed), or None.
    """
    for text in texts or []:
        digits = re.sub(r'[,.\s]', '', text)
        match = re.search(r'\d+', digits)
        if match:
            return match.group()
    return None


class ImageProcessor:
    def __init__(self):
        self.last_image_path = None
        self.last_extracted_number = None
        self.suspect_readings = 0  # consecutive failed or decreasing OCR readings
        self._reader = None
        self.work_dir = tempfile.mkdtemp(prefix="gamecontrol_")

    def cleanup(self):
        """Removes all temporary screenshots."""
        shutil.rmtree(self.work_dir, ignore_errors=True)

    def get_reader(self):
        """Creates the (slow to initialise) easyOCR reader once and reuses it."""
        if self._reader is None:
            import easyocr
            self._reader = easyocr.Reader(['en'], gpu=False)
        return self._reader

    def get_chiaki_window_id(self):
        """
        Retrieves the Chiaki window ID, or None if it is not on screen.
        """
        if CG is None:
            raise RuntimeError("Window capture requires macOS (pyobjc Quartz).")
        window_list = CG.CGWindowListCopyWindowInfo(CG.kCGWindowListOptionOnScreenOnly, CG.kCGNullWindowID)
        for window in window_list:
            owner = window.get('kCGWindowOwnerName', '')
            name = window.get('kCGWindowName', '')
            if 'chiaki' in owner.lower() or 'chiaki' in name.lower():
                return window['kCGWindowNumber']
        return None

    def capture_window(self, window_id: int, filename: str) -> bool:
        """
        Captures the window image and saves it to the specified filename.
        Returns True on success.
        """
        image = CG.CGWindowListCreateImage(
            CG.CGRectNull,
            CG.kCGWindowListOptionIncludingWindow,
            window_id,
            CG.kCGWindowImageDefault)
        if image is None:
            logger.error("Failed to capture window.")
            return False
        dest = Quartz.CGImageDestinationCreateWithURL(
            Quartz.CFURLCreateWithFileSystemPath(None, filename, Quartz.kCFURLPOSIXPathStyle, False),
            kUTTypePNG, 1, None)
        Quartz.CGImageDestinationAddImage(dest, image, None)
        if not Quartz.CGImageDestinationFinalize(dest):
            logger.error("Failed to write screenshot.")
            return False
        logger.info(f"Screenshot saved to {filename}")
        return True

    def extract_number_from_image(self, image_path: str) -> "str | None":
        """
        Extracts a number from the lower-right corner of the given image using OCR.
        Returns the number as a string, or None if nothing could be read.
        """
        with Image.open(image_path) as img:
            cropped_img = prepare_ocr_image(img)
        cropped_img.save(os.path.join(self.work_dir, "cropped_image.png"))  # Kept for debugging OCR problems

        texts = self.get_reader().readtext(
            os.path.join(self.work_dir, "cropped_image.png"), detail=0, allowlist="0123456789,.")
        number = parse_number(texts)
        if number:
            logger.info(f"Extracted number: {number}")
        else:
            logger.info("No number found.")
        return number

    def compare_images(self, img1_path: str, img2_path: str, tolerance: float = IMAGE_TOLERANCE) -> bool:
        """
        Compares two images and returns True if they are similar within the given tolerance.
        Raises FileNotFoundError if either image is missing.
        """
        with Image.open(img1_path) as a, Image.open(img2_path) as b:
            diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
        stat = ImageStat.Stat(diff)
        rms = sum([v**2 for v in stat.mean]) ** 0.5
        logger.info(f"RMS difference: {rms}")
        return rms < tolerance  # True if images are similar enough

    def delete_old_images(self, current_image_path):
        """
        Deletes old screenshots except the last and current ones.
        """
        keep = {self.last_image_path, current_image_path}
        for f in glob.glob(os.path.join(self.work_dir, "chiaki_capture_*.png")):
            if f not in keep:
                os.remove(f)
                logger.info(f"Deleted old screenshot: {f}")

    def capture_and_process(self, window_id: int, sequence_count: int) -> bool:
        """
        Captures the window image, extracts the number, compares images, and checks conditions.
        Returns True if the sequence should continue, False otherwise.
        """
        current_image_path = os.path.join(self.work_dir, f"chiaki_capture_{sequence_count}.png")
        if not self.capture_window(window_id, current_image_path):
            logger.info("Sequence stopped because the screen could not be captured.")
            return False

        # Compare images
        if self.last_image_path and not self.compare_images(self.last_image_path, current_image_path, tolerance=IMAGE_TOLERANCE):
            logger.info("Window image changed! Going back to start and resetting sequence.")
            goback_to_start()
            self.last_image_path = None  # Update the last image path
            return True  # Restart the sequence

        # Extract number from the captured image
        extracted_number = self.extract_number_from_image(current_image_path)
        if extracted_number is None:
            reason = "failure to extract a number"
        elif self.last_extracted_number is not None and int(extracted_number) < int(self.last_extracted_number):
            reason = f"reduced number: {extracted_number} < {self.last_extracted_number}"
        else:
            reason = None
            self.last_extracted_number = extracted_number

        # A single misread should not abort a long farming run
        if reason:
            self.suspect_readings += 1
            logger.info(f"Suspect reading {self.suspect_readings}/{OCR_RETRY_LIMIT}: {reason}")
            if self.suspect_readings >= OCR_RETRY_LIMIT:
                logger.info(f"Sequence stopped due to {reason}")
                return False  # Stop the sequence
        else:
            self.suspect_readings = 0

        self.delete_old_images(current_image_path)

        self.last_image_path = current_image_path  # Update the last image path
        return True  # Continue the sequence


def main():
    setup_logging()
    image_processor = ImageProcessor()
    # Fail early (before any key is pressed) if the window can't be found
    if image_processor.get_chiaki_window_id() is None:
        logger.error("Chiaki-ng window not found. Start Chiaki-ng and make it visible first.")
        image_processor.cleanup()
        return

    logger.info(f"Starting in {START_DELAY} seconds...")
    time.sleep(START_DELAY)

    sequence_count = 0
    try:
        while True:
            sequence_count += 1
            if sequence_count > 1:
                # Never send keys blindly if the game window disappeared
                window_id = image_processor.get_chiaki_window_id()
                if window_id is None:
                    logger.error("Chiaki-ng window not found. Stopping.")
                    break
                if not image_processor.capture_and_process(window_id, sequence_count):
                    break  # Stop the sequence if conditions are met
            logger.info(f"Executing sequence {sequence_count}...")
            execute_sequence()
    except KeyboardInterrupt:
        logger.info("Script interrupted by user. Exiting...")
    finally:
        image_processor.cleanup()

    logger.info("Done!")


if __name__ == "__main__":
    main()
