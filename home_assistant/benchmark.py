"""Runs the network over 120 rendered images with known answers. Every run computes everything again."""
import io
import json
import pathlib
import statistics
import time

from pilltracker import DAYS, load_regions

FOLDER = pathlib.Path(__file__).resolve().parent
# Images the page shows while the benchmark runs, one in twelve, and the place it looks at. All of them have normal light, so the
# view does not flash. They are judged like all others, one of the places comes back as "unclear"
SHOWN = {"browser_020": "compartment2", "browser_007": "spot2", "browser_034": "compartment4", "browser_008": "spot1", "browser_036": "compartment6",
         "browser_047": "spot3", "browser_031": "compartment7", "browser_053": "compartment1", "browser_030": "compartment3", "blender_03": "compartment5"}


def in_order(labels):
    """All images, the ones to show evenly in between: first, thirteenth, twenty-fifth and so on."""
    by_name = {pathlib.Path(x["file"]).stem: x for x in labels}
    shown, rest = [{**by_name[name], "show": region} for name, region in SHOWN.items()], [x for name, x in by_name.items() if name not in SHOWN]
    step = len(rest) // len(shown)
    return [x for i, first in enumerate(shown) for x in (first, *rest[i * step:(i + 1) * step])]


LABELS = in_order(json.loads((FOLDER / "benchmark" / "labels.json").read_text(encoding="utf-8")))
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


def run(tracker, report, proceed=lambda: True, pace=0.08, show=None):
    """Call report(state) after every image. Computes at most half of the time and stops once proceed() is false.

    pace is the shortest time per image in seconds. It is slow enough to follow on the page and does not count as computing time.
    show(number, JPEG, regions, truth) gets the images of SHOWN, after the time for it was taken.
    """
    counts, times, start = dict.fromkeys(COUNTS, 0), [], time.monotonic()
    regions = {None: load_regions(FOLDER / "demo" / "regions.json")}
    report({"state": "running", "progress": 0, "images": 0, "images_total": len(LABELS), "regions": 0, **counts})
    for number, truth in enumerate(LABELS, 1):
        if not proceed():
            return None
        turn = time.monotonic()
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
        if show and "show" in truth:
            show(number, data, regions[name], truth)
        time.sleep(max(pace - (time.monotonic() - turn), times[-1]))
    return counts
