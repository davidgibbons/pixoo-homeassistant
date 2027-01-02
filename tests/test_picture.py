import io
import unittest

import requests_mock
from PIL import Image

from custom_components.divoom_pixoo.pixoo64._pixoo import MAX_FRAMES, Pixoo, fit_frames
from tests import IP_ADDRESS


def animation(frame_count, size=(64, 64), duration=50):
    frames = [Image.new('RGB', size, (i % 256, 0, 0)) for i in range(frame_count)]
    data = io.BytesIO()
    frames[0].save(data, format='GIF', save_all=True, append_images=frames[1:], duration=duration)
    data.seek(0)
    return Image.open(data)


class TestFitFrames(unittest.TestCase):
    def test_still_is_padded_with_black_bars(self):
        frames, speed = fit_frames(Image.new('RGB', (200, 100), (255, 255, 255)))

        self.assertEqual(1, len(frames))
        self.assertEqual(64 * 64 * 3, len(frames[0]))
        fitted = Image.frombytes('RGB', (64, 64), frames[0])
        self.assertEqual((0, 0, 0), fitted.getpixel((32, 0)))
        self.assertEqual((255, 255, 255), fitted.getpixel((32, 32)))

    def test_bright_keeps_a_thin_line_brighter(self):
        image = Image.new('RGB', (480, 480))
        image.paste((255, 0, 0), (0, 240, 480, 242))

        plain = Image.frombytes('RGB', (64, 64), fit_frames(image)[0][0])
        bright = Image.frombytes('RGB', (64, 64), fit_frames(image, bright=True)[0][0])

        self.assertGreater(bright.getpixel((32, 32))[0], plain.getpixel((32, 32))[0])
        self.assertEqual((0, 0, 0), bright.getpixel((32, 10)))

    def test_fill_crops_and_trim_cuts_the_empty_border(self):
        image = Image.new('RGB', (400, 200))
        image.paste((255, 255, 255), (150, 50, 250, 150))
        corner = lambda fit: Image.frombytes('RGB', (64, 64), fit_frames(image, fit=fit)[0][0]).getpixel((2, 2))

        self.assertEqual((0, 0, 0), corner('bars'))
        self.assertEqual((0, 0, 0), corner('fill'))
        self.assertEqual((255, 255, 255), corner('trim'))
        wide = Image.new('RGB', (400, 200), (255, 255, 255))
        self.assertEqual((0, 0, 0), Image.frombytes('RGB', (64, 64), fit_frames(wide)[0][0]).getpixel((32, 2)))
        self.assertEqual((255, 255, 255), Image.frombytes('RGB', (64, 64), fit_frames(wide, fit='fill')[0][0]).getpixel((32, 2)))
        with self.assertRaises(ValueError):
            fit_frames(image, fit='stretch')

    def test_transparency_becomes_black(self):
        frames, _ = fit_frames(Image.new('RGBA', (64, 64), (255, 0, 0, 0)))

        self.assertEqual((0, 0, 0), Image.frombytes('RGB', (64, 64), frames[0]).getpixel((5, 5)))

    def test_short_animation_keeps_frames_and_speed(self):
        frames, speed = fit_frames(animation(10, duration=50))

        self.assertEqual(10, len(frames))
        self.assertEqual(50, speed)

    def test_long_animation_is_thinned_and_keeps_its_length(self):
        frames, speed = fit_frames(animation(MAX_FRAMES * 2, duration=50))

        self.assertEqual(MAX_FRAMES, len(frames))
        self.assertEqual(100, speed)


@requests_mock.Mocker()
class TestPushFrames(unittest.TestCase):
    def test_sends_every_frame_as_one_animation(self, m):
        m.post(f"http://{IP_ADDRESS}/post", json={"error_code": 0, "PicId": 0})
        pixoo = Pixoo(IP_ADDRESS)
        frames, speed = fit_frames(animation(3, duration=80))

        pixoo.push_frames(frames, speed)

        sent = [r.json() for r in m.request_history if r.json()['Command'] == 'Draw/SendHttpGif']
        self.assertEqual([0, 1, 2], [r['PicOffset'] for r in sent])
        self.assertEqual({3}, {r['PicNum'] for r in sent})
        self.assertEqual({80}, {r['PicSpeed'] for r in sent})
        self.assertEqual(1, len({r['PicID'] for r in sent}))


if __name__ == '__main__':
    unittest.main()
