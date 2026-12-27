// The cabinet: a click takes something out or puts it back. Then the camera takes a picture, the network in the app judges it, and the page shows what it saw.
import * as THREE from 'three';
import { GLTFLoader } from './three/GLTFLoader.js';
import { RoomEnvironment } from './three/RoomEnvironment.js';
import { newCamera, PITCH, SPOTS } from './camera.js';
import { newView } from './view.js';
import { theme } from './theme.js';
import { T, number } from './texts.js';
import { soft, way, lidAngle } from './motion.js';
import { watch } from './benchmark.js';

const $ = (s) => document.querySelector(s), stage = $('#stage'), canvas = stage.querySelector('canvas'), title = $('#net h2'), tip = $('#tip'), list = $('#parts'), facts = $('#facts');
const calm = matchMedia('(prefers-reduced-motion: reduce)'), view = newView($('#net canvas'), calm);
const LETTERS = ['A', 'B', 'D'], DEG = Math.PI / 180;
theme(view.colours);
title.textContent = T.loading;
$('#note').textContent = T.note;

try { await start(); } catch (error) { console.error(error); title.textContent = T.noGraphics; }

async function start() {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: false });
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  const scene = new THREE.Scene(), generator = new THREE.PMREMGenerator(renderer);
  scene.environment = generator.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.3;
  generator.dispose();
  const sun = new THREE.DirectionalLight(0xffecd2, 1.7);
  sun.position.set(-3, 3.2, 1.6); sun.target.position.set(0, 0.2, 0); sun.castShadow = true;
  sun.shadow.mapSize.setScalar(2048); sun.shadow.normalBias = 0.003; sun.shadow.radius = 3;
  Object.assign(sun.shadow.camera, { left: -0.6, right: 0.6, top: 0.6, bottom: -0.6, near: 1, far: 8 });
  scene.add(new THREE.HemisphereLight(0xe6f2ff, 0xe9dcc8, 1.35), sun, sun.target);

  const cabinet = (await new GLTFLoader().loadAsync('cabinet.glb')).scene, part = (name) => cabinet.getObjectByName(name);
  scene.add(cabinet);
  // Monday and Tuesday are empty in the model. They get the tablets of Wednesday.
  for (const i of [1, 2]) { const copy = part('tablets_3').clone(); copy.name = `tablets_${i}`; copy.position.z -= (3 - i) * PITCH; part('organizer').add(copy); }
  cabinet.traverse((o) => { if (o.isMesh) o.castShadow = o.receiveShadow = !o.material.transparent; });

  const camera = newCamera(renderer, scene, cabinet), eye = new THREE.PerspectiveCamera(24, 1, 0.05, 20);
  const things = [...LETTERS.map((c) => ({ letter: c, region: `spot${LETTERS.indexOf(c) + 1}`, name: T.container(c), object: part(`container_${c.toLowerCase()}`) })),
    ...T.days.map((name, i) => ({ day: i, region: `compartment${i + 1}`, name, object: part(`tablets_${i + 1}`), lid: part(`lid_${i + 1}`) }))]
    .map((d, i) => ({ ...d, index: i, in: true, t: 1, open: 0, place: d.object.position.clone(), size: d.object.scale.clone() }));

  // ---------- Frame around the part the network is showing
  const frame = new THREE.Group(), paint = new THREE.MeshBasicMaterial({ color: 0x1fb5a8, toneMapped: false, depthTest: false, transparent: true });
  for (let i = 0; i < 4; i++) { const m = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), paint); m.renderOrder = 20; frame.add(m); }
  cabinet.add(frame);
  function mark(d) {
    const [x, y, a, b, z] = d.letter ? [SPOTS[d.index], 0.044, 0.05, 0.04, 0.176] : [0.0695 - d.day * PITCH, 0.136, 0.0232, 0.047, 0.05], w = 0.0065;
    frame.children.forEach((m, i) => { const across = i < 2, s = i % 2 ? 1 : -1; m.position.set(0.175 - y - (across ? s * b : 0), z, -x - (across ? 0 : s * a)); m.scale.set(across ? w : 2 * b + w, 0.001, across ? 2 * a + w : w); });
  }

  // ---------- Taking out and putting back
  function pose(d) {
    const { front, up, size } = way(!!d.letter, 1 - d.t);
    d.object.visible = d.t > 0;
    d.object.position.copy(d.place); d.object.position.x -= front; d.object.position.y += up;
    d.object.scale.copy(d.size).multiplyScalar(size);
    d.lid?.rotation.set(0, 0, lidAngle(d.open));
  }
  // One step of the movement. First the lid opens, then the tablets leave. The other way round when they come back.
  function move(d, dt) {
    const step = calm.matches ? 1 : dt / (paused ? 0.2 : !d.lid || d.open === 1 ? 0.7 : 0.45), to = (x, goal) => (x < goal ? Math.min(goal, x + step) : Math.max(goal, x - step)), goal = d.in ? 1 : 0;
    if (d.lid && !d.in && d.open < 1) d.open = to(d.open, 1);
    else if (d.t !== goal) d.t = to(d.t, goal);
    else if (d.lid && d.in && d.open > 0) d.open = to(d.open, 0);
    else return false;
    pose(d);
    return true;
  }
  const label = (d) => (d.in ? T.take : T.put)(d.name);
  let chosen = things[3 + ((new Date().getDay() + 6) % 7)], stale = true, touched = false, round = 0, paused = null; // paused: what was in the cabinet before the benchmark
  function press(d) {
    if (paused) return;
    chosen = d; d.in = !d.in; stale = touched = true;
    d.button.textContent = label(d);
    title.textContent = T.looks;
    mark(d); hint(null); draw();
  }

  // ---------- Judging
  async function judge() {
    const mine = ++round, shown = chosen, picture = camera.take(frame);
    stale = false;
    view.take(picture, camera.regions);
    try {
      const answer = await fetch('look', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ image: picture.toDataURL('image/jpeg', 0.92).split(',')[1], regions: camera.regions, show: shown.region }) });
      if (!answer.ok) throw new Error(answer.status);
      const result = await answer.json();
      if (mine === round) show(result, shown);
    } catch (error) {
      console.error(error);
      if (mine === round) { title.textContent = T.failed; view.stop(); }
    }
  }
  function word(found) {
    if (found === 'unclear') return [T.unclear, 'unclear'];
    const known = { compartment_full: [T.full, 'there'], compartment_empty: [T.empty, 'gone'], spot_empty: [T.missing, 'gone'] }[found];
    return known ?? [T.container(found.slice(-1).toUpperCase()), 'there'];
  }
  function show(result, d, always = false) {
    const found = result.regions[d.region].label, own = d.letter && `container_${d.letter.toLowerCase()}`;
    // If the network sees another container here, its name stands there instead
    const first = d.letter ? (found.startsWith('container_') ? found : own) : 'compartment_full', classes = [first, d.letter ? 'spot_empty' : 'compartment_empty'];
    const words = [d.letter ? (first === own ? T.present : word(first)[0]) : T.full, word(classes[1])[0]], winner = classes.indexOf(found);
    const say = () => {
      title.textContent = !touched && !always ? T.start : winner === 0 && first !== own && d.letter ? T.wrong(d.name, first.slice(-1).toUpperCase()) : T.is(d.name, winner < 0 ? T.unclear : words[winner]);
    };
    if (always) say(); // the title belongs to the image that is there now
    view.show({
      chosen: d.region, layers: result.layers, regions: Object.fromEntries(things.map((e) => { const [w, kind] = word(result.regions[e.region].label); return [e.region, { word: w, kind, name: e.name }]; })),
      answer: { words, winner, kind: word(found)[1], values: classes.map((c) => result.probabilities[c]), effect: winner < 0 ? [0, 0, 0, 0, 0] : result.effect[found] },
    }, say);
  }

  // ---------- While the benchmark runs, the page shows some of its images and what the network said about them
  function pause() {
    if (paused) return;
    paused = { inside: things.map((d) => d.in), chosen };
    round++; stale = false; hint(null);
    for (const d of things) d.button.disabled = true;
    title.setAttribute('aria-live', 'off');
  }
  watch.begin = pause;
  watch.show = (seen, image) => {
    pause();
    for (const d of things) d.in = d.letter ? seen.truth.containers[d.letter] : seen.truth.compartments[d.day] === 'full';
    chosen = things.find((d) => d.region === seen.show);
    mark(chosen); draw();
    view.take(image, seen.corners, true);
    show(seen, chosen, true);
  };
  watch.end = () => {
    if (!paused) return;
    things.forEach((d, i) => { d.in = paused.inside[i]; d.button.disabled = false; d.button.textContent = label(d); });
    chosen = paused.chosen; paused = null; stale = true;
    title.removeAttribute('aria-live');
    title.textContent = touched ? T.looks : T.start;
    mark(chosen); draw();
  };

  // ---------- Pointer and keyboard
  const ray = new THREE.Raycaster(), box = new THREE.Box3(), hit = new THREE.Vector3(), mouse = new THREE.Vector2();
  function under(event) {
    if (paused) return null;
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(mouse.set(((event.clientX - r.left) / r.width) * 2 - 1, 1 - ((event.clientY - r.top) / r.height) * 2), eye);
    let near = null, far = Infinity;
    for (const d of things) {
      const [x, y, a, b, low, high] = d.letter ? [SPOTS[d.index], 0.044, 0.055, 0.045, 0.17, 0.275] : [0.0695 - d.day * PITCH, 0.136, 0.0232, 0.05, 0.015, 0.055];
      box.makeEmpty().expandByPoint(camera.toWorld(x - a, y - b, low)).expandByPoint(camera.toWorld(x + a, y + b, high));
      if (ray.ray.intersectBox(box, hit) && hit.distanceTo(ray.ray.origin) < far) { far = hit.distanceTo(ray.ray.origin); near = d; }
    }
    return near;
  }
  function hint(d) {
    tip.hidden = !d;
    canvas.classList.toggle('over', !!d);
    if (!d) return;
    const [x, y, z] = d.letter ? [SPOTS[d.index], 0.044, 0.275] : [0.0695 - d.day * PITCH, 0.136, 0.055], p = camera.toWorld(x, y, z).project(eye), w = canvas.clientWidth;
    tip.textContent = label(d);
    tip.style.top = `${canvas.offsetTop + ((1 - p.y) / 2) * canvas.clientHeight}px`;
    tip.style.left = `${Math.min(w - tip.offsetWidth / 2 - 8, Math.max(tip.offsetWidth / 2 + 8, ((p.x + 1) / 2) * w))}px`;
  }
  canvas.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse') hint(under(e)); });
  canvas.addEventListener('pointerleave', () => hint(null));
  canvas.addEventListener('click', (e) => { const d = under(e); if (d) press(d); });
  for (const d of things) {
    d.button = Object.assign(document.createElement('button'), { type: 'button', textContent: label(d) });
    d.button.addEventListener('click', () => press(d));
    d.button.addEventListener('focus', () => { if (d.button.matches(':focus-visible')) hint(d); });
    d.button.addEventListener('blur', () => hint(null));
    list.append(Object.assign(document.createElement('li'), {})); list.lastChild.append(d.button);
  }

  // ---------- Drawing, only while something moves
  let waiting = 0, last = 0;
  function draw() { waiting ||= requestAnimationFrame(tick); }
  function tick(now) {
    waiting = 0;
    const dt = Math.min(0.05, (now - last) / 1000 || 0.016), moving = things.map((d) => move(d, dt)).some(Boolean);
    last = now;
    if (stale && !moving && !paused) judge();
    renderer.render(scene, eye);
    if (moving) draw();
  }
  const { min, max } = new THREE.Box3().setFromObject(part('body')), outline = [min, max].flatMap((x) => [min, max].flatMap((y) => [min, max].map((z) => new THREE.Vector3(x.x, y.y, z.z))));
  // As close as possible with the whole cabinet in the picture
  function frameCabinet(w, h, top) {
    canvas.style.top = `${top}px`; canvas.style.height = `${h}px`;
    renderer.setSize(w, h, false);
    eye.aspect = w / h;
    eye.clearViewOffset();
    let near = 0.5, far = 8, seen;
    for (let i = 0; i < 20; i++) {
      const r = (near + far) / 2, up = (w < 480 ? 70 : 62) * DEG;
      eye.position.set(-r * Math.sin(up), 0.24 + r * Math.cos(up), 0);
      eye.lookAt(0, 0.24, 0);
      eye.updateProjectionMatrix(); eye.updateMatrixWorld(true);
      seen = new THREE.Box2().setFromPoints(outline.map((p) => p.clone().project(eye)));
      if (seen.max.x - seen.min.x < 2 - 48 / w && seen.max.y - seen.min.y < 2 - 48 / h) far = r; else near = r;
    }
    eye.setViewOffset(w, h, ((seen.min.x + seen.max.x) / 4) * w, (-(seen.min.y + seen.max.y) / 4) * h, w, h);
  }
  function fit() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    frameCabinet(w, h, 0);
    if (!facts.hidden) {
      // The box lies on the top board if it fits between its edges, otherwise the cabinet makes room for it
      facts.className = ''; facts.style.cssText = '';
      const corner = (x, z) => { const p = new THREE.Vector3(x, max.y, z).project(eye); return [((p.x + 1) / 2) * w, ((1 - p.y) / 2) * h]; };
      const [left, back] = corner(max.x, min.z), [right] = corner(max.x, max.z), [wide, front] = corner(min.x, min.z);
      if (facts.offsetWidth < Math.abs(right - left) + Math.abs(wide - left) - 24 && facts.offsetHeight < front - back - 12) facts.style.cssText = `left: ${(left + right) / 2}px; top: ${(back + front) / 2}px`;
      else { facts.className = 'above'; const room = facts.offsetTop + facts.offsetHeight; frameCabinet(w, h - room, room); }
    }
    draw();
  }
  for (const d of things) pose(d);
  mark(chosen);
  new ResizeObserver(fit).observe(stage);
  fit();
  canvas.addEventListener('webglcontextrestored', draw);

  // The numbers of the network come from the app, which reads them from the model
  const known = await fetch('network').then((a) => a.json());
  for (const [name, words] of Object.entries(T.facts)) {
    const row = document.createElement('div');
    row.append(Object.assign(document.createElement('dt'), { textContent: words }), Object.assign(document.createElement('dd'), { textContent: name === 'bytes' ? `${number(Math.round(known.bytes / 1000))}\u00a0KB` : number(known[name]) }));
    facts.querySelector('dl').append(row);
  }
  facts.hidden = false;
  fit();
}
