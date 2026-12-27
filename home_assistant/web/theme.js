// The page runs inside Home Assistant and on the same address, so it can read the theme that is in use there.
const NAMES = { '--text': 'primary-text-color', '--text-2': 'secondary-text-color', '--card': 'ha-card-background,card-background-color', '--page': 'primary-background-color', '--accent': 'primary-color', '--line': 'divider-color', '--radius': 'ha-card-border-radius', '--font': 'ha-font-family-body' };
let home = null;
try { home = parent !== window && parent.document.querySelector('home-assistant') ? parent.document.documentElement : null; } catch { /* another address */ }

export const language = (home?.lang || navigator.language).startsWith('de') ? 'de' : 'en';
document.documentElement.lang = language;

export function theme(changed) {
  const apply = () => {
    if (home) {
      const style = parent.getComputedStyle(home);
      for (const [mine, theirs] of Object.entries(NAMES)) {
        const value = theirs.split(',').map((n) => style.getPropertyValue(`--${n}`).trim()).find(Boolean);
        if (value) document.documentElement.style.setProperty(mine, value);
      }
    }
    changed(colours());
  };
  if (home) new MutationObserver(apply).observe(home, { attributes: true, attributeFilter: ['style', 'class'] });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', apply);
  apply();
}

// Colours for the drawing, as [r, g, b]
function colours() {
  const pen = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgb = (name) => { pen.clearRect(0, 0, 1, 1); pen.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); pen.fillRect(0, 0, 1, 1); return [...pen.getImageData(0, 0, 1, 1).data.slice(0, 3)]; };
  const card = rgb('--card'), dark = card[0] * 0.3 + card[1] * 0.59 + card[2] * 0.11 < 128;
  return { dark, card, ink: rgb('--text'), font: getComputedStyle(document.documentElement).getPropertyValue('--font') };
}

// Shown inside a dashboard, the page asks Home Assistant to leave out its own title bar and sidebar.
if (home && parent !== top) parent.postMessage({ type: 'home-assistant/subscribe-properties', kioskMode: true }, location.origin);
