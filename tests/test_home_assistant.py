"""Tests the Home Assistant app without Home Assistant and without a broker. A small web server plays the camera.

    python -m unittest discover tests
"""
import base64
import contextlib
import http.client
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "home_assistant"
sys.path.insert(0, str(APP))

import benchmark  # noqa: E402
import image_store  # noqa: E402
import service  # noqa: E402
import sources  # noqa: E402
import web  # noqa: E402

PICTURE = "/api/camera_proxy/camera.cabinet?token=0123456789abcdef"
IMAGE = ROOT / "examples" / "cabinet" / "wrong_day_taken.jpg"


class Client:
    """Stands in for the MQTT client and remembers what was sent."""

    def __init__(self):
        self.sent = []

    def publish(self, topic, payload, qos=0, retain=False):
        assert not retain
        self.sent.append((topic, payload))

    def last(self, topic):
        return next(json.loads(p) for t, p in reversed(self.sent) if t == topic)


class Message:
    retain = False

    def __init__(self, text, topic="pilltracker/check"):
        self.payload, self.topic = text.encode(), topic


class Camera(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        self.send_response(302 if "moved" in path else 200 if "cabinet" in path or "broken" in path else 404)
        if "moved" in path:
            self.send_header("Location", PICTURE)
        self.end_headers()
        if "cabinet" in path:
            self.wfile.write(IMAGE.read_bytes())
        elif "broken" in path:
            self.wfile.write(b"\xff\xd8 broken")

    def log_message(self, *args):
        pass


OPENED = None


def watch(event, args):
    if event == "open" and OPENED is not None:
        OPENED.append(args[0])


sys.addaudithook(watch)


@contextlib.contextmanager
def opened():
    """Collects every file that any part of this process opens."""
    global OPENED
    OPENED = files = []
    try:
        yield files
    finally:
        OPENED = None


def bad_regions(good, path):
    corners = good["spot1"]

    def spot1(value):
        return {**good, "spot1": value}

    return [path, "/etc/hosts", "regions.json", "", None, [], [good], 3, True, {}, {k: v for k, v in good.items() if k != "compartment7"}, {**good, "other": corners},
            spot1(path), spot1(None), spot1(corners[:3]), spot1(corners * 2), spot1([[0, 0, 0]] * 4), spot1(["ab"] * 4), spot1([["0", "0"]] * 4), spot1([[True, True]] * 4),
            spot1([[float("nan"), 0]] * 4), spot1([[float("inf"), 0]] * 4), spot1([[10**400, 0]] * 4), {"organizer": path}, {**good, "organizer": [[float("nan"), 0]] * 4}]


class App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Camera)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.options = {"home_assistant_url": f"http://127.0.0.1:{cls.server.server_port}",
                       "regions": (ROOT / "examples" / "cabinet" / "regions.json").read_text(encoding="utf-8")}
        cls.service = service.Service(Client(), cls.options)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, text, phase="after", app=None):
        app = app or self.service
        app.handle(time.monotonic(), service.parse_request(text))
        self.assertEqual(image_store.count(), 0)
        return app.client.last(f"pilltracker/{phase}")

    def test_demo_images_are_never_judged_wrongly(self):
        unclear = 0
        for day in range(1, 8):
            for state in sources.STATES:
                for shot in (1, 2, 3):
                    status = self.ask(f"state={state};day={day};shot={shot}")["status"]
                    with self.subTest(day=day, state=state, shot=shot):
                        self.assertIn(status, (state, "unclear"))
                    unclear += status != state
        self.assertLessEqual(unclear, 2)

    def test_camera(self):
        answer = self.ask(f"job=7;day=wed;image={PICTURE}")
        self.assertEqual((answer["status"], answer["day"], answer["job"], answer["source"]), ("wrong_day", "thu", "7", "camera"))
        self.assertNotIn("0123456789abcdef", str(self.service.client.sent))

    def test_no_usable_image_is_unclear(self):
        for picture in ("/api/camera_proxy/camera.gone?token=ab", "/api/camera_proxy/camera.broken?token=ab", "/api/camera_proxy/camera.moved?token=ab",
                        "/api/states", "http://example.org/a.jpg", "@example.org/api/camera_proxy/camera.cabinet?token=ab", "None", ""):
            with self.subTest(picture=picture), self.assertLogs("pilltracker", "ERROR"):
                answer = self.ask(f"image={picture}")
                self.assertEqual(answer["status"], "unclear")
                self.assertTrue(answer["error"])
        for text in ("state=lost", "state=full;day=0", "state=full;shot=9", "job=1"):
            with self.subTest(text=text), self.assertLogs("pilltracker", "ERROR"):
                self.assertEqual(self.ask(text)["status"], "unclear")

    def test_setting_regions_never_opens_a_file(self):
        good = json.loads(self.options["regions"])
        for value in bad_regions(good, str(ROOT / "examples" / "cabinet" / "regions.json")):
            with self.subTest(str(value)[:60]), opened() as files:
                with self.assertRaises(ValueError):
                    service.check_regions(json.loads(json.dumps(value)))
            self.assertEqual(files, [])
            if value:
                with self.assertRaises(ValueError):
                    service.Service(Client(), {"regions": json.dumps(value)})

    def test_requests_over_mqtt_never_open_a_file(self):
        path = str(IMAGE)
        self.ask("state=full")
        for text in (f"image={path}", f"image=file://{path}", "image=/api/camera_proxy/../../etc/hosts?token=ab", f"state={path}", "state=../demo/full", "state=full;shot=1/../1", f"state=full;day={path}", f"regions={path};state=lost"):
            with self.subTest(text), self.assertLogs("pilltracker", "ERROR"), opened() as files:
                answer = self.ask(text)
            self.assertEqual((answer["status"], files), ("unclear", []))
            self.assertNotIn(path, json.dumps(answer))

    def test_huge_or_unusual_picture_is_unclear(self):
        huge = io.BytesIO()
        Image.new("1", (12000, 12000)).save(huge, "PNG")
        eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n"
        for data in (huge.getvalue(), eps):
            with unittest.mock.patch.object(sources, "camera", return_value=data), self.assertLogs("pilltracker", "ERROR"):
                self.assertEqual(self.ask(f"image={PICTURE}")["status"], "unclear")

    def test_camera_needs_regions(self):
        with self.assertLogs("pilltracker", "ERROR"):
            self.assertIn("regions", self.ask(f"image={PICTURE}", app=service.Service(Client(), {"regions": ""}))["error"])

    def test_before_and_after(self):
        count = sum(t == "pilltracker/after" for t, _ in self.service.client.sent)
        self.ask("phase=before;opening=1;state=full;day=3", "before")
        self.assertEqual(sum(t == "pilltracker/after" for t, _ in self.service.client.sent), count)
        self.assertEqual(self.ask("opening=1;state=empty;day=3")["taken_out"], ["wed"])
        self.assertIsNone(self.ask("opening=2;state=empty;day=3")["taken_out"])

    def test_image_is_deleted_and_counted(self):
        self.ask("state=full")
        images = self.service.client.last("pilltracker/images")
        self.assertEqual(images["stored"], 0)
        self.assertTrue(images["deleted"])
        image = image_store.CameraImage(b"123")
        self.assertEqual(image_store.count(), 1)
        image.delete()
        self.assertEqual(image_store.count(), 0)

    def test_nonsense_is_ignored(self):
        for text in ("", "nonsense", "phase=later;state=full", "{", "[1]", "{\"state\": "):
            before = self.service.requests.qsize()
            if text:
                with self.subTest(text=text), self.assertLogs("pilltracker", "WARNING"):
                    self.service.message(None, None, Message(text))
                    self.assertEqual(self.service.requests.qsize(), before)
        self.service.message(None, None, Message('{"state": "full", "day": 3}'))
        self.assertEqual(self.service.requests.get_nowait()[1], {"state": "full", "day": "3", "phase": "after"})

    def test_benchmark(self):
        states = []
        counts = benchmark.run(self.service.benchmark_tracker, states.append, pace=0)
        self.assertEqual(counts["false_empty"] + counts["false_full"] + counts["container_wrong"], 0)
        self.assertGreater(counts["correct"], 1050)
        self.assertEqual((states[0]["progress"], states[-1]["progress"], states[-1]["state"]), (0, 100, "finished"))
        self.assertEqual((states[-1]["images"], states[-1]["regions"], counts["correct"] + counts["unclear"]), (120, 1200, 1200))

    def test_showing_images_does_not_change_the_benchmark(self):
        class Slow:  # stands for the time the network needs
            def detect(_, image, regions):
                time.sleep(0.005)
                return self.service.benchmark_tracker.detect(image, regions)

        shown, states = [], []

        def show(number, data, regions, truth):
            region = truth["show"]
            result = self.service.explainer.explain(io.BytesIO(data), regions, region)
            shown.append((number, region))
            self.assertEqual(result["regions"], self.service.tracker.detect(io.BytesIO(data), regions)["regions"])
            time.sleep(0.3)  # however long showing takes

        plain = benchmark.run(self.service.benchmark_tracker, lambda state: None, pace=0)
        self.assertEqual(benchmark.run(Slow(), states.append, pace=0, show=show), plain)
        self.assertEqual([n for n, _ in shown], list(range(1, 120, 12)))
        self.assertEqual(sorted(region for _, region in shown), sorted([*service.COMPARTMENTS, "spot1", "spot2", "spot3"]))
        self.assertEqual(sorted(x["file"] for x in benchmark.LABELS), sorted(p.name for p in (APP / "benchmark").glob("*.jpg")))
        self.assertLess(states[-1]["ms_per_image"], 150)  # the 300 ms do not count

    def test_request_during_the_benchmark_is_answered_as_usual(self):
        app = service.Service(Client(), self.options)
        worker = threading.Thread(target=app.work, daemon=True)
        worker.start()
        app.start_benchmark()
        until = time.monotonic() + 60
        while app.benchmark_state["images"] < 20 and time.monotonic() < until:
            time.sleep(0.02)
        for text in ("phase=before;state=full;day=3;opening=7", "phase=after;state=empty;day=3;opening=7"):
            app.message(None, None, Message(text))
        while not any(t == "pilltracker/after" for t, _ in app.client.sent) and time.monotonic() < until:
            time.sleep(0.02)
        self.assertEqual(app.benchmark_state["state"], "running")
        answer = app.client.last("pilltracker/after")
        self.assertEqual((answer["status"], answer["day"], answer["taken_out"]), ("empty", "wed", ["wed"]))
        self.assertLess(answer["ms"], 5000)
        while app.benchmark_state["state"] == "running" and time.monotonic() < until:
            time.sleep(0.05)
        app.stop.set()
        worker.join(5)
        end = app.client.last("pilltracker/benchmark")
        self.assertEqual((end["state"], end["regions"], end["false_empty"] + end["false_full"] + end["container_wrong"]), ("finished", 1200, 0))
        self.assertFalse([p for t, p in app.client.sent if t == "pilltracker/benchmark" and '"image"' in p])  # the images stay on the page

class Page(unittest.TestCase):
    """The page of the app, asked over HTTP."""

    @classmethod
    def setUpClass(cls):
        web.GATE = "127.0.0.1"
        cls.service = service.Service(Client())
        cls.server = web.server(cls.service, "1", 0)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def tearDown(self):
        web.GATE = "127.0.0.1"

    def ask(self, path, body=None):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.server.server_port}/{path}", body, timeout=10) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, b""

    def look(self, **change):
        regions = json.loads((ROOT / "examples" / "cabinet" / "regions.json").read_text(encoding="utf-8"))
        return json.dumps({"image": base64.b64encode(IMAGE.read_bytes()).decode(), "regions": regions, "show": "compartment4", **change}).encode()

    def test_files(self):
        for path in ("", "app.js", "cabinet.glb", "three/three.core.min.js"):
            self.assertEqual(self.ask(path)[0], 200, path)
        for path in ("service.py", "../service.py", "%2e%2e/service.py", "three", "data/options.json"):
            self.assertEqual(self.ask(path)[0], 404, path)

    def test_numbers_shown_match_the_model(self):
        status, body = self.ask("network")
        facts, info = json.loads(body), json.loads((ROOT / "model" / "model.json").read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual((status, list(facts)), (200, ["parameters", "layers", "bytes"]))
        self.assertEqual((facts["parameters"], facts["bytes"]), (info["training"]["parameters"], (ROOT / "model" / "model.onnx").stat().st_size))
        self.assertIn(f"| Parameters | {facts['parameters']:,} |", readme)
        self.assertIn(f"| File size | {facts['bytes'] / 1000:.0f} KB |", readme)
        table = readme.split("<!-- auto:layers -->")[1].split("<!-- /auto -->")[0]
        weights = [row.split("|")[3].strip() for row in table.splitlines() if row.count("|") == 4]
        self.assertEqual(facts["layers"], sum(cell[:1].isdigit() for cell in weights))
        texts = (APP / "web" / "texts.js").read_text(encoding="utf-8")
        self.assertEqual([texts.count(f" {name}: '") for name in facts], [2] * len(facts))  # English and German, nothing missing

    def test_only_home_assistant_may_ask(self):
        web.GATE = "172.30.32.2"
        self.assertEqual([self.ask("")[0], self.ask("look", b"")[0], self.ask("benchmark", b"")[0]], [403] * 3)

    def test_benchmark_image_can_be_looked_at_only_while_it_runs(self):
        self.assertEqual(self.ask("benchmark/shown")[0], 404)
        self.assertEqual(self.ask("benchmark", b"")[0], 200)
        until, seen = time.monotonic() + 60, 0
        while not seen and time.monotonic() < until:
            seen = json.loads(self.ask("benchmark")[1])["shown"]
        shown = json.loads(self.ask("benchmark/shown")[1])
        truth = benchmark.LABELS[shown["number"] - 1]
        self.assertEqual(base64.b64decode(shown["image"]), (APP / "benchmark" / truth["file"]).read_bytes())
        self.assertEqual((shown["truth"]["compartments"], len(shown["corners"]), shown["show"] in shown["corners"]), (truth["compartments"], 10, True))
        while json.loads(self.ask("benchmark")[1])["state"] == "running" and time.monotonic() < until:
            time.sleep(0.1)
        time.sleep(0.2)
        self.assertEqual(self.ask("benchmark/shown")[0], 404)

    def test_look_gives_the_same_answer_as_the_library(self):
        status, body = self.ask("look", self.look())
        answer, plain = json.loads(body), self.service.tracker.detect(IMAGE, ROOT / "examples" / "cabinet" / "regions.json")
        self.assertEqual((status, answer["regions"]), (200, plain["regions"]))
        self.assertEqual([len(layer) for layer in answer["layers"]], [5, 5, 5])
        self.assertTrue(all(0 <= v <= 1 for layer in answer["layers"] for v in layer))
        self.assertGreater(sum(answer["effect"]["compartment_empty"]), 0)

    def test_nonsense_is_refused_without_opening_a_file(self):
        good = json.loads(self.look())["regions"]
        path = str(ROOT / "examples" / "cabinet" / "regions.json")  # a file that exists and would fit
        big = io.BytesIO()
        Image.new("RGB", (6000, 6000)).save(big, "JPEG")
        png = io.BytesIO()
        Image.new("RGB", (64, 64)).save(png, "PNG")
        bad = {f"regions {i}": self.look(regions=value) for i, value in enumerate(bad_regions(good, path))}
        bad |= {f"show {value}": self.look(show=value) for value in ("spot9", "", path, None, 3, ["spot1"])}
        bad |= {f"image {str(value)[:20]}": self.look(image=value) for value in ("", "x", path, None, 3, [1], base64.b64encode(big.getvalue()).decode(), base64.b64encode(png.getvalue()).decode(), base64.b64encode(IMAGE.read_bytes()[:900]).decode())}
        bad |= {"empty": b"", "list": b"[]", "text": json.dumps(path).encode(), "null": b"null", "no JSON": b"{"}
        self.assertEqual(self.ask("look", self.look())[0], 200)  # everything is loaded now
        for name, body in bad.items():
            with self.subTest(name), self.assertLogs("pilltracker", "WARNING") as log, opened() as files:
                self.assertEqual(self.ask("look", body), (400, b""))
            self.assertEqual(files, [], name)
            self.assertNotIn("examples", str(log.output))
        for length in ("1000001", "-1", "many", "9" * 5000):  # refused by its header, before anything is read
            connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
            connection.putrequest("POST", "/look")
            connection.putheader("Content-Length", length)
            connection.endheaders()
            self.assertEqual(connection.getresponse().status, 413)
            connection.close()
        self.assertEqual(self.ask("other", b"")[0], 404)


class Disk(unittest.TestCase):
    """Runs the app as its own process in a new folder that stands for /tmp, /data and a mounted folder."""

    SCRIPT = """
import sys, tempfile, time
sys.path.insert(0, sys.argv[1])
import service
assert tempfile.gettempdir() == sys.argv[2], tempfile.gettempdir()
class Client:
    def publish(self, *args, **more): pass
app = service.Service(Client())
for text in ("state=empty;day=3", "phase=before;state=full", "state=lost", "image=/api/camera_proxy/camera.gone?token=ab"):
    app.handle(time.monotonic(), service.parse_request(text))
app.report_benchmark = lambda state: app.stop.set()
app.start_benchmark()
"""

    def test_other_files_stay_and_no_file_appears(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for name in ("tmp", "data", "media/album"):
                (root / name).mkdir(parents=True)
                for suffix in ("jpg", "jpeg", "png", "webp", "gif", "bmp"):
                    (root / name / f"mine.{suffix}").write_bytes(IMAGE.read_bytes())

            def state():
                return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}

            before, tmp = state(), str(root / "tmp")
            self.assertEqual(len(before), 18)
            for _ in range(2):  # the second run is the restart
                subprocess.run([sys.executable, "-c", self.SCRIPT, str(APP), tmp], check=True, capture_output=True, cwd=root / "data",
                               env={**os.environ, "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp, "PYTHONDONTWRITEBYTECODE": "1"})
                self.assertEqual(state(), before)

    def test_app_has_no_code_that_deletes_files_and_no_folders(self):
        for path in APP.glob("*.py"):
            for word in ("unlink", "rmtree", "os.remove", "rmdir", "shutil"):
                self.assertNotIn(word, path.read_text(encoding="utf-8"), path.name)
        self.assertNotRegex((APP / "config.yaml").read_text(encoding="utf-8"), r"(?m)^map:")


class Files(unittest.TestCase):
    def test_copies_are_identical(self):
        # Home Assistant builds the app from its own folder, so it needs its own copy
        for name in ("pilltracker.py", "LICENSE", "model/model.onnx", "model/model.json"):
            self.assertEqual((APP / name).read_bytes().replace(b"\r\n", b"\n"), (ROOT / name).read_bytes().replace(b"\r\n", b"\n"), name)

    def test_version_and_entities(self):
        self.assertIn(f'version: "{service.VERSION}"', (APP / "config.yaml").read_text(encoding="utf-8"))
        parts = service.discovery()["components"]
        self.assertEqual(len({p["unique_id"] for p in parts.values()}), len(parts))


if __name__ == "__main__":
    unittest.main()
