// The same steps as pilltracker.py: cut out ten regions, ask the network, apply the thresholds.
import * as ort from 'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.1/dist/ort.wasm.bundle.min.mjs';

const SPOTS = ['spot1', 'spot2', 'spot3'];
const COMPARTMENTS = [1, 2, 3, 4, 5, 6, 7].map((i) => 'compartment' + i);
const REGIONS = [...SPOTS, ...COMPARTMENTS];
const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const WIDTH = 640;

// Straighten one quadrilateral, like Image.transform(QUAD, BILINEAR) in Pillow
function crop({ width: w, height: h, data }, corners, size, target, offset) {
  const [tl, bl, br, tr] = corners.map(([x, y]) => [x * w, y * h]);
  const map = [0, 1].map((k) => [tl[k], (tr[k] - tl[k]) / size, (bl[k] - tl[k]) / size, (br[k] - bl[k] - tr[k] + tl[k]) / size / size]);
  let sum = 0, squares = 0;
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const X = x + 0.5, Y = y + 0.5, i = offset + (y * size + x) * 3;
    const [u, v] = map.map((c) => c[0] + c[1] * X + c[2] * Y + c[3] * X * Y);
    if (u < 0 || v < 0 || u >= w || v >= h) continue;
    const u0 = Math.floor(u - 0.5), v0 = Math.floor(v - 0.5), du = u - 0.5 - u0, dv = v - 0.5 - v0;
    const l = Math.max(0, u0), r = Math.min(w - 1, u0 + 1), t = Math.max(0, v0), b = Math.min(h - 1, v0 + 1);
    for (let k = 0; k < 3; k++) {
      const top = data[(t * w + l) * 4 + k] * (1 - du) + data[(t * w + r) * 4 + k] * du;
      const bottom = data[(b * w + l) * 4 + k] * (1 - du) + data[(b * w + r) * 4 + k] * du;
      const z = Math.round(top * (1 - dv) + bottom * dv);
      target[i + k] = z; sum += z; squares += z * z;
    }
  }
  const n = size * size * 3, mean = sum / n;
  return mean >= 6 && mean <= 252 && Math.sqrt(Math.max(0, squares / n - mean * mean)) >= 2; // usable at all?
}

export class PillTracker {
  static async load(folder) {
    const self = new PillTracker();
    ort.env.wasm.numThreads = 1;
    self.info = await (await fetch(folder + 'model.json')).json();
    self.session = await ort.InferenceSession.create(folder + 'model.onnx', { executionProviders: ['wasm'] });
    return self;
  }

  async detect(image, regions) {
    const w = image.naturalWidth || image.videoWidth || image.width, h = image.naturalHeight || image.videoHeight || image.height;
    const scale = Math.min(1, WIDTH / w), canvas = document.createElement('canvas');
    canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
    const pen = canvas.getContext('2d', { willReadFrequently: true });
    pen.drawImage(image, 0, 0, canvas.width, canvas.height);
    const pixels = pen.getImageData(0, 0, canvas.width, canvas.height);
    const { classes, allowed, thresholds, input: { size } } = this.info, step = size * size * 3;
    const crops = new Float32Array(REGIONS.length * step);
    const usable = REGIONS.map((name, i) => crop(pixels, regions[name], size, crops, i * step));
    const out = (await this.session.run({ crops: new ort.Tensor('float32', crops, [REGIONS.length, size, size, 3]) })).probabilities.data;

    const found = {};
    REGIONS.forEach((name, i) => {
      const kind = SPOTS.includes(name) ? 'containers' : 'compartments';
      const p = (c) => out[i * classes.length + classes.indexOf(c)];
      const best = allowed[kind].reduce((a, b) => (p(b) > p(a) ? b : a));
      const sure = usable[i] && best !== 'unusable' && p(best) >= thresholds[kind];
      found[name] = { label: sure ? best : 'unclear', confidence: p(best) };
    });
    const labels = SPOTS.map((s) => found[s].label), containers = {};
    for (const c of ['A', 'B', 'D']) {
      const seen = labels.filter((l) => l === 'container_' + c.toLowerCase()).length;
      containers[c] = seen === 1 ? 'present' : !seen && !labels.includes('unclear') ? 'missing' : 'unclear';
    }
    const compartments = Object.fromEntries(DAYS.map((d, i) => [d, found[COMPARTMENTS[i]].label.replace('compartment_', '')]));
    return { containers, compartments, regions: found };
  }
}

export function draw(canvas, image, regions, result) {
  canvas.width = 1280; canvas.height = Math.round((1280 * image.naturalHeight) / image.naturalWidth);
  const pen = canvas.getContext('2d');
  pen.drawImage(image, 0, 0, canvas.width, canvas.height);
  pen.lineWidth = 4; pen.textAlign = 'center';
  for (const name of REGIONS) {
    const { label } = result.regions[name], small = !SPOTS.includes(name);
    const points = regions[name].map(([x, y]) => [x * canvas.width, y * canvas.height]);
    pen.strokeStyle = pen.fillStyle = label === 'unclear' ? '#78828c' : label.endsWith('empty') ? '#e87722' : '#2f9e68';
    pen.beginPath(); points.forEach((p) => pen.lineTo(...p)); pen.closePath(); pen.stroke();
    const text = { spot_empty: 'missing', unclear: '?' }[label] || label.split('_')[1].replace(/^[abd]$/, (c) => c.toUpperCase());
    pen.font = `600 ${small ? 20 : 28}px system-ui, sans-serif`;
    const x = (points[1][0] + points[2][0]) / 2, y = Math.max(points[1][1], points[2][1]) + 26, w = pen.measureText(text).width + 12;
    pen.fillRect(x - w / 2, y - 20, w, 28); pen.fillStyle = '#fff'; pen.fillText(text, x, y + 2);
  }
}
