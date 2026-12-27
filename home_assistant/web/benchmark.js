// The benchmark runs in the app. This only starts it and shows how far it is, and hands some of its images to the view above.
import { T, number } from './texts.js';

const $ = (s) => document.querySelector(`#benchmark ${s}`), text = $('p'), button = $('button'), bar = $('.bar'), fill = $('i');
$('h3').textContent = T.benchmark; bar.setAttribute('aria-label', T.benchmark);
export const watch = { begin() {}, show() {}, end() {} }; // filled by app.js
const calm = matchMedia('(prefers-reduced-motion: reduce)');
let shown = '', live = false, seen = 0;
async function picture(n) {
  try {
    const answer = await fetch('benchmark/shown'), image = new Image();
    if (!answer.ok) return;
    const result = await answer.json();
    image.src = `data:image/jpeg;base64,${result.image}`;
    await image.decode();
    if (live && seen === n) watch.show(result, image);
  } catch (error) { console.error(error); } // the next one follows soon
}
function follow(s) {
  if (s.state === 'running' && !calm.matches) {
    if (!live) { live = true; seen = 0; watch.begin(); }
    if (s.shown && s.shown !== seen) picture(seen = s.shown);
  } else if (live) { live = false; watch.end(); }
}
async function ask(method = 'GET') {
  let s;
  try {
    const answer = await fetch('benchmark', { method });
    if (!answer.ok) throw new Error(answer.status);
    s = await answer.json();
  } catch { text.textContent = shown = T.failed; follow({}); clearTimeout(ask.next); ask.next = setTimeout(ask, 5000); return; }
  const running = s.state === 'running', wrong = s.false_empty + s.false_full + s.container_wrong;
  const line = running ? T.of(number(s.images), number(s.images_total)) : s.state === 'finished' ? T.result(number(s.correct), number(s.regions), number(s.unclear), number(wrong)) : s.state === 'failed' ? T.benchmarkFailed : T.ready;
  if (line !== shown) text.textContent = shown = line;
  fill.style.width = `${s.progress}%`; bar.setAttribute('aria-valuenow', s.progress);
  button.disabled = running; button.textContent = running ? T.running : T.run;
  follow(s);
  clearTimeout(ask.next);
  ask.next = setTimeout(ask, running ? 200 : 5000); // somebody else may start it, for example with the button in Home Assistant
}
button.addEventListener('click', () => ask('POST'));
document.addEventListener('visibilitychange', () => { if (!document.hidden) ask(); });
ask();
