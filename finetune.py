"""Fine-tune the network on your own photos.

    python finetune.py my_photos --out my_model

my_photos holds the images, regions.json and labels.csv, in the same form as examples/cabinet.
The result is a folder with model.onnx and model.json that PillTracker can load directly.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import onnx
import torch
from onnx import numpy_helper
from torch import nn

from pilltracker import REGIONS, SPOTS, crop, load_regions, open_image

HERE = Path(__file__).resolve().parent
LABELS = {"A": "container_a", "B": "container_b", "D": "container_d", "unusable": "unusable"}


class Net(nn.Module):
    """The published network. Batch normalisation is already merged into the convolutions."""

    def __init__(self, classes=7):
        super().__init__()
        layers, previous = [], 3
        for block, channels in enumerate((16, 32, 64, 96)):
            for _ in range(1 if block == 0 else 2):
                layers += [nn.Conv2d(previous, channels, 3, padding=1), nn.ReLU()]
                previous = channels
            if block < 3:
                layers.append(nn.MaxPool2d(2))
        self.features, self.dropout, self.head = nn.Sequential(*layers), nn.Dropout(0.3), nn.Linear(2 * previous, classes)

    def logits(self, x):
        x = x.permute(0, 3, 1, 2)
        x = (x * (118 / x.mean((1, 2, 3), keepdim=True).clamp(min=4)).clamp(max=8)).clamp(0, 255) / 127.5 - 1
        x = self.features(x)
        return self.head(self.dropout(torch.cat((x.mean((2, 3)), x.amax((2, 3))), 1)))

    def forward(self, x):
        return self.logits(x).softmax(1)


def load_weights(path):
    """Read the weights back out of the ONNX file."""
    graph = onnx.load(str(path)).graph
    values = {i.name: numpy_helper.to_array(i) for i in graph.initializer}
    used = [[values[name] for name in node.input[1:]] for node in graph.node if node.op_type in ("Conv", "Gemm")]
    net = Net()
    layers = [m for m in net.modules() if isinstance(m, (nn.Conv2d, nn.Linear))]
    if len(used) != len(layers):
        raise SystemExit("This model.onnx has a different architecture and cannot be fine-tuned here.")
    with torch.no_grad():
        for layer, (weight, bias) in zip(layers, used):
            layer.weight.copy_(torch.from_numpy(weight.copy()))
            layer.bias.copy_(torch.from_numpy(bias.copy()))
    return net.eval()


def read_dataset(folder, classes):
    """labels.csv has one row per image and one column per region. Empty cells are skipped.

    Images with the same entry in the optional column "group" are never split between
    learning and choosing the thresholds.
    """
    folder, data = Path(folder), []
    shared = load_regions(folder / "regions.json")
    with open(folder / "labels.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            entries = []
            for name in REGIONS:
                label = (row.get(name) or "").strip()
                if not label:
                    continue
                kind = "spot" if name in SPOTS else "compartment"
                label = LABELS.get(label, f"{kind}_{label}")
                allowed = classes[:4] if kind == "spot" else classes[4:6]
                if label not in allowed + ["unusable"]:
                    raise SystemExit(f"labels.csv: {row['file']}, {name}: unknown label {row[name]!r}")
                entries.append((name, classes.index(label)))
            data.append((open_image(folder / row["file"]), entries, (row.get("group") or "").strip() or row["file"]))
    return data, shared


def make_crops(data, regions, size, rng=None):
    """Cut out all labelled regions. With `rng` the frames, brightness and contrast vary a little."""
    crops, targets, spots = [], [], []
    for image, entries, _ in data:
        for name, target in entries:
            corners = np.array(regions[name], dtype=float)
            if rng is not None:
                extent = np.ptp(corners, axis=0)
                corners = corners + rng.normal(0, 0.035, 2) * extent + rng.normal(0, 0.012, (4, 2)) * extent
            c = crop(image, corners, size)
            if rng is not None:
                mean = c.mean()
                c = np.clip((c - mean) * rng.uniform(0.7, 1.3) + mean * rng.uniform(0.75, 1.25), 0, 255).astype(np.float32)
            crops.append(c), targets.append(target), spots.append(name in SPOTS)
    return torch.from_numpy(np.stack(crops)), torch.tensor(targets), np.array(spots)


def pick_threshold(probabilities, targets, allowed, unusable, max_error):
    """Smallest confidence at which at most `max_error` of the given answers are wrong."""
    masked = np.full_like(probabilities, -1)
    masked[:, allowed] = probabilities[:, allowed]
    best, confidence = masked.argmax(1), masked.max(1)
    for t in np.arange(0.5, 0.9995, 0.0025):
        given = (confidence >= t) & (best != unusable)
        error = ((best != targets) & given).sum() / max(1, given.sum())
        if error <= max_error:
            break
    return round(float(t), 4), float(error), float(given.mean())


def strip_metadata(path):
    """The exporter notes file paths of this computer in every node. Remove them, so the model can be shared."""
    model = onnx.load(str(path))
    graph = model.graph
    for part in [model, graph, *graph.node, *graph.input, *graph.output, *graph.initializer, *graph.value_info]:
        part.doc_string = ""
        del part.metadata_props[:]
    onnx.save(model, str(path))


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("data", help="folder with images, regions.json and labels.csv")
    p.add_argument("--out", required=True, help="folder for the new model")
    p.add_argument("--start", default=HERE / "model", help="folder with the model to start from")
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--rate", type=float, default=1e-4, help="learning rate")
    p.add_argument("--holdout", type=float, default=0.25, help="share of images kept aside for the thresholds")
    p.add_argument("--max-error", type=float, default=0.01, help="accepted share of wrong answers")
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()

    start, out = Path(a.start), Path(a.out)
    if out.resolve() == start.resolve():
        raise SystemExit("--out must not be the folder you start from.")
    info = json.loads((start / "model.json").read_text(encoding="utf-8"))
    classes, size = info["classes"], info["input"]["size"]
    data, regions = read_dataset(a.data, classes)
    if len(data) < 4:
        raise SystemExit("At least four labelled images are needed, better a few hundred.")
    rng = np.random.default_rng(a.seed)
    torch.manual_seed(a.seed)
    groups = sorted({d[2] for d in data})
    if len(groups) < 2:
        raise SystemExit("labels.csv needs at least two different groups.")
    count = min(len(groups) - 1, max(1, round(len(groups) * a.holdout)))
    held = {groups[i] for i in rng.permutation(len(groups))[:count]}
    tune, train = [d for d in data if d[2] in held], [d for d in data if d[2] not in held]
    print(f"{len(train)} images to learn from, {len(tune)} kept aside")

    net = load_weights(start / "model.onnx")
    optimizer = torch.optim.AdamW(net.parameters(), a.rate, weight_decay=1e-3)
    x_tune, y_tune, spot = make_crops(tune, regions, size)
    best, state = float("inf"), None
    for epoch in range(a.epochs + 1):  # epoch 0 only measures the starting point
        if epoch:
            x, y, _ = make_crops(train, regions, size, rng)
            net.train()
            for batch in torch.randperm(len(x)).split(64):
                optimizer.zero_grad()
                nn.functional.cross_entropy(net.logits(x[batch]), y[batch]).backward()
                optimizer.step()
        net.eval()
        with torch.no_grad():
            loss = nn.functional.cross_entropy(net.logits(x_tune), y_tune).item()
        print(f"epoch {epoch:3}  loss on the images kept aside {loss:.4f}")
        if loss < best:
            best, state = loss, {k: v.clone() for k, v in net.state_dict().items()}
    net.load_state_dict(state)
    with torch.no_grad():
        probabilities = net(x_tune).numpy()
    for kind, rows in (("containers", spot), ("compartments", ~spot)):
        if rows.any():
            allowed = [classes.index(c) for c in info["allowed"][kind]]
            t, error, given = pick_threshold(probabilities[rows], y_tune.numpy()[rows], allowed, classes.index("unusable"), a.max_error)
            info["thresholds"][kind] = t
            print(f"{kind}: threshold {t}, answers {given:.0%}, of these wrong {error:.1%}")
            if error > a.max_error:
                print(f"  No threshold reaches {a.max_error:.0%}. Add images before you rely on this model.")

    out.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(net, (torch.zeros(10, size, size, 3),), str(out / "model.onnx"), input_names=["crops"],
                      output_names=["probabilities"], dynamic_shapes=({0: torch.export.Dim("n")},), dynamo=True, external_data=False, verbose=False)
    strip_metadata(out / "model.onnx")
    info.update(version=info["version"] + "-finetuned", sha256=hashlib.sha256((out / "model.onnx").read_bytes()).hexdigest())
    info.pop("training", None)
    (out / "model.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
