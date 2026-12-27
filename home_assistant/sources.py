"""Where an image comes from: a camera in Home Assistant or the rendered demo cabinet. Both return the bytes of one image."""
import io
import pathlib
import re
import urllib.request

from PIL import Image

DEMO = pathlib.Path(__file__).resolve().parent / "demo"
STATES = ("full", "empty", "wrong_day", "unclear")
# Only a picture that Home Assistant itself handed out for one camera or image entity, nothing else
PICTURE = re.compile(r"/api/(camera|image)_proxy/[a-z0-9_]+\.[a-z0-9_]+\?token=[0-9a-f]+")
MAX_BYTES, MAX_PIXELS = 20_000_000, 50_000_000


class Refused(ValueError):
    """The text is made for the outside. Of any other error only the type is reported."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def camera(url, picture):
    """Fetch the current picture. `picture` is the attribute entity_picture, its token changes every few minutes."""
    if not PICTURE.fullmatch(picture):
        raise Refused("image is not the entity_picture of a camera")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    with opener.open(url.rstrip("/") + picture, timeout=10) as answer:
        data = answer.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise Refused("image is too large")
    return data


def open_picture(data):
    """Only the usual formats of cameras, and nothing that unpacks to a huge image."""
    image = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"])
    if image.width * image.height > MAX_PIXELS:
        raise Refused("image is too large")
    return image


def demo(state, day, shot=1):
    """Rendered image of the demo cabinet, day 0 is Monday. Returns the bytes and the day.

    No compartment follows Sunday, so "wrong_day" shows Saturday instead.
    """
    if state not in STATES or str(shot) not in ("1", "2", "3"):
        raise Refused("unknown demo image")
    if state == "wrong_day" and day == 6:
        day = 5
    return (DEMO / f"{state}_{day + 1}_{shot}.jpg").read_bytes(), day
