"""PillTracker as a Home Assistant app: waits for a request over MQTT, fetches one image, judges it, deletes it and reports the result.

    pilltracker/check             request, see DOCS.md
    pilltracker/before, /after    results
    pilltracker/images            when the last image was deleted and how many are left
    pilltracker/benchmark/start   run over 120 images with known answers, in the background

The page with the 3D cabinet is served by web.py.

Nothing is retained at the broker. After a restart of Home Assistant the app introduces itself again.
"""
import base64
import io
import json
import logging
import os
import pathlib
import queue
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import benchmark
import image_store
import sources
import web
from explain import Explainer
from pilltracker import COMPARTMENTS, CONTAINERS, DAYS, PillTracker, check_regions, day_status, load_regions, onnxruntime

log = logging.getLogger("pilltracker")
HERE = pathlib.Path(__file__).resolve().parent
VERSION, T = "1.0.4", "pilltracker"
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAX_AGE = 60  # seconds. Nobody waits for the answer any longer, so no image is taken either


def one_core():
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1  # the other cores belong to Home Assistant
    return options


def one_core_tracker():
    tracker, options = PillTracker(), one_core()
    tracker.session = onnxruntime.InferenceSession(str(HERE / "model" / "model.onnx"), options, providers=["CPUExecutionProvider"])
    return tracker


def percent(p):
    return int(p * 1000) / 10  # rounded down, so 100 means certain


def parse_request(text):
    """key=value;key=value or JSON. Home Assistant turns templates that look like JSON into objects, hence the first form."""
    if text.lstrip().startswith("{"):
        request = {k: str(v) for k, v in json.loads(text).items()}
    else:
        request = {k.strip(): v.strip() for k, v in (part.split("=", 1) for part in text.split(";") if part.strip())}
    if request.setdefault("phase", "after") not in ("before", "after"):
        raise ValueError("phase must be before or after")
    return request


def parse_day(day=None):
    """0 for Monday to 6 for Sunday. Accepts 1 to 7, mon to sun or nothing for today."""
    if not day:
        return time.localtime().tm_wday
    day = day.lower()
    if day in DAYS:
        return DAYS.index(day)
    if day not in tuple("1234567"):
        raise sources.Refused("day must be mon to sun or 1 to 7")
    return int(day) - 1


def discovery():
    def entity(kind, name, label, **more):
        return name, {"platform": kind, "unique_id": f"pilltracker_{name}", "default_entity_id": f"{kind}.pilltracker_{name}", "name": label, **more}

    def sensor(name, label, topic, value, **more):
        return entity("sensor", name, label, state_topic=f"{T}/{topic}", value_template="{{ value_json.%s }}" % value, **more)

    def result(name, label, topic):
        return sensor(name, label, topic, "status", icon="mdi:pill", device_class="enum", options=list(sources.STATES), json_attributes_topic=f"{T}/{topic}",
                      json_attributes_template="{{ dict(value_json.items() | rejectattr(0, 'in', ['status', 'containers', 'compartments'])) | tojson }}")

    parts = [
        result("today", "Compartment of the day", "after"),
        result("before", "Compartment of the day, door opened", "before"),
        *[sensor(f"container_{c.lower()}", f"Container {c}", "after", f"containers.{c}", icon="mdi:pill-multiple", device_class="enum", options=["present", "missing", "unclear"]) for c in CONTAINERS],
        *[sensor(d, name, "after", f"compartments.{d}", icon="mdi:pill", device_class="enum", options=["full", "empty", "unclear"]) for d, name in zip(DAYS, DAY_NAMES)],
        sensor("image_deleted", "Last image deleted", "images", "deleted", icon="mdi:delete-check-outline", device_class="timestamp", json_attributes_topic=f"{T}/images"),
        sensor("images_stored", "Images stored", "images", "stored", icon="mdi:image-multiple-outline"),
        entity("button", "benchmark_start", "Start benchmark", icon="mdi:play", command_topic=f"{T}/benchmark/start"),
        sensor("benchmark", "Benchmark", "benchmark", "state", icon="mdi:clipboard-check-outline", device_class="enum", options=["ready", "running", "finished", "failed"], json_attributes_topic=f"{T}/benchmark"),
        sensor("benchmark_progress", "Benchmark progress", "benchmark", "progress", icon="mdi:progress-check", unit_of_measurement="%"),
    ]
    return {"device": {"identifiers": ["pilltracker"], "name": "PillTracker", "manufacturer": "PillTracker", "sw_version": VERSION},
            "origin": {"name": "PillTracker", "sw_version": VERSION, "support_url": "https://github.com/Soeren04/PillTracker"},
            "availability_topic": f"{T}/status", "qos": 1, "components": dict(parts)}


class Service:
    def __init__(self, client, options=None):
        options = options or {}
        self.client, self.url = client, options.get("home_assistant_url") or "http://homeassistant:8123"
        self.demo_regions = load_regions(sources.DEMO / "regions.json")
        self.camera_regions = check_regions(json.loads(options["regions"])) if (options.get("regions") or "").strip() else None
        self.tracker, self.benchmark_tracker, self.explainer = one_core_tracker(), one_core_tracker(), Explainer(one_core())
        self.requests, self.idle, self.stop, self.benchmark_lock = queue.Queue(maxsize=20), threading.Event(), threading.Event(), threading.Lock()
        self.idle.set()
        self.benchmark_state, self.reported = {"state": "ready", "progress": 0}, 0
        self.benchmark_shown = None  # an image of the benchmark for the page, only while it runs
        self.last_image, self.opened = {"deleted": None}, (None, None)  # opened: which opening, and what was seen then, as text only

    def send(self, topic, content):
        return self.client.publish(f"{T}/{topic}", content if isinstance(content, str) else json.dumps(content), qos=1)

    # ---------- Connection
    def connected(self, client, _, flags, reason, properties):
        if reason.is_failure:
            log.error("The broker refused the connection: %s", reason)
            return
        client.subscribe([(f"{T}/check", 1), (f"{T}/benchmark/start", 1), ("homeassistant/status", 1)])
        log.info("Connected to the broker")
        threading.Thread(target=self.introduce, daemon=True).start()

    def introduce(self):
        self.client.publish("homeassistant/device/pilltracker/config", json.dumps(discovery()), qos=1)
        for wait in (1.5, 8):  # Home Assistant creates the entities first and listens afterwards
            if self.stop.wait(wait):
                return
            self.send("status", "online")
            self.send("benchmark", self.benchmark_state)
            self.send("images", {**self.last_image, "stored": image_store.count()})

    def message(self, client, _, m):
        text = m.payload.decode("utf-8", "replace")
        if m.topic == "homeassistant/status":
            if text == "online":
                threading.Thread(target=self.introduce, daemon=True).start()
        elif m.retain:
            log.warning("Ignored a retained message on %s", m.topic)
        elif m.topic == f"{T}/benchmark/start":
            self.start_benchmark()
        else:
            try:
                self.requests.put_nowait((time.monotonic(), parse_request(text)))
            except (ValueError, AttributeError, queue.Full) as error:
                log.warning("Ignored a request: %s", type(error).__name__)  # the text may hold a camera token

    # ---------- Judging images
    def fetch(self, request, day):
        """Return image, regions and day."""
        if "image" in request:
            if self.camera_regions is None:
                raise sources.Refused("the setting regions is empty")
            return image_store.CameraImage(sources.camera(self.url, request["image"])), self.camera_regions, day
        data, day = sources.demo(request.get("state"), day, request.get("shot") or 1)
        return image_store.CameraImage(data), self.demo_regions, day

    def judge(self, request):
        """Judge one image. Whatever goes wrong, the image is deleted and the answer is "unclear"."""
        image = day = None
        try:
            day = parse_day(request.get("day"))
            image, regions, day = self.fetch(request, day)
            result = self.tracker.detect(sources.open_picture(image.data), regions)
            status = day_status(result, DAYS[day])
            shown = next(i for i in range(day + 1, 7) if result["compartments"][DAYS[i]] == "empty") if status == "wrong_day" else day
            answer = {"status": status, "day": DAYS[shown], "confidence": percent(result["regions"][COMPARTMENTS[shown]]["confidence"]),
                      "containers": result["containers"], "compartments": result["compartments"]}
        except Exception as error:  # e.g. camera offline, token expired, broken file
            reason = f"HTTP {error.code}" if isinstance(error, urllib.error.HTTPError) else str(error) if isinstance(error, sources.Refused) else type(error).__name__
            log.error("No usable image: %s", reason)
            answer = {"status": "unclear", "day": None if day is None else DAYS[day], "confidence": 0, "error": reason,
                      "containers": dict.fromkeys(CONTAINERS, "unclear"), "compartments": dict.fromkeys(DAYS, "unclear")}
        finally:
            if image:
                image.delete()
        return {**answer, "source": "camera" if "image" in request else "demo"}, image is not None

    def handle(self, received, request):
        phase, opening = request["phase"], request.get("opening")
        answer, had_image = self.judge(request)
        places = {**{f"container_{k.lower()}": v for k, v in answer["containers"].items()}, **answer["compartments"]}
        if phase == "before":
            self.opened = (opening, places)
        else:  # taken out: clearly there when the door opened and clearly gone now, within the same opening
            seen = self.opened[1] if opening and self.opened[0] == opening else None
            answer["taken_out"] = None if seen is None else [k for k, v in places.items() if (seen[k], v) in (("full", "empty"), ("present", "missing"))]
        answer.update(job=request.get("job"), opening=opening, ms=round((time.monotonic() - received) * 1000))
        self.send(phase, answer)
        log.info("%s: %s, %s, %s %% in %s ms", phase, answer["day"], answer["status"], answer["confidence"], answer["ms"])
        if had_image:
            stored = image_store.count()
            if stored:
                log.error("%s images are still there after deleting", stored)
            else:
                self.last_image = {"deleted": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "phase": phase}
                log.info("Image deleted")
            self.send("images", {**self.last_image, "stored": stored})

    def work(self):
        while not self.stop.is_set():
            try:
                received, request = self.requests.get(timeout=0.5)
            except queue.Empty:
                continue
            if time.monotonic() - received > MAX_AGE:
                continue
            self.idle.clear()  # the benchmark waits meanwhile
            try:
                self.handle(received, request)
            except Exception:
                log.exception("Request failed")
            finally:
                if self.requests.empty():
                    self.idle.set()

    # ---------- Benchmark
    def start_benchmark(self):
        if self.benchmark_lock.acquire(blocking=False):  # otherwise it is running already
            self.benchmark_state = {"state": "running", "progress": 0, "images": 0, "images_total": len(benchmark.LABELS)}
            threading.Thread(target=self.run_benchmark, daemon=True).start()

    def report_benchmark(self, state):
        self.benchmark_state = state
        if state["state"] != "running" or not state["images"] or time.monotonic() - self.reported > 0.4:
            self.reported = time.monotonic()
            self.send("benchmark", state)

    def show_benchmark(self, number, data, regions, truth):
        result = self.explainer.explain(io.BytesIO(data), regions, truth["show"])
        self.benchmark_shown = {"number": number, "image": base64.b64encode(data).decode(), "corners": regions, "truth": {k: truth[k] for k in ("containers", "compartments")}, **result}

    def run_benchmark(self):
        def proceed():
            while not self.stop.is_set() and not self.idle.wait(0.5):
                pass
            return not self.stop.is_set()

        try:
            if sys.platform == "linux":
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)  # on Linux this affects only this thread
            benchmark.run(self.benchmark_tracker, self.report_benchmark, proceed, show=self.show_benchmark)
            log.info("Benchmark: %s", self.benchmark_state)
        except Exception:
            log.exception("Benchmark failed")
            self.report_benchmark({"state": "failed", "progress": 0})
        finally:
            self.benchmark_shown = None
            self.benchmark_lock.release()

    def run(self):
        worker = threading.Thread(target=self.work, daemon=True)
        worker.start()
        page = web.server(self, VERSION)
        threading.Thread(target=page.serve_forever, daemon=True).start()
        self.client.loop_start()
        while not self.stop.wait(30):
            self.send("status", "online")
        worker.join(8)  # finish and delete the current image
        self.send("status", "offline").wait_for_publish(1)
        self.client.disconnect()
        self.client.loop_stop()


def broker():
    """The Supervisor tells the app where the broker is and how to log in. Neither is stored or printed."""
    if "MQTT_TEST" in os.environ:
        return json.loads(os.environ["MQTT_TEST"])
    request = urllib.request.Request("http://supervisor/services/mqtt", headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"]})
    while True:
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return json.load(answer)["data"]
        except (OSError, ValueError, KeyError) as error:
            log.warning("No MQTT broker from the Supervisor yet (%s), next try in 10 s", type(error).__name__)
            time.sleep(10)


def main():
    import paho.mqtt.client as mqtt

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pilltracker")
    options = pathlib.Path(os.environ.get("OPTIONS", "/data/options.json"))
    try:
        service = Service(client, json.loads(options.read_text(encoding="utf-8")) if options.exists() else None)
    except (ValueError, TypeError, AttributeError) as error:
        raise SystemExit(f"The setting regions is not valid: {error}")
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: service.stop.set())
    login = broker()
    if login.get("username"):
        client.username_pw_set(login["username"], login.get("password"))
    if login.get("ssl"):
        client.tls_set()
    client.will_set(f"{T}/status", "offline", qos=1)
    client.reconnect_delay_set(1, 30)
    client.on_connect, client.on_message = service.connected, service.message
    client.connect_async(login["host"], int(login["port"]), keepalive=20)
    service.run()


if __name__ == "__main__":
    main()
