// How things leave the cabinet and come back. a: 0 in its place, 1 gone. Returns how far to the front, how far up, and the size.
const clamp = (x) => Math.min(1, Math.max(0, x));
export const soft = (x) => { const t = clamp(x); return t * t * (3 - 2 * t); };

export function way(container, a) {
  // Tablets first go straight up until they are above the rim and beside the open lid, only then to the front.
  // A container is lifted off the shelf a little and leaves to the front, because the next shelf is right above it.
  const up = container ? 0.01 * soft(a / 0.2) + 0.05 * soft((a - 0.75) / 0.25) : 0.075 * soft(a / 0.55);
  const front = container ? 0.2 * soft((a - 0.15) / 0.85) : 0.17 * soft((a - 0.42) / 0.58);
  return { front, up, size: 1 - 0.85 * soft((a - 0.72) / 0.28) };
}
export const lidAngle = (open) => (-100 * Math.PI * soft(open)) / 180;
