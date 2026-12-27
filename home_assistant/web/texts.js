import { language } from './theme.js';

const EN = {
  days: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
  container: (c) => `Container ${c}`,
  start: 'Take something out.', loading: 'The cabinet is loading.', looks: 'The camera takes a look.', failed: 'The app does not answer.', noGraphics: 'This browser cannot show the 3D cabinet.',
  take: (n) => `Take out ${n}`, put: (n) => `Put back ${n}`,
  full: 'full', empty: 'empty', present: 'there', missing: 'missing', unclear: 'unclear',
  is: (n, w) => `${n} is ${w}.`, wrong: (n, c) => `${n}: this is container ${c}.`,
  network: 'The network, trained from scratch', facts: { parameters: 'parameters', layers: 'convolutions', bytes: 'file size', images: 'rendered images', pixels: 'pixels per crop' },
  note: 'Simplified view. The real network is much larger.',
  over: 'over', under: 'under', picture: 'Camera image.',
  benchmark: 'Benchmark', run: 'Start', running: 'Running', ready: '120 images with known answers', of: (a, b) => `Image ${a} of ${b}`, benchmarkFailed: 'The benchmark stopped with an error.',
  result: (right, all, unclear, wrong) => `${right} of ${all} right, ${unclear} unclear, ${wrong} wrong`,
};
const DE = {
  days: ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'],
  container: (c) => `Dose ${c}`,
  start: 'Nimm etwas heraus.', loading: 'Der Schrank lädt.', looks: 'Die Kamera schaut nach.', failed: 'Die App antwortet nicht.', noGraphics: 'Dieser Browser kann den 3D-Schrank nicht zeigen.',
  take: (n) => `${n} herausnehmen`, put: (n) => `${n} zurücklegen`,
  full: 'voll', empty: 'leer', present: 'da', missing: 'fehlt', unclear: 'unklar',
  is: (n, w) => (w === 'fehlt' ? `${n} fehlt.` : `${n} ist ${w}.`), wrong: (n, c) => `${n}: Hier steht Dose ${c}.`,
  network: 'Unser Netz, von Grund auf selbst trainiert', facts: { parameters: 'Parameter', layers: 'Faltungsschichten', bytes: 'Dateigröße', images: 'gerenderte Bilder', pixels: 'Pixel je Ausschnitt' },
  note: 'Vereinfachte Darstellung. Das echte Netz ist viel größer.',
  over: 'über', under: 'unter', picture: 'Bild der Schrankkamera.',
  benchmark: 'Prüflauf', run: 'Starten', running: 'Läuft', ready: '120 Bilder mit bekannter Lösung', of: (a, b) => `Bild ${a} von ${b}`, benchmarkFailed: 'Der Prüflauf ist abgebrochen.',
  result: (right, all, unclear, wrong) => `${right} von ${all} richtig, ${unclear} unklar, ${wrong} falsch`,
};
export const T = language === 'de' ? DE : EN;
export const number = (x, digits = 0) => x.toLocaleString(language, { minimumFractionDigits: digits, maximumFractionDigits: digits });
// The network is never quite certain, so it says "over 99.9" instead of 100.0
export function percent(p) {
  const x = Math.round(p * 1000);
  return `${x >= 1000 ? `${T.over} ${number(99.9, 1)}` : x <= 0 ? `${T.under} ${number(0.1, 1)}` : number(x / 10, 1)}${language === 'de' ? '\u00a0' : ''}%`;
}
