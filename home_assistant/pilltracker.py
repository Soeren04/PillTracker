"""PillTracker: which medicine is missing from the cabinet, and which pill organizer compartment is empty?

As a library:

    from pilltracker import PillTracker
    result = PillTracker().detect("photo.jpg", "regions.json")

On the command line:

    python pilltracker.py photo.jpg regions.json --day wed --overlay out.png
"""
import argparse
import json
import os
from pathlib import Path

os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")  # ONNX Runtime sends usage data to Microsoft otherwise, must come before the import

import numpy as np
import onnxruntime
from PIL import Image, ImageDraw, ImageFont

SPOTS = ["spot1", "spot2", "spot3"]
COMPARTMENTS = [f"compartment{i}" for i in range(1, 8)]
REGIONS = SPOTS + COMPARTMENTS
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CONTAINERS = ["A", "B", "D"]
WIDTH = 640  # larger images are scaled down to the width used in training


def open_image(image):
    """Accept a path, a file object or a Pillow image."""
    image = (image if isinstance(image, Image.Image) else Image.open(image)).convert("RGB")
    if image.width <= WIDTH:
        return image
    return image.resize((WIDTH, round(image.height * WIDTH / image.width)), Image.BILINEAR)


def check_regions(regions):
    """Check regions from outside without touching any file, and return them with all ten names.

    Expects a dictionary with four corners each, as fractions of image width and height. The order
    is top left, bottom left, bottom right, top right. Instead of the seven compartments you can give
    the corners of the whole row as "organizer".
    """
    if not isinstance(regions, dict):
        raise ValueError("regions must be an object")
    if any(name not in REGIONS and name != "organizer" for name in regions):
        raise ValueError("regions contain an unknown name")
    for name, corners in regions.items():
        if not (isinstance(corners, (list, tuple)) and len(corners) == 4 and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in corners)):
            raise ValueError(f"{name} needs four corners with two numbers each")
        # The range also rules out NaN and infinity
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and -10 <= v <= 10 for p in corners for v in p):
            raise ValueError(f"{name} needs fractions of the image size")
    regions = dict(regions)
    if "organizer" in regions:
        tl, bl, br, tr = np.array(regions.pop("organizer"), dtype=float)
        for i, name in enumerate(COMPARTMENTS):
            a, b = i / 7, (i + 1) / 7
            regions[name] = [(p + (q - p) * t).tolist() for p, q, t in ((tl, tr, a), (bl, br, a), (bl, br, b), (tl, tr, b))]
    missing = [name for name in REGIONS if name not in regions]
    if missing:
        raise ValueError(f"regions are missing: {', '.join(missing)}")
    return regions


def load_regions(regions):
    """Read the regions from a JSON file, or take them as a dictionary. Other names in it are ignored.

    Text is treated as a file name. For regions from other people or programs use check_regions.
    """
    if not isinstance(regions, dict):
        regions = json.loads(Path(regions).read_text(encoding="utf-8"))
    if isinstance(regions, dict):
        regions = {name: corners for name, corners in regions.items() if name in REGIONS or name == "organizer"}
    return check_regions(regions)


def crop(image, corners, size):
    """Cut a quadrilateral out of the image and straighten it to size x size pixels."""
    quad = (np.array(corners, dtype=float) * (image.width, image.height)).ravel().tolist()
    return np.asarray(image.transform((size, size), Image.QUAD, quad, Image.BILINEAR), dtype=np.float32)


class PillTracker:
    def __init__(self, folder=None):
        folder = Path(folder) if folder else Path(__file__).resolve().parent / "model"
        self.info = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        self.session = onnxruntime.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])

    def crops(self, image, regions):
        """Return the ten straightened crops and, for each, whether it is usable at all."""
        image, regions = open_image(image), load_regions(regions)
        crops = np.stack([crop(image, regions[name], self.info["input"]["size"]) for name in REGIONS])
        return crops, [6 <= c.mean() <= 252 and c.std() >= 2 for c in crops]  # not black, white or flat

    def probabilities(self, image, regions):
        """Return the raw 10 x 7 probabilities and, per region, whether the crop is usable at all."""
        crops, usable = self.crops(image, regions)
        return self.session.run(None, {"crops": crops})[0], usable

    def detect(self, image, regions):
        """Judge all ten regions of one image. Anything below the threshold becomes "unclear"."""
        return self.interpret(*self.probabilities(image, regions))

    def interpret(self, probabilities, usable, thresholds=None):
        classes, thresholds = self.info["classes"], thresholds or self.info["thresholds"]
        found = {}
        for name, row, ok in zip(REGIONS, probabilities, usable):
            kind = "containers" if name in SPOTS else "compartments"
            best = max((classes.index(c) for c in self.info["allowed"][kind]), key=lambda k: row[k])
            sure = ok and classes[best] != "unusable" and row[best] >= thresholds[kind]
            found[name] = {"label": classes[best] if sure else "unclear", "confidence": round(float(row[best]), 4)}
        labels = [found[s]["label"] for s in SPOTS]
        containers = {}
        for c in CONTAINERS:
            seen = labels.count(f"container_{c.lower()}")
            # "missing" needs a clear answer at all three spots, because containers may be swapped
            containers[c] = "present" if seen == 1 else "missing" if not seen and "unclear" not in labels else "unclear"
        compartments = {d: found[n]["label"].replace("compartment_", "") for d, n in zip(DAYS, COMPARTMENTS)}
        return {"containers": containers, "compartments": compartments, "regions": found}


def day_status(result, day):
    """Sum up the organizer for one day: "full", "empty", "unclear" or "wrong_day".

    "wrong_day" means that a later compartment is already empty. This assumes that the
    organizer is always filled for the whole week, Monday to Sunday.
    """
    i = DAYS.index(day)
    if any(result["compartments"][d] == "empty" for d in DAYS[i + 1:]):
        return "wrong_day"
    return result["compartments"][day]


COLORS = {"there": (47, 158, 104), "gone": (232, 119, 34), "unclear": (120, 130, 140)}
SHORT = {"container_a": "A", "container_b": "B", "container_d": "D", "spot_empty": "missing",
         "compartment_full": "full", "compartment_empty": "empty", "unclear": "?"}


def draw(image, regions, result, scale=2):
    """Return the image with one outlined and labelled frame per region."""
    image, regions = open_image(image), load_regions(regions)
    out = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)
    pen = ImageDraw.Draw(out)
    for name in REGIONS:
        label = result["regions"][name]["label"]
        color = COLORS["unclear" if label == "unclear" else "gone" if label.endswith("empty") else "there"]
        points = [(x * out.width, y * out.height) for x, y in regions[name]]
        pen.line(points + points[:2], fill=color, width=2 * scale, joint="curve")
        font = ImageFont.load_default((14 if name in SPOTS else 10) * scale)
        x, y = (points[1][0] + points[2][0]) / 2, max(points[1][1], points[2][1]) + 9 * scale
        box = pen.textbbox((x, y), SHORT[label], font=font, anchor="mm")
        pen.rounded_rectangle((box[0] - 5, box[1] - 4, box[2] + 5, box[3] + 4), 5, fill=color)
        pen.text((x, y), SHORT[label], font=font, anchor="mm", fill="white")
    return out


def main():
    parser = argparse.ArgumentParser(description="Check one photo of the medicine cabinet.")
    parser.add_argument("image")
    parser.add_argument("regions", help="JSON file with the corners of all regions")
    parser.add_argument("--day", choices=DAYS, help="also print the status of this day")
    parser.add_argument("--overlay", help="save the image with the result drawn into it")
    parser.add_argument("--model", help="folder with model.onnx and model.json (default: model/)")
    args = parser.parse_args()
    result = PillTracker(args.model).detect(args.image, args.regions)
    if args.day:
        result = {"day": args.day, "status": day_status(result, args.day), **result}
    if args.overlay:
        draw(args.image, args.regions, result).save(args.overlay)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
