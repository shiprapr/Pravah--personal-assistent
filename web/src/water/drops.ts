import * as THREE from 'three';

/** One water droplet flying off the ball. Positions are in the ball's own space (radius 1). */
type Drop = { p: THREE.Vector3; v: THREE.Vector3; r: number; life: number };

/**
 * A pool of droplets. `step()` is called every frame; when `pulse > 0` (the first frame of a
 * spoken syllable) a small splash leaves the ball. A louder syllable throws a bigger splash.
 */
export class Drops {
  readonly list: Drop[];

  constructor(count: number) {
    this.list = Array.from({ length: count }, () => ({
      p: new THREE.Vector3(),
      v: new THREE.Vector3(),
      r: 0,
      life: 0,
    }));
  }

  private spawn(dir: THREE.Vector3, speed: number, radius: number) {
    const d = this.list.find((q) => q.life <= 0);
    if (!d) return; // pool is full: skip this droplet
    d.p.copy(dir).multiplyScalar(1.02);
    d.v.copy(dir).multiplyScalar(speed);
    d.r = radius;
    d.life = 0.9 + Math.random() * 0.7;
  }

  step(dt: number, pulse: number) {
    if (pulse > 0) {
      // splashes leave the upper half, where a wave crest would throw them
      const c = new THREE.Vector3(Math.random() - 0.5, 0.5 + Math.random() * 0.6, Math.random() - 0.5).normalize();
      const n = Math.round(2 + pulse * 6);
      for (let k = 0; k < n; k++) {
        const dir = c
          .clone()
          .add(new THREE.Vector3(Math.random() - 0.5, Math.random() - 0.3, Math.random() - 0.5).multiplyScalar(0.7))
          .normalize();
        this.spawn(dir, 1.1 + Math.random() * 1.6 * pulse, (0.025 + Math.random() * 0.05) * (0.6 + pulse * 0.6));
      }
    }
    for (const q of this.list) {
      if (q.life <= 0) continue;
      q.v.y -= 3.0 * dt; // gravity
      q.v.addScaledVector(q.p, -1.0 * dt); // a soft pull back towards the ball
      q.v.multiplyScalar(1 - 0.4 * dt); // air drag
      q.p.addScaledVector(q.v, dt);
      q.life -= dt;
      if (q.p.length() < 0.99) q.life = 0; // fell back into the water
    }
  }
}
