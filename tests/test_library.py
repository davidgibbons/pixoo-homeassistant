import os
import tempfile
import unittest

import requests_mock
from PIL import Image

from custom_components.divoom_pixoo.library import download, find_picture, library, media_url, move_picture, pictures, remove_picture, save_picture, set_folder
from custom_components.divoom_pixoo.pixoo64._pixoo import fit_frames
from tests.test_picture import animation


def gif_bytes(frame_count):
    return animation(frame_count, size=(128, 128), duration=80).fp.getvalue()


class TestLibrary(unittest.TestCase):
    def test_animation_survives_a_round_trip_through_a_set(self):
        with tempfile.TemporaryDirectory() as root:
            path = save_picture(gif_bytes(5), set_folder(root, 'default'), 'spin', speed=0.5)

            self.assertEqual([path], pictures(os.path.join(root, 'default')))
            stored = Image.open(path)
            self.assertEqual((64, 64), stored.size)
            frames, frame_time = fit_frames(stored)
            self.assertEqual(5, len(frames))
            self.assertEqual(160, frame_time)

    def test_still_is_stored_as_one_frame(self):
        with tempfile.TemporaryDirectory() as root:
            data = gif_bytes(1)
            frames, _ = fit_frames(Image.open(save_picture(data, root, 'still')))
            self.assertEqual(1, len(frames))

    def test_names_cannot_leave_the_library(self):
        for name in ['../etc', 'a/b', '', 'Caps', 'dot.png']:
            with self.assertRaises(ValueError):
                set_folder('/config/pixoo', name)
            with self.assertRaises(ValueError):
                save_picture(gif_bytes(1), '/nonexistent', name)

    def test_non_image_is_rejected(self):
        with tempfile.TemporaryDirectory() as root, self.assertRaises(ValueError):
            save_picture(b'<html>not a picture</html>', root, 'page')
        self.assertEqual([], pictures('/nonexistent'))

    def test_pictures_can_be_listed_moved_and_removed(self):
        with tempfile.TemporaryDirectory() as root:
            save_picture(gif_bytes(1), set_folder(root, 'default'), 'cat')
            self.assertEqual({'default': ['cat.png']}, library(root))

            move_picture(root, 'default', 'cat', 'winter')
            self.assertEqual({'default': [], 'winter': ['cat.png']}, library(root))

            remove_picture(root, 'winter', 'cat.png')
            self.assertEqual([], library(root)['winter'])

    def test_only_listed_pictures_can_be_reached(self):
        with tempfile.TemporaryDirectory() as root:
            save_picture(gif_bytes(1), set_folder(root, 'default'), 'cat')
            for name in ['../default/cat', 'dog', '']:
                with self.assertRaises(ValueError):
                    find_picture(root, 'default', name)
            with self.assertRaises(ValueError):
                move_picture(root, 'default', 'cat', '../elsewhere')

    def test_giphy_page_link_becomes_its_gif(self):
        expected = 'https://media.giphy.com/media/Y757pHMPQ5pFd0p8Jw/giphy.gif'
        self.assertEqual(expected, media_url('https://giphy.com/gifs/Y757pHMPQ5pFd0p8Jw'))
        self.assertEqual(expected, media_url('https://giphy.com/gifs/some-title-Y757pHMPQ5pFd0p8Jw'))
        self.assertEqual('https://example.com/a.gif', media_url('https://example.com/a.gif'))

    @requests_mock.Mocker()
    def test_page_link_yields_its_preview_picture(self, m):
        page = '<html><head><meta content="/m/cat.gif" property="og:image"></head></html>'
        m.get('https://tenor.example/view/cat-123', text=page, headers={'Content-Type': 'text/html; charset=utf-8'})
        m.get('https://tenor.example/m/cat.gif', content=b'GIF-bytes', headers={'Content-Type': 'image/gif'})
        self.assertEqual(b'GIF-bytes', download('https://tenor.example/view/cat-123'))
        m.get('https://tenor.example/empty', text='<html></html>', headers={'Content-Type': 'text/html'})
        with self.assertRaises(ValueError):
            download('https://tenor.example/empty')
        m.get('https://tenor.example/evil', text='<meta property="og:image" content="file:///etc/passwd">', headers={'Content-Type': 'text/html'})
        with self.assertRaises(ValueError):
            download('https://tenor.example/evil')

    def test_only_web_links_are_fetched(self):
        for url in ['file:///etc/passwd', 'ftp://example.com/a.gif', '/config/secrets.yaml']:
            with self.assertRaises(ValueError):
                download(url)

    @requests_mock.Mocker()
    def test_oversized_download_is_rejected(self, m):
        m.get('https://example.com/ok.gif', content=b'abc')
        m.get('https://example.com/big.gif', content=b'x' * (20 * 1024 * 1024 + 1))

        self.assertEqual(b'abc', download('https://example.com/ok.gif'))
        with self.assertRaises(ValueError):
            download('https://example.com/big.gif')
