// The camera under the top of the cabinet. Metres inside the cabinet: x along the wall, y away from the wall, z up.
import * as THREE from 'three';

const WIDTH = 640, HEIGHT = 426, POSITION = [0, 0.12, 0.49], TARGET = [-0.06, 0.09, 0.1], ANGLE = 88; // horizontal angle of view in degrees
const WALL = 0.175; // the back wall is that far behind the middle of the cabinet
export const PITCH = 0.0465, SPOTS = [0.08, -0.062, -0.195];
// Centre and half size of the ten regions the network looks at
const REGIONS = {
  ...Object.fromEntries(SPOTS.map((x, i) => [`spot${i + 1}`, [x, 0.044, 0.262, 0.049, 0.038]])),
  ...Object.fromEntries(Array.from({ length: 7 }, (_, i) => [`compartment${i + 1}`, [0.0695 - i * PITCH, 0.136, 0.046, 0.0245, 0.047]])),
};

export function newCamera(renderer, scene, cabinet) {
  const toWorld = (x, y, z) => cabinet.localToWorld(new THREE.Vector3(WALL - y, z, -x));
  cabinet.updateWorldMatrix(true, false);
  const camera = new THREE.PerspectiveCamera((2 * Math.atan((Math.tan((ANGLE * Math.PI) / 360) * HEIGHT) / WIDTH) * 180) / Math.PI, WIDTH / HEIGHT, 0.004, 20);
  camera.position.copy(toWorld(...POSITION));
  camera.up.copy(toWorld(0, -1, 0)).sub(toWorld(0, 0, 0)); // the back wall is at the top of the image
  camera.lookAt(toWorld(...TARGET));
  camera.updateMatrixWorld(true);
  const regions = Object.fromEntries(Object.entries(REGIONS).map(([name, [x, y, z, a, b]]) => [name,
    [[1, -1], [1, 1], [-1, 1], [-1, -1]].map(([u, v]) => { const p = toWorld(x + u * a, y + v * b, z).project(camera); return [(p.x + 1) / 2, (1 - p.y) / 2]; })]));
  const canvas = Object.assign(document.createElement('canvas'), { width: WIDTH, height: HEIGHT }), floor = new THREE.Color(0xb9aa96);
  return {
    regions, toWorld,
    // Draws the view of the camera into its own canvas. The page is drawn again right after, so nothing flickers.
    take(hidden) {
      const size = renderer.getSize(new THREE.Vector2()), ratio = renderer.getPixelRatio(), tone = renderer.toneMapping;
      hidden.visible = false; scene.background = floor; renderer.toneMapping = THREE.NoToneMapping;
      renderer.setPixelRatio(1); renderer.setSize(WIDTH, HEIGHT, false);
      renderer.render(scene, camera);
      canvas.getContext('2d').drawImage(renderer.domElement, 0, 0);
      renderer.setPixelRatio(ratio); renderer.setSize(size.x, size.y, false);
      hidden.visible = true; scene.background = null; renderer.toneMapping = tone;
      return canvas;
    },
  };
}
