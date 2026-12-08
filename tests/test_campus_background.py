"""Real image output and user controls; only wall-clock waiting is virtual."""
from pathlib import Path
import importlib
import sys
import tempfile
import unittest
import zlib

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'outputs'))


class ManualLoop:
    def __init__(self):
        self.now, self.serial, self.pending = 0.0, 0, {}

    def after(self, ms, action):
        self.serial += 1
        self.pending[self.serial] = (self.now + ms / 1000, action)
        return self.serial

    def after_cancel(self, token):
        self.pending.pop(token, None)

    def advance(self, seconds):
        end = self.now + seconds
        while self.pending:
            token, (when, action) = min(self.pending.items(), key=lambda item: item[1][0])
            if when > end + 1e-9:
                break
            self.pending.pop(token)
            self.now = when
            action()
        self.now = end


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('campus_background'),
                             'The rotating background has not been implemented')
        self.mod = importlib.import_module('campus_background')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        Image.new('RGB', (120, 80), (240, 0, 0)).save(self.folder / '01.png')
        Image.new('RGB', (80, 120), (0, 0, 240)).save(self.folder / '02.png')
        self.loop, self.frames = ManualLoop(), []

    def create(self):
        self.show = self.mod.BackgroundSlideshow(self.loop, self.folder,
                lambda frame: self.frames.append(frame.copy()), clock=lambda: self.loop.now)
        self.show.resize(60, 40)
        self.addCleanup(self.show.close)
        return self.show

    def pixel(self):
        return self.frames[-1].getpixel((30, 20))

    def test_default_wait_and_crossfade_do_not_flash_white_or_black(self):
        self.create()
        self.loop.advance(14.9)
        self.assertEqual(self.pixel(), (240, 0, 0))
        self.loop.advance(1.1)
        red, green, blue = self.pixel()
        self.assertTrue(90 < red < 150 and 90 < blue < 150)
        self.assertEqual(green, 0)
        self.assertTrue(238 <= red + blue <= 240)
        self.loop.advance(1.1)
        self.assertEqual(self.pixel(), (0, 0, 240))
        self.loop.advance(12.8)
        self.assertEqual(self.pixel(), (0, 0, 240))
        self.loop.advance(2.3)
        self.assertEqual(self.pixel(), (240, 0, 0))

    def test_pause_freezes_an_in_progress_transition_and_resume_continues(self):
        self.create()
        self.loop.advance(15.7)
        self.show.pause()
        before = self.frames[-1].tobytes()
        count = len(self.frames)
        self.loop.advance(200)
        self.assertEqual(len(self.frames), count)
        self.assertEqual(self.frames[-1].tobytes(), before)
        self.show.resume()
        self.loop.advance(1.5)
        self.assertEqual(self.pixel(), (0, 0, 240))

    def test_manual_switch_and_reverse_work_while_paused(self):
        self.create().pause()
        self.show.next()
        self.assertEqual(self.pixel(), (0, 0, 240))
        self.show.previous()
        self.assertEqual(self.pixel(), (240, 0, 0))

    def test_switching_during_fade_continues_from_visible_picture(self):
        self.create()
        self.show.next()
        self.loop.advance(.8)
        before = self.pixel()
        self.show.previous()
        self.assertEqual(self.pixel(), before, 'Changing direction must not snap to an unseen picture')
        self.loop.advance(2.1)
        self.assertEqual(self.pixel(), (240, 0, 0))

    def test_resize_reuses_loaded_picture_when_file_is_temporarily_unavailable(self):
        self.create()
        # Dragging a window should use its decoded picture, not repeatedly read disk.
        (self.folder / '01.png').unlink()
        self.show.resize(90, 60)
        self.assertEqual(self.frames[-1].getpixel((45, 30)), (240, 0, 0))

    def test_resize_round_trip_does_not_crop_a_reversed_fade_permanently(self):
        picture = Image.new('RGB', (120, 80))
        picture.putdata([(x * 2, y * 3, 50) for y in range(80) for x in range(120)])
        picture.save(self.folder / '01.png')
        self.create().resize(240, 160)
        self.show.next()
        self.loop.advance(.8)
        self.show.previous()
        self.show.pause()
        self.show.resize(240, 160)
        before = self.frames[-1].tobytes()
        self.show.resize(80, 160)
        self.show.resize(240, 160)
        self.assertEqual(self.frames[-1].tobytes(), before,
                         'Restoring window size must restore the same paused picture')

    def test_resize_preserves_transition_without_stretching(self):
        # A centered square remains square under cover scaling.
        picture = Image.new('RGB', (120, 80), 'black')
        from PIL import ImageDraw
        ImageDraw.Draw(picture).rectangle((40, 20, 79, 59), fill='white')
        picture.save(self.folder / '01.png')
        self.create()
        bbox = self.frames[-1].point(lambda p: 255 if p > 127 else 0).getbbox()
        self.assertEqual(bbox[2] - bbox[0], bbox[3] - bbox[1])
        self.loop.advance(16)
        self.show.resize(90, 60)
        self.assertEqual(self.frames[-1].size, (90, 60))
        self.loop.advance(1.2)
        self.assertEqual(self.frames[-1].getpixel((45, 30)), (0, 0, 240))

    def test_bad_image_is_skipped_and_single_valid_picture_stays_usable(self):
        (self.folder / '02.png').write_bytes(b'broken image')
        self.create()
        self.loop.advance(70)
        self.assertEqual(self.pixel(), (240, 0, 0))
        self.show.next()
        self.loop.advance(3)
        self.assertEqual(self.pixel(), (240, 0, 0))

    def test_png_decode_error_is_skipped_without_stopping_rotation(self):
        path = self.folder / '02.png'
        data = path.read_bytes()
        # A zTXt chunk after IDAT opens successfully, but its invalid compression
        # method fails during pixel decoding. Keep the CRC and other chunks valid.
        payload = b'comment\x00\x01invalid'
        chunk = b'zTXt' + payload
        damaged = (len(payload).to_bytes(4, 'big') + chunk
                   + zlib.crc32(chunk).to_bytes(4, 'big'))
        path.write_bytes(data[:-12] + damaged + data[-12:])
        with Image.open(path) as opened:
            self.assertEqual(opened.size, (80, 120))
            with self.assertRaises(SyntaxError):
                opened.load()
        Image.new('RGB', (120, 80), (0, 255, 0)).save(self.folder / '03.png')
        self.create()
        try:
            self.loop.advance(17.1)
        except SyntaxError as exc:
            self.fail(f'A damaged PNG stopped rotation: {exc}')
        self.assertEqual(self.pixel(), (0, 255, 0))
        self.loop.advance(15)
        self.assertEqual(self.pixel(), (240, 0, 0))

    def test_empty_folder_returns_a_readable_light_background(self):
        for path in self.folder.iterdir():
            path.unlink()
        self.create()
        self.assertTrue(all(c >= 240 for c in self.pixel()))
        self.show.next()
        self.loop.advance(60)
        self.assertTrue(all(c >= 240 for c in self.pixel()))

    def test_all_nine_pictures_rotate_and_wrap(self):
        for path in self.folder.iterdir():
            path.unlink()
        for number in range(9):
            Image.new('RGB', (10, 10), (number * 20, 10, 200)).save(self.folder / f'{number}.png')
        self.create()
        self.assertEqual(self.pixel()[0], 0)
        for number in range(1, 10):
            self.loop.advance(17.1 if number == 1 else 15)
            self.assertEqual(self.pixel()[0], (number % 9) * 20)

    def test_changing_interval_and_close_cancel_future_frames(self):
        self.create()
        self.show.set_interval(5)
        self.loop.advance(7.1)
        self.assertEqual(self.pixel(), (0, 0, 240))
        for value in (0, -5, float('nan'), float('inf'), 'abc'):
            with self.assertRaises(ValueError):
                self.show.set_interval(value)
        self.show.close()
        count = len(self.frames)
        self.loop.advance(200)
        self.show.next()
        self.show.resume()
        self.assertEqual(len(self.frames), count)


if __name__ == '__main__':
    unittest.main()
