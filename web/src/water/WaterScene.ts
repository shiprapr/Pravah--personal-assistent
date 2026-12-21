import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { Drops } from './drops';
import { NOISE } from './noise';

/** What the agent is doing, as LiveKit reports it (plus our own "off" before a call). */
export type BallState = 'off' | 'connecting' | 'initializing' | 'idle' | 'listening' | 'thinking' | 'speaking';

/** Returns 4 loudness bands (low to high, each 0..1), or null when there is no track. */
export type BandSource = () => number[] | null;

const ZERO = [0, 0, 0, 0];
const ease = (k: number, dt: number) => 1 - Math.exp(-dt * k); // frame-rate independent smoothing

/**
 * The full-screen water scene: the deep-sea video as the background, and a transparent
 * water ball in front of it. The ball is a sphere whose surface is pushed in and out by
 * noise in the vertex shader; its glass-like look comes from three.js "transmission",
 * which refracts whatever is behind it (here: the video).
 */
export class WaterScene {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(32, 1, 0.1, 50);
  private video: HTMLVideoElement;
  private videoTex: THREE.VideoTexture;
  private U = {
    uTime: { value: 0 },
    uTide: { value: 0 },
    uRipple: { value: 0 },
    uThink: { value: 0 },
    uListen: { value: 0 },
  };
  private holder = new THREE.Group(); // moved/scaled for the layout (centre, or up when chat is open)
  private ball: THREE.Mesh;
  private dropMesh: THREE.InstancedMesh;
  private drops = new Drops(48);
  private raf = 0;
  private last = performance.now();
  private t = 0;
  private spin = 0;
  private bands = [0, 0, 0, 0]; // smoothed loudness bands that drive the waves
  private w = { listen: 0, think: 0, speak: 0 }; // smoothed state weights
  private env = { fast: 0, slow: 0, lastPulse: 0 }; // syllable detector
  private layout = { y: 0.24, size: 0.8, ty: 0.24, tsize: 0.8 };
  private brightness = { now: 1, target: 1 };
  private fallbackBg = new THREE.Color(0x05243d); // used until (or if) the video can play
  private videoReady = false; // latched: a loop restart briefly drops readyState, don't flash blue

  state: BallState = 'off';
  agentBands: BandSource = () => null;
  micBands: BandSource = () => null;

  constructor(private canvas: HTMLCanvasElement, video: HTMLVideoElement) {
    this.video = video;
    const r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
    r.setPixelRatio(Math.min(window.devicePixelRatio, 1.5)); // full retina resolution costs too much GPU
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.15;
    this.renderer = r;

    this.camera.position.set(0, 0, 5.2);
    const pmrem = new THREE.PMREMGenerator(r);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture; // soft studio reflections

    // the video is the scene background, so the transmission pass can refract it through the ball
    this.videoTex = new THREE.VideoTexture(video);
    this.videoTex.colorSpace = THREE.SRGBColorSpace;
    this.scene.background = this.videoTex;
    this.scene.backgroundIntensity = 1;

    const key = new THREE.DirectionalLight(0xffffff, 2.2);
    key.position.set(2, 3, 3);
    this.scene.add(key);

    const mat = new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      transmission: 1, // fully see-through, like water
      thickness: 1.0,
      roughness: 0,
      ior: 1.33, // refractive index of water
      dispersion: 4, // a little rainbow at the edges
      attenuationColor: new THREE.Color(0x9adcf8),
      attenuationDistance: 6,
      clearcoat: 1,
      clearcoatRoughness: 0,
      envMapIntensity: 1.8,
      specularIntensity: 1.3,
    });
    const U = this.U;
    mat.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, U);
      sh.vertexShader = sh.vertexShader
        .replace(
          '#include <common>',
          `#include <common>
uniform float uTime,uTide,uRipple,uThink,uListen;
${NOISE}
float disp(vec3 p){
  float t=uTime;
  float d=0.012*snoise(p*2.2+vec3(0.,t*0.35,t*0.2));          // idle ripples
  d+=0.007*sin(p.y*8.0-t*1.6+snoise(p*1.5)*2.0);
  d+=uListen*0.02*snoise(p*4.0+t*1.2);                       // listening: you are talking
  d+=uTide*0.15*snoise(p*1.1+vec3(0.,t*0.9,t*0.4));          // tides: big swells (low voice band)
  d+=uTide*0.07*sin(p.y*4.0-t*5.5+snoise(p*1.6)*2.0);        // rolling waves
  d+=uRipple*0.012*snoise(p*5.0+t*2.6);                      // fine ripples (high voice band)
  d+=uThink*0.03*snoise(vec3(p.x*cos(t)-p.z*sin(t),p.y,p.x*sin(t)+p.z*cos(t))*3.0); // thinking swirl
  return d;
}
vec3 dpos(vec3 p){return p*(1.0+disp(p));}`,
        )
        // recompute the normal from two nearby displaced points, so light follows the waves
        .replace(
          '#include <beginnormal_vertex>',
          `vec3 pn=normalize(position);
vec3 tg=normalize(cross(pn,abs(pn.y)<0.99?vec3(0.,1.,0.):vec3(1.,0.,0.)));
vec3 bt=cross(pn,tg);
vec3 P0=dpos(pn);
vec3 P1=dpos(normalize(pn+tg*0.01));
vec3 P2=dpos(normalize(pn+bt*0.01));
vec3 objectNormal=normalize(cross(P1-P0,P2-P0));
#ifdef USE_TANGENT
vec3 objectTangent=tg;
#endif`,
        )
        .replace('#include <begin_vertex>', 'vec3 transformed=P0;');
    };
    this.ball = new THREE.Mesh(new THREE.IcosahedronGeometry(1, 64), mat);
    this.holder.add(this.ball);

    this.dropMesh = new THREE.InstancedMesh(
      new THREE.SphereGeometry(1, 20, 14),
      new THREE.MeshPhysicalMaterial({
        color: 0xffffff,
        transmission: 1,
        thickness: 0.5,
        roughness: 0,
        ior: 1.33,
        dispersion: 3,
        attenuationColor: new THREE.Color(0x8ad8f8),
        attenuationDistance: 0.8,
        clearcoat: 1,
        envMapIntensity: 2,
      }),
      this.drops.list.length,
    );
    this.holder.add(this.dropMesh);
    this.scene.add(this.holder);

    this.resize();
    window.addEventListener('resize', this.resize);
  }

  /**
   * Where the ball sits. welcome: a bit higher, leaving room for the title below;
   * call: centre; chat: small at the top, like the starter's visualizer tile.
   */
  setLayout(mode: 'welcome' | 'call' | 'chat') {
    const L = { welcome: [0.24, 0.8], call: [0.08, 1], chat: [0.7, 0.34] }[mode];
    this.layout.ty = L[0];
    this.layout.tsize = L[1];
  }

  /** 1 = deep (default), higher = brighter "shallow water" theme. */
  setBrightness(b: number) {
    this.brightness.target = b;
  }

  start() {
    this.last = performance.now();
    const loop = (now: number) => {
      this.raf = requestAnimationFrame(loop);
      const dt = Math.min(0.05, (now - this.last) / 1000);
      this.last = now;
      this.frame(dt);
    };
    this.raf = requestAnimationFrame(loop);
  }

  /** Render one frame. Public so a test can step it without the animation loop. */
  frame(dt: number) {
    this.t += dt;
    const t = this.t;
    const s = this.state;

    // 1. smooth the state weights so changes blend instead of jumping
    const tgt = {
      listen: s === 'listening' ? 1 : 0,
      think: s === 'thinking' || s === 'connecting' || s === 'initializing' ? 1 : 0,
      speak: s === 'speaking' ? 1 : 0,
    };
    for (const k of ['listen', 'think', 'speak'] as const) this.w[k] += (tgt[k] - this.w[k]) * ease(4, dt);

    // 2. loudness: Pravah's voice drives the tides; your mic only adds small ripples while listening
    const a = this.agentBands() ?? ZERO;
    const m = this.micBands() ?? ZERO;
    const k = [7, 11, 18, 26];
    for (let i = 0; i < 4; i++) {
      const raw = a[i] + m[i] * 0.35 * this.w.listen;
      this.bands[i] += (raw - this.bands[i]) * ease(k[i], dt);
    }

    // 3. syllable detector: a sudden rise in Pravah's loudness starts a splash
    let pulse = 0;
    const level = (a[0] + a[1] + a[2]) / 3;
    this.env.fast += (level - this.env.fast) * ease(30, dt);
    this.env.slow += (level - this.env.slow) * ease(4, dt);
    if (this.env.fast > 0.14 && this.env.fast - this.env.slow > 0.07 && t - this.env.lastPulse > 0.14) {
      pulse = Math.min(1, this.env.fast * 1.4);
      this.env.lastPulse = t;
    }

    // 4. feed the shader
    const U = this.U;
    U.uTime.value = t;
    U.uTide.value = this.bands[0] * 0.65 + this.bands[1] * 0.3;
    U.uRipple.value = this.bands[2] + this.bands[3] * 0.8;
    U.uThink.value = this.w.think;
    U.uListen.value = this.w.listen;

    this.spin += dt * (0.12 + this.w.think * 1.1);
    this.ball.rotation.y = this.spin;
    this.ball.rotation.x = Math.sin(t * 0.3) * 0.08;
    this.ball.scale.setScalar(1 + Math.sin(t * 1.1) * 0.012 + U.uTide.value * 0.04);

    // 5. layout: ease towards the target position and size
    const L = this.layout;
    L.y += (L.ty - L.y) * ease(5, dt);
    L.size += (L.tsize - L.size) * ease(5, dt);
    const halfH = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)) * this.camera.position.z;
    const halfW = halfH * this.camera.aspect;
    const radius = Math.min(halfH * 0.5, halfW * 0.72) * L.size; // ~half the screen height, narrower on phones
    this.holder.scale.setScalar(radius);
    this.holder.position.y = L.y * halfH;

    const B = this.brightness;
    B.now += (B.target - B.now) * ease(3, dt);
    this.scene.backgroundIntensity = B.now;
    if (!this.videoReady && this.video.readyState >= 2) this.videoReady = true;
    this.scene.background = this.videoReady ? this.videoTex : this.fallbackBg;
    this.renderer.toneMappingExposure = 1.15 * (0.85 + 0.15 * B.now);

    // 6. droplets: one instanced mesh, each droplet stretched along its velocity
    this.drops.step(dt, pulse);
    const m4 = this.m4, q = this.q, sc = this.sc, vn = this.vn, up = this.up;
    this.drops.list.forEach((d, i) => {
      const size = d.life > 0 ? d.r * Math.min(1, d.life * 2.5) : 0;
      const sp = d.v.length();
      q.setFromUnitVectors(up, sp > 1e-4 ? vn.copy(d.v).divideScalar(sp) : up);
      m4.compose(d.p, q, sc.set(size, size * (1 + Math.min(1.8, sp * 0.45)), size));
      this.dropMesh.setMatrixAt(i, m4);
    });
    this.dropMesh.instanceMatrix.needsUpdate = true;

    this.renderer.render(this.scene, this.camera);
  }
  private m4 = new THREE.Matrix4();
  private q = new THREE.Quaternion();
  private sc = new THREE.Vector3();
  private vn = new THREE.Vector3();
  private up = new THREE.Vector3(0, 1, 0);

  /** Keep the canvas sharp and the video filling the screen without stretching ("cover"). */
  private resize = () => {
    const w = this.canvas.clientWidth || window.innerWidth;
    const h = this.canvas.clientHeight || window.innerHeight;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    const screen = w / h;
    const vid = (this.video.videoWidth || 16) / (this.video.videoHeight || 9);
    const tex = this.videoTex;
    if (screen > vid) {
      tex.repeat.set(1, vid / screen);
    } else {
      tex.repeat.set(screen / vid, 1);
    }
    tex.offset.set((1 - tex.repeat.x) / 2, (1 - tex.repeat.y) / 2);
  };

  /** Call when the video's size becomes known (loadedmetadata). */
  refit() {
    this.resize();
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    window.removeEventListener('resize', this.resize);
    this.renderer.dispose();
  }
}
