"""Runs the network over 120 rendered images with known answers. Every run computes everything again."""
import io
import json
import pathlib
import statistics
import time

from pilltracker import DAYS, load_regions

FOLDER = pathlib.Path(__file__).resolve().parent
LABELS = json.loads((FOLDER / "benchmark" / "labels.json").read_text(encoding="utf-8"))
COUNTS = ("correct", "unclear", "false_empty", "false_full", "container_wrong", "empty_total", "empty_found")


def compare(counts, truth, result):
    for name, present in truth["containers"].items():
        found = result["containers"][name]
        counts["unclear" if found == "unclear" else "correct" if (found == "present") == present else "container_wrong"] += 1
    for day, real in zip(DAYS, truth["compartments"]):
        found = result["compartments"][day]
        counts["unclear" if found == "unclear" else "correct" if found == real else f"false_{found}"] += 1
        counts["empty_total"] += real == "empty"
        counts["empty_found"] += real == found == "empty"


def run(tracker, report, proceed=lambda: True, pause=0.05):
    """Call report(state) after every image. Computes at most half of the time and stops once proceed() is false."""
    counts, times, start = dict.fromkeys(COUNTS, 0), [], time.monotonic()
    regions = {None: load_regions(FOLDER / "demo" / "regions.json")}
    report({"state": "running", "progress": 0, "images": 0, "images_total": len(LABELS), "regions": 0, **counts})
    for number, truth in enumerate(LABELS, 1):
        if not proceed():
            return None
        name = truth.get("regions")
        if name not in regions:
            regions[name] = load_regions(FOLDER / "benchmark" / name)
        data = (FOLDER / "benchmark" / truth["file"]).read_bytes()
        begin = time.perf_counter()
        result = tracker.detect(io.BytesIO(data), regions[name])
        times.append(time.perf_counter() - begin)
        compare(counts, truth, result)
        report({"state": "finished" if number == len(LABELS) else "running", "progress": round(100 * number / len(LABELS)), "images": number,
                "images_total": len(LABELS), "regions": 10 * number, **counts,
                "ms_per_image": round(statistics.median(times) * 1000, 1), "seconds": round(time.monotonic() - start, 1)})
        time.sleep(max(pause, times[-1]))
    return counts
