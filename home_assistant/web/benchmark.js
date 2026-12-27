// The benchmark runs in the app. This only starts it and shows how far it is.
import { T, number } from './texts.js';

const $ = (s) => document.querySelector(`#benchmark ${s}`), text = $('p'), button = $('button'), bar = $('.bar'), fill = $('i');
$('h3').textContent = T.benchmark; bar.setAttribute('aria-label', T.benchmark);
let shown = '';
async function ask(method = 'GET') {
  let s;
  try {
    const answer = await fetch('benchmark', { method });
    if (!answer.ok) throw new Error(answer.status);
    s = await answer.json();
  } catch { text.textContent = T.failed; setTimeout(ask, 5000); return; }
  const running = s.state === 'running', wrong = s.false_empty + s.false_full + s.container_wrong;
  const line = running ? T.of(number(s.images), number(s.images_total)) : s.state === 'finished' ? T.result(number(s.correct), number(s.regions), number(s.unclear), number(wrong)) : s.state === 'failed' ? T.benchmarkFailed : T.ready;
  if (line !== shown) text.textContent = shown = line;
  fill.style.width = `${s.progress}%`; bar.setAttribute('aria-valuenow', s.progress);
  button.disabled = running; button.textContent = running ? T.running : T.run;
  clearTimeout(ask.next);
  ask.next = setTimeout(ask, running ? 400 : 5000); // somebody else may start it, for example with the button in Home Assistant
}
button.addEventListener('click', () => ask('POST'));
document.addEventListener('visibilitychange', () => { if (!document.hidden) ask(); });
ask();
