// What the camera sees and how that becomes an answer: a line of light searches the image, a frame snaps around every region,
// and from the chosen one light runs through the network to the answer. Image, answers and the brightness of the neurons are real, only the pace is slowed down.
import { T, percent } from './texts.js';

const clamp = (x) => Math.min(1, Math.max(0, x)), soft = (x) => { const t = clamp(x); return t * t * (3 - 2 * t); }, mix = (a, b, t) => a + (b - a) * t;
const css = (c, a = 1) => `rgba(${c.map(Math.round).join()},${a})`;
const THERE = [63, 224, 207], GONE = [255, 200, 87], UNCLEAR = [205, 220, 225]; // on the image
// Seconds: since the picture was taken, and since light runs into the network
const SEARCH = [0.12, 0.75], FLOW = 0.3, LAYER = 0.2, ANSWER = FLOW + 3 * LAYER, END = ANSWER + 0.3;

export function newView(canvas, calm) {
  const g = canvas.getContext('2d'), photo = document.createElement('canvas'), last = document.createElement('canvas');
  let look = null, regions = null, data = null, began = 0, netBegan = null, before = null, waiting = 0, done = null, given = false, quick = false;
  const clock = () => performance.now() / 1000;

  function paint() {
    waiting = 0;
    const b = canvas.clientWidth, h = canvas.clientHeight, ratio = Math.min(3, devicePixelRatio || 1);
    if (!b || !h || !look) return;
    if (canvas.width !== Math.round(b * ratio) || canvas.height !== Math.round(h * ratio)) { canvas.width = Math.round(b * ratio); canvas.height = Math.round(h * ratio); }
    g.setTransform(ratio, 0, 0, ratio, 0, 0); g.clearRect(0, 0, b, h);
    if (!regions) return;
    const { ink, card, dark, font } = look, light = dark ? [45, 200, 186] : [0, 150, 137], orange = dark ? [255, 170, 70] : [196, 88, 0];
    const now = clock(), t = calm.matches ? 9 : quick ? SEARCH[1] + (now - began) : now - began;
    // Once the line is through and the result is there, the network starts
    if (data && netBegan === null && t >= SEARCH[1]) netBegan = now;
    const n = netBegan === null ? -1 : calm.matches ? 9 : (now - netBegan) * (quick ? 3 : 1);
    const small = b < 440, ph = Math.min(b * (photo.height / photo.width), h * 0.56), pw = ph * (photo.width / photo.height), px = (b - pw) / 2;

    // ---------- Image of the camera
    g.save();
    g.beginPath(); g.roundRect(px, 0, pw, ph, 12); g.clip();
    const fade = quick ? soft((now - began) / 0.2) : 1; // one image turns into the next, without a jump in brightness
    if (fade < 1 && last.width) g.drawImage(last, px, 0, pw, ph);
    g.globalAlpha = fade; g.drawImage(photo, px, 0, pw, ph); g.globalAlpha = 1;
    const search = clamp((t - SEARCH[0]) / (SEARCH[1] - SEARCH[0])), waits = !data && !given && t > SEARCH[1];
    const line = waits ? 0.5 - 0.5 * Math.cos((t - SEARCH[1]) * 3 + Math.PI) : search; // keeps searching until the answer comes
    if (search < 1 || waits) {
      g.fillStyle = css(THERE); g.fillRect(px, line * ph - 1, pw, 2); // only a line, the image keeps its colours
    }
    let from = null;
    for (const [name, corners] of Object.entries(regions)) {
      const xs = corners.map(([x]) => px + x * pw), ys = corners.map(([, y]) => y * ph);
      const l = Math.max(px + 3, Math.min(...xs)), r = Math.min(px + pw - 3, Math.max(...xs)), o = Math.max(3, Math.min(...ys)), u = Math.min(ph - 3, Math.max(...ys)), mx = (l + r) / 2, my = (o + u) / 2;
      const chosen = data?.chosen === name;
      if (chosen) from = { x: mx, y: u };
      if (!data) continue;
      const open = calm.matches ? 1 : quick ? fade : soft((t - SEARCH[0] - (my / ph) * (SEARCH[1] - SEARCH[0])) / 0.16);
      if (!open) continue;
      const { word, kind } = data.regions[name], c = kind === 'there' ? THERE : kind === 'gone' ? GONE : UNCLEAR, k = mix(1.5, 1, open), hw = ((r - l) / 2) * k, hh = ((u - o) / 2) * k, w = Math.min(hw, hh) * 0.55;
      g.globalAlpha = open;
      if (chosen) { g.fillStyle = css(c, 0.16); g.fillRect(mx - hw, my - hh, 2 * hw, 2 * hh); }
      g.strokeStyle = css(c); g.lineWidth = chosen ? 3.5 : 2; g.lineCap = g.lineJoin = 'round';
      g.beginPath();
      for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { const x = mx + sx * hw, y = my + sy * hh; g.moveTo(x - sx * w, y); g.lineTo(x, y); g.lineTo(x, y - sy * w); }
      g.stroke();
      let s = Math.min(16, pw / 32);
      g.font = `500 ${s}px ${font}`;
      s = Math.max(6, s * Math.min(1, (r - l) / (g.measureText(word).width + s * 0.7))); // no wider than its region
      g.font = `500 ${s}px ${font}`; g.textAlign = 'center'; g.textBaseline = 'middle';
      const tw = g.measureText(word).width + s * 0.7, ty = Math.min(ph - s, my + hh - s * 0.2);
      g.fillStyle = css(c); g.beginPath(); g.roundRect(mx - tw / 2, ty - s * 0.68, tw, s * 1.36, s * 0.4); g.fill();
      g.fillStyle = '#0e2a30'; g.fillText(word, mx, ty + s * 0.05);
      g.globalAlpha = 1;
    }
    g.restore();

    // ---------- Network
    const size = Math.min(small ? 27 : 40, (h - ph) * 0.2), fine = small ? 14 : 18, yn = h - fine * 0.7, yw = yn - fine * 0.55 - size * 0.5, top = ph + (h - ph) * 0.14, bottom = yw - size * 0.95, r = Math.min((bottom - top) / 9, small ? 8 : 12) + 1;
    const y = (i) => mix(top, bottom, i / 3), x = (k) => b / 2 + (k - 2) * Math.min(b / 5.4, 104), xw = (k) => b / 2 + (k ? 1 : -1) * Math.min(b / 4.4, 130);
    const on = (i) => soft((n - FLOW - i * LAYER) / 0.22), old = 1 - soft(n < 0 ? t / 0.4 : 1);
    const value = (i, k) => quick && data ? mix(before?.[i][k] ?? 0, data.layers[i][k], on(i)) : (data && n > 0 ? data.layers[i][k] * on(i) : 0) || (before?.[i][k] ?? 0) * old;
    const dot = (X, Y, R) => { g.fillStyle = css(light, 0.35); g.beginPath(); g.arc(X, Y, R * 2.3, 0, 7); g.fill(); g.fillStyle = '#fff'; g.beginPath(); g.arc(X, Y, R, 0, 7); g.fill(); };
    const wire = (x0, y0, x1, y1, power, c, run) => {
      g.strokeStyle = power > 0.03 ? css(c, 0.18 + 0.75 * power) : css(ink, 0.13); g.lineWidth = 1 + 3 * power;
      g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke();
      if (run > 0 && run < 1 && power > 0.08) dot(mix(x0, x1, run), mix(y0, y1, run), 2.2 + 2 * power);
    };
    const winner = data?.answer.winner ?? -1, lit = soft((n - ANSWER) / 0.25), end = data?.answer.kind === 'gone' ? orange : light;
    if (from) for (let k = 0; k < 5; k++) {
      g.strokeStyle = css(light, 0.55 * soft(n / 0.2)); g.lineWidth = 1.75;
      const m = (from.y + y(0)) / 2;
      g.beginPath(); g.moveTo(from.x, from.y); g.bezierCurveTo(from.x, m, x(k), m, x(k), y(0)); g.stroke();
      for (let j = 0; j < 3; j++) {
        const s = n / FLOW - j * 0.2; if (s <= 0 || s >= 1) continue;
        const q = 1 - s, curve = (a, b1, c1, d) => q * q * q * a + 3 * q * q * s * b1 + 3 * q * s * s * c1 + s * s * s * d;
        dot(curve(from.x, from.x, x(k), x(k)), curve(from.y, m, m, y(0)), 3);
      }
    }
    for (let i = 0; i < 2; i++) for (let k = 0; k < 5; k++) for (let m = 0; m < 5; m++) wire(x(k), y(i), x(m), y(i + 1), value(i, k) * value(i + 1, m), light, (n - FLOW - i * LAYER) / LAYER);
    for (let k = 0; k < 5; k++) for (let a = 0; a < 2; a++) wire(x(k), y(2), xw(a), yw - size * 0.75, a === winner ? Math.max(0, data.answer.effect[k]) * lit : 0, end, a === winner ? (n - FLOW - 2 * LAYER) / LAYER : 0);
    for (let i = 0; i < 3; i++) for (let k = 0; k < 5; k++) {
      const v = value(i, k), X = x(k), Y = y(i);
      if (v > 0.2) { const R = r * (1.6 + v * 1.3), s = g.createRadialGradient(X, Y, r * 0.8, X, Y, R); s.addColorStop(0, css(light, 0.55 * v)); s.addColorStop(1, css(light, 0)); g.fillStyle = s; g.beginPath(); g.arc(X, Y, R, 0, 7); g.fill(); }
      // Off: pale like the card. On: strong, the strongest with a bright core
      const off = card.map((c, j) => mix(c, ink[j], 0.08));
      g.fillStyle = css(off.map((c, j) => mix(c, light[j], clamp(v / 0.75)))); g.beginPath(); g.arc(X, Y, r, 0, 7); g.fill();
      g.strokeStyle = v > 0.2 ? css(light) : css(ink, 0.25); g.lineWidth = 1.5; g.stroke();
      if (v > 0.6) { g.fillStyle = `rgba(255,255,255,${(v - 0.6) * 2.2})`; g.beginPath(); g.arc(X, Y, r * 0.45, 0, 7); g.fill(); }
    }
    g.textAlign = 'center'; g.textBaseline = 'middle';
    (data?.answer.words ?? []).forEach((w, a) => {
      const own = a === winner ? lit : 0;
      g.font = `500 ${size * (0.72 + 0.28 * own)}px ${font}`;
      g.fillStyle = own ? css(end, 0.3 + 0.7 * own) : css(ink, 0.4);
      g.fillText(w, xw(a), yw);
      // Every answer gets its number, even if none is good enough. The rest up to 100 belongs to classes that are not shown here
      if (lit) { g.font = `${own ? 500 : 400} ${fine}px ${font}`; g.fillStyle = css(ink, 0.85 * lit); g.fillText(percent(data.answer.values[a]), xw(a), yn); }
    });
    if (n >= ANSWER && done) { const f = done; done = null; f(); }
    if (t < SEARCH[1] || waits || (data && n < END)) next();
  }
  const next = () => { waiting ||= requestAnimationFrame(paint); };
  new ResizeObserver(next).observe(canvas);
  document.fonts?.ready.then(next);
  return {
    colours(c) { look = c; next(); },
    // The camera takes a picture. benchmark: an image of the benchmark, its result follows at once and everything goes faster
    take(image, corners, benchmark = false) {
      quick = benchmark;
      if (quick) { last.width = photo.width; last.height = photo.height; if (photo.width) last.getContext('2d').drawImage(photo, 0, 0); }
      photo.width = image.width; photo.height = image.height; photo.getContext('2d').drawImage(image, 0, 0);
      before = data?.layers ?? null; regions = corners; data = null; netBegan = null; done = null; given = false; began = clock();
      next();
    },
    // The result for this picture. ready: once the answer is lit
    show(result, ready) {
      data = result; done = ready;
      const { regions: r, chosen, answer } = result;
      canvas.setAttribute('aria-label', `${T.picture} ${Object.values(r).map((s) => `${s.name}: ${s.word}`).join(', ')}. ${r[chosen].name}: ${answer.words.map((w, i) => `${w} ${percent(answer.values[i])}`).join(', ')}`);
      if (document.hidden) { done(); done = null; }
      next();
    },
    stop() { given = true; next(); }, // no result will come
  };
}
