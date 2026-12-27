"""Shows what lights up inside the network for one region. The model file stays as it is, only the copy in memory gets extra outputs."""
import base64
import io
import json
import pathlib
import threading
import time

import numpy as np
from PIL import Image

from pilltracker import REGIONS, PillTracker, check_regions, onnxruntime

HERE = pathlib.Path(__file__).resolve().parent
MAX_SIZE = (640, 426)


def field(number, data):
    """One length-delimited protobuf field."""
    size, length = len(data), b""
    while size > 127:
        length += bytes([size & 127 | 128])
        size >>= 7
    return bytes([number << 3 | 2]) + length + bytes([size]) + data


class Explainer(PillTracker):
    """neurons.json picks five channels of three layers, with the range each one usually has, and the weights to the answer."""

    def __init__(self, options):
        super().__init__()
        self.neurons, self.lock = json.loads((HERE / "neurons.json").read_text(encoding="utf-8")), threading.Lock()
        self.outputs = [layer["output"] for layer in self.neurons["layers"]]
        # ModelProto.graph is field 7, GraphProto.output 12, ValueInfoProto.name 1. Appending a message merges it
        extra = b"".join(field(12, field(1, name.encode())) for name in self.outputs)
        model = (HERE / "model" / "model.onnx").read_bytes()
        self.session = onnxruntime.InferenceSession(model + field(7, extra), options, providers=["CPUExecutionProvider"])
        # The numbers next to the cabinet, read from the model and not typed in. NodeProto.op_type is field 4
        layers = model.count(field(4, b"Conv")) + model.count(field(4, b"Gemm"))  # layers with weights: convolutions and the output layer
        self.facts = {"parameters": self.info["training"]["parameters"], "layers": layers, "bytes": len(model)}

    def look(self, request):
        """Judge the picture of the 3D cabinet: {"image": JPEG in base64, "regions": {...}, "show": region}."""
        start = time.perf_counter()
        REGIONS.index(request["show"])  # refuses anything else before the image is read
        regions = check_regions(request["regions"])  # comes from outside, so no file may be opened for it
        image = Image.open(io.BytesIO(base64.b64decode(request["image"], validate=True)), formats=["JPEG"])
        if image.width > MAX_SIZE[0] or image.height > MAX_SIZE[1]:
            raise ValueError("image is too large")
        return {**self.explain(image, regions, request["show"]), "ms": round((time.perf_counter() - start) * 1000, 1)}

    def explain(self, image, regions, show):
        """What the network says about all regions, and what lights up for one of them."""
        index = REGIONS.index(show)
        with self.lock:
            crops, usable = self.crops(image, regions)
            probabilities, *layers = self.session.run(["probabilities", *self.outputs], {"crops": crops})
        classes, shown = self.info["classes"], []
        for layer, values in zip(self.neurons["layers"], layers):
            mean = values[index][layer["channels"]].mean(axis=(1, 2))
            low, high = np.array(layer["low"]), np.array(layer["high"])
            shown.append(np.clip((mean - low) / (high - low), 0, 1).round(3).tolist())
        last, weights = layers[-1][index][self.neurons["layers"][-1]["channels"]], self.neurons["weights"]
        effect = np.clip((last.mean(axis=(1, 2)) * weights["mean"] + last.max(axis=(1, 2)) * weights["max"]) / weights["scale"], -1, 1)
        return {"regions": self.interpret(probabilities, usable)["regions"], "show": show, "layers": shown,
                "probabilities": dict(zip(classes, probabilities[index].round(4).tolist())), "effect": dict(zip(classes, effect.round(3).tolist()))}

