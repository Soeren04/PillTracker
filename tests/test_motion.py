"""Nothing passes through the organizer, a lid, a shelf or a neighbour on its way out of the 3D cabinet.

Runs web/motion.js, the code of the page, in Node and moves the triangles of cabinet.glb along its path.
"""
import json
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

import numpy as np

WEB = Path(__file__).resolve().parents[1] / "home_assistant" / "web"
STEPS = 60
# What the page does: a from 0 (in its place) to 1 (gone), and the lid from closed to open
SCRIPT = """
import(process.argv[1]).then(({ way, lidAngle }) => {
  const steps = Array.from({ length: %d + 1 }, (_, i) => i / %d);
  console.log(JSON.stringify({ tablets: steps.map((a) => way(false, a)), container: steps.map((a) => way(true, a)), lid: steps.map(lidAngle) }));
});
""" % (STEPS, STEPS)


def matrix(node):
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    m = np.eye(4)
    m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * node.get("scale", (1, 1, 1))
    m[:3, 3] = node.get("translation", (0, 0, 0))
    return m


def load():
    """{name: (triangles in metres, origin)}. Parts without a name belong to the one above them."""
    data = (WEB / "cabinet.glb").read_bytes()
    size = struct.unpack("<I", data[12:16])[0]
    gltf, binary = json.loads(data[20:20 + size]), data[28 + size:]

    def read(index):
        a = gltf["accessors"][index]
        view = gltf["bufferViews"][a["bufferView"]]
        kind, width = np.dtype({5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]]), {"SCALAR": 1, "VEC3": 3}[a["type"]]
        start, step = view.get("byteOffset", 0) + a.get("byteOffset", 0), view.get("byteStride", width * kind.itemsize)
        return np.array([np.frombuffer(binary, kind, width, start + i * step) for i in range(a["count"])])

    parts = {}

    def walk(index, above, name):
        node = gltf["nodes"][index]
        here, name = above @ matrix(node), node.get("name", name)
        triangles, origin = parts.setdefault(name, ([], here[:3, 3]))
        for p in gltf["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            points = read(p["attributes"]["POSITION"]) @ here[:3, :3].T + here[:3, 3]
            triangles.append(points[read(p["indices"]).ravel()].reshape(-1, 3, 3))
        for child in node.get("children", ()):
            walk(child, here, name)

    walk(gltf["scenes"][0]["nodes"][0], np.eye(4), "")
    return {name: (np.concatenate(t), origin) for name, (t, origin) in parts.items() if t}


def pierced(edges_of, triangles):
    """Whether an edge of the first triangles goes through one of the second."""
    a, b = edges_of.reshape(-1, 3), np.roll(edges_of, -1, axis=1).reshape(-1, 3)
    d, (p, q, r) = b - a, triangles.transpose(1, 0, 2)
    e, f = q - p, r - p
    h = np.cross(d[:, None], f[None])
    det = (e[None] * h).sum(-1)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = a[:, None] - p[None]
        u = (s * h).sum(-1) / det
        g = np.cross(s, e[None])
        v, t = (d[:, None] * g).sum(-1) / det, (f[None] * g).sum(-1) / det
        return bool(((np.abs(det) > 1e-14) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)).any())


def touch(one, two):
    low, high = one.min((0, 1)), one.max((0, 1))
    two = two[(two.min(1) <= high).all(1) & (two.max(1) >= low).all(1)]
    return bool(len(two)) and (pierced(one, two) or pierced(two, one))


@unittest.skipUnless(shutil.which("node"), "needs Node")
class Motion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = json.loads(subprocess.run(["node", "-e", SCRIPT, (WEB / "motion.js").as_uri()], check=True, capture_output=True, text=True).stdout)
        cls.parts = load()
        for i in (1, 2):  # empty in the model, the page fills them like Wednesday
            triangles, origin = cls.parts["tablets_3"]
            shift = np.array([0, 0, -(3 - i) * 0.0465])
            cls.parts[f"tablets_{i}"] = triangles + shift, origin + shift
        for i in range(1, 8):  # all lids closed, whatever they are in the model
            triangles, _ = cls.parts["lid_3"]
            shift = np.array([0, 0, (i - 3) * 0.0465])
            cls.parts[f"lid_{i}"] = triangles + shift, cls.parts["lid_3"][1] + shift

    def lid(self, i, angle):
        triangles, origin = self.parts[f"lid_{i}"]
        c, s = np.cos(angle), np.sin(angle)
        return (triangles - origin) @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]).T + origin

    def moved(self, name, step):
        triangles, origin = self.parts[name]
        return (triangles - origin) * step["size"] + origin + (-step["front"], step["up"], 0)

    def check(self, name, steps, around):
        self.assertEqual([(n, i) for i, step in enumerate(steps) if i for n, t in around.items() if touch(self.moved(name, step), t)], [], name)

    def around(self, but):
        return {n: t for n, (t, _) in self.parts.items() if n not in but}

    def test_tablets(self):
        for i in range(1, 8):
            for others in (0, self.path["lid"][-1]):  # the other lids closed, then open
                lids = {f"lid_{k}": self.lid(k, self.path["lid"][-1] if k == i else others) for k in range(1, 8)}
                self.check(f"tablets_{i}", self.path["tablets"], {**self.around([f"tablets_{i}"]), **lids})

    def test_containers(self):
        for c in "abd":
            self.check(f"container_{c}", self.path["container"], self.around([f"container_{c}"]))

    def test_lids(self):
        for i in range(1, 8):
            for angle in self.path["lid"]:
                lid = self.lid(i, angle)
                self.assertFalse([n for n in self.around([*(f"lid_{k}" for k in range(1, 8)), "organizer"]) if touch(lid, self.parts[n][0])], f"lid_{i}")

    def test_the_path_is_smooth_and_ends_where_it_should(self):
        for steps in (self.path["tablets"], self.path["container"]):
            self.assertEqual(steps[0], {"front": 0, "up": 0, "size": 1})
            self.assertAlmostEqual(steps[-1]["size"], 0.15)
            self.assertLess(max(abs(b[k] - a[k]) for a, b in zip(steps, steps[1:]) for k in ("front", "up")), 0.01)


if __name__ == "__main__":
    unittest.main()
