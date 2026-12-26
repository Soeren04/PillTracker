"""Runs the published model on the example images. The labels come from examples/cabinet/labels.csv.

    python -m unittest discover tests
"""
import csv
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from pilltracker import COMPARTMENTS, DAYS, REGIONS, PillTracker, day_status, load_regions  # noqa: E402

CABINET = ROOT / "examples" / "cabinet"
LABELS = {"A": "container_a", "B": "container_b", "D": "container_d"}


def expected(region, value):
    return LABELS.get(value) or f"{'spot' if region.startswith('spot') else 'compartment'}_{value}"


class Examples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tracker = PillTracker()
        cls.regions = CABINET / "regions.json"
        with open(CABINET / "labels.csv", encoding="utf-8", newline="") as f:
            cls.rows = {row["file"]: row for row in csv.DictReader(f)}

    def detect(self, name):
        return self.tracker.detect(CABINET / name, self.regions)

    def test_no_region_is_judged_wrongly(self):
        for name, row in self.rows.items():
            found = self.detect(name)["regions"]
            for region in REGIONS:
                with self.subTest(image=name, region=region):
                    if row[region]:
                        self.assertIn(found[region]["label"], (expected(region, row[region]), "unclear"))

    def test_missing_container(self):
        self.assertEqual(self.detect("container_b_missing.jpg")["containers"], {"A": "present", "B": "missing", "D": "present"})

    def test_day_status(self):
        for name, day, status in (("wednesday_not_taken.jpg", "wed", "full"), ("wrong_day_taken.jpg", "wed", "wrong_day"),
                                  ("low_light.jpg", "thu", "empty"), ("frosted_lid.jpg", "thu", "unclear")):
            with self.subTest(image=name):
                self.assertEqual(day_status(self.detect(name), day), status)

    def test_black_image_is_unclear(self):
        result = self.tracker.detect(Image.new("RGB", (640, 480)), self.regions)
        self.assertEqual({r["label"] for r in result["regions"].values()}, {"unclear"})
        self.assertEqual(set(result["containers"].values()), {"unclear"})


class Rules(unittest.TestCase):
    def test_wrong_day_needs_a_later_empty_compartment(self):
        week = dict.fromkeys(DAYS, "full")
        self.assertEqual(day_status({"compartments": week}, "wed"), "full")
        self.assertEqual(day_status({"compartments": {**week, "fri": "empty"}}, "wed"), "wrong_day")
        self.assertEqual(day_status({"compartments": {**week, "mon": "empty"}}, "wed"), "full")

    def test_organizer_is_split_into_seven_compartments(self):
        spots = {f"spot{i}": [[0, 0], [0, 1], [1, 1], [1, 0]] for i in (1, 2, 3)}
        regions = load_regions({**spots, "organizer": [[0, 0], [0, 1], [0.7, 1], [0.7, 0]]})
        for i, name in enumerate(COMPARTMENTS):
            self.assertAlmostEqual(regions[name][0][0], i / 10)
            self.assertAlmostEqual(regions[name][2][0], (i + 1) / 10)

    def test_missing_regions_are_reported(self):
        with self.assertRaisesRegex(ValueError, "spot1"):
            load_regions({})


class ModelFile(unittest.TestCase):
    def test_checksum(self):
        folder = ROOT / "model"
        info = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256((folder / "model.onnx").read_bytes()).hexdigest(), info["sha256"])


if __name__ == "__main__":
    unittest.main()
