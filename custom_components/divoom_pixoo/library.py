"""Picture sets: folders of pictures already fitted to the display."""
import os
import re
from io import BytesIO
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests
from PIL import Image, UnidentifiedImageError

from .pixoo64._pixoo import fit_frames

NAME = re.compile(r'[a-z0-9_-]+')
MAX_BYTES = 20 * 1024 * 1024


def set_folder(root, set_name):
    if not NAME.fullmatch(set_name):
        raise ValueError(f"Set name '{set_name}' may only use a-z, 0-9, _ and -")
    return os.path.join(root, set_name)


def pictures(folder):
    try:
        return sorted(os.path.join(folder, name) for name in os.listdir(folder) if not name.startswith('.'))
    except OSError:
        return []


def library(root):
    """Every set and the picture file names in it."""
    try:
        names = sorted(name for name in os.listdir(root) if NAME.fullmatch(name) and os.path.isdir(os.path.join(root, name)))
    except OSError:
        names = []
    return {name: [os.path.basename(path) for path in pictures(os.path.join(root, name))] for name in names}


def find_picture(root, set_name, name):
    """The path of a picture given its file name, with or without the extension."""
    for path in pictures(set_folder(root, set_name)):
        file_name = os.path.basename(path)
        if name in (file_name, os.path.splitext(file_name)[0]):
            return path
    raise ValueError(f"No picture '{name}' in set '{set_name}'")


def remove_picture(root, set_name, name):
    os.remove(find_picture(root, set_name, name))


def move_picture(root, set_name, name, to_set):
    path = find_picture(root, set_name, name)
    target = set_folder(root, to_set)
    os.makedirs(target, exist_ok=True)
    os.replace(path, os.path.join(target, os.path.basename(path)))


def media_url(url):
    """Return the image URL behind a link; a Giphy page link becomes its GIF."""
    parts = urlparse(url)
    if parts.scheme not in ('http', 'https'):
        raise ValueError("Only http and https links are accepted")
    if parts.hostname in ('giphy.com', 'www.giphy.com') and parts.path.startswith('/gifs/'):
        # Page links end in the ID, with an optional "some-title-" before it.
        giphy_id = parts.path.rstrip('/').rsplit('/', 1)[-1].rsplit('-', 1)[-1]
        return f"https://media.giphy.com/media/{giphy_id}/giphy.gif"
    return url


class _PageImage(HTMLParser):
    """Find the picture a web page advertises for link previews."""
    image = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and not self.image and (attrs.get('property') or attrs.get('name')) in ('og:image', 'twitter:image'):
            self.image = attrs.get('content')


def _fetch(url, timeout):
    data = b''
    # Some picture sites refuse the default python-requests agent.
    with requests.get(media_url(url), timeout=timeout, stream=True, headers={'User-Agent': 'Mozilla/5.0'}) as response:
        response.raise_for_status()
        for chunk in response.iter_content(65536):
            data += chunk
            if len(data) > MAX_BYTES:
                raise ValueError(f"Picture is larger than {MAX_BYTES // 1024 // 1024} MB")
        return data, response.headers.get('Content-Type', '')


def download(url, timeout=10):
    """Fetch a picture; a link to a web page (Tenor, Imgur, ...) yields the page's preview picture."""
    data, kind = _fetch(url, timeout)
    if kind.startswith('text/html'):
        page = _PageImage()
        page.feed(data.decode('utf-8', 'replace'))
        if not page.image:
            raise ValueError("No picture found on that page")
        data, _ = _fetch(urljoin(url, page.image), timeout)
    return data


def fitted_png(data, size=64, bright=False, speed=1, fit='bars'):
    """Fit a picture to the display and return it as PNG bytes, animated if the source was."""
    try:
        image = Image.open(BytesIO(data))
    except UnidentifiedImageError:
        raise ValueError("The link is not a picture") from None
    frames, frame_time = fit_frames(image, size, bright=bright, fit=fit)
    images = [Image.frombytes('RGB', (size, size), frame) for frame in frames]
    png = BytesIO()
    images[0].save(png, format='PNG', save_all=True, append_images=images[1:], duration=round(frame_time / speed), loop=0)
    return png.getvalue()


def save_picture(data, folder, name, size=64, bright=False, speed=1, fit='bars'):
    """Store the fitted picture in a set."""
    if not NAME.fullmatch(name):
        raise ValueError(f"Picture name '{name}' may only use a-z, 0-9, _ and -")
    png = fitted_png(data, size, bright, speed, fit)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name + '.png')
    with open(path, 'wb') as file:
        file.write(png)
    return path
