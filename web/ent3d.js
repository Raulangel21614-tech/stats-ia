// Entidad 3D de la pestaña "Trabajo": el hombre de rodillas (modelo 3D hecho a partir de la imagen original,
// img/ent/original.jpg) recoge la información entre las dos manos, la lleva con los brazos hasta encima del cerebro y la
// deja caer sobre él. Esqueleto propio (22 huesos): cadera, columna, pecho, cuello, cabeza, hombros, brazos, antebrazos,
// manos, piernas, médula (4 segmentos) y cerebro. Los brazos se guían con cinemática inversa de dos huesos; la médula
// ondula segmento a segmento y lleva el cerebro; cada tentáculo (621 piezas) ondula solo en la GPU con su fase y su ritmo.
// Este módulo solo dibuja la figura y dice dónde están las manos y el cerebro en pantalla; las partículas y los datos
// reales los dibuja work.js.
import {
  WebGLRenderer, Scene, PerspectiveCamera, HemisphereLight, DirectionalLight, PMREMGenerator, Vector3, Quaternion, Euler,
  SRGBColorSpace, ACESFilmicToneMapping, GLTFLoader, DRACOLoader, RoomEnvironment,
} from "./vendor/three.js";

const B = (x, y, z) => new Vector3(x, z, -y); // coordenadas de Blender (Z arriba) → Three.js (Y arriba)
// ciclo principal (ms) y sus estados, en orden
export const STATES = [
  ["COLLECT_INFORMATION", 3500], ["GRASP_DATA_BUNDLE", 700], ["LIFT_BOTH_HANDS", 2600], ["POSITION_HANDS_ABOVE_BRAIN", 500],
  ["RELEASE_INFORMATION_DOWNWARD", 1300], ["RETURN_TO_ORIGINAL_POSITION", 2500],
];
export const CYCLE = STATES.reduce((a, s) => a + s[1], 0);
const START = {}; { let t = 0; for (const [n, d] of STATES) { START[n] = t; t += d; } }
const ease = (k) => (k <= 0 ? 0 : k >= 1 ? 1 : k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2);
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;

// recorrido de cada muñeca (Blender): reposo → manos juntas → pecho → encima de la cabeza → encima del cerebro
const X0 = -0.05;
const PATH = { R: 1, L: -1 };
const REST = { R: B(0.06, -0.55, -0.28), L: B(-0.17, -0.57, -0.31) };
const way = (s) => [
  B(X0 + s * 0.05, -0.55, -0.25), B(X0 + s * 0.08, -0.42, 0.05), B(X0 + s * 0.1, -0.22, 0.62), B(X0 + s * 0.09, 0.1, 0.93),
];
function along(pts, k) { // curva suave (Catmull-Rom) por los puntos, k de 0 a 1
  const n = pts.length - 1, f = clamp(k) * n, i = Math.min(n - 1, Math.floor(f)), t = f - i;
  const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(n, i + 2)];
  const t2 = t * t, t3 = t2 * t;
  return new Vector3().addScaledVector(p0, -0.5 * t3 + t2 - 0.5 * t).addScaledVector(p1, 1.5 * t3 - 2.5 * t2 + 1)
    .addScaledVector(p2, -1.5 * t3 + 2 * t2 + 0.5 * t).addScaledVector(p3, 0.5 * t3 - 0.5 * t2);
}

export async function createEntity({ calm = false } = {}) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.outputColorSpace = SRGBColorSpace; renderer.toneMapping = ACESFilmicToneMapping; renderer.toneMappingExposure = 1.0;
  renderer.setClearColor(0x000000, 0);
  const scene = new Scene();
  const pm = new PMREMGenerator(renderer); scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture; pm.dispose();
  scene.environmentIntensity = 0.32; // reflejos tenues: el traje queda negro brillante y el cerebro conserva su color
  scene.add(new HemisphereLight(0xe6f0ff, 0x1a1a22, 0.5));
  const key = new DirectionalLight(0xffffff, 1.5); key.position.set(2.5, 3, 1.5); scene.add(key);
  const rim = new DirectionalLight(0x9fd8ff, 1.1); rim.position.set(-2, 1.2, -2.5); scene.add(rim);
  const draco = new DRACOLoader().setDecoderPath("vendor/draco/");
  const gltf = await new GLTFLoader().setDRACOLoader(draco).loadAsync("img/ent/ent.glb");
  draco.dispose();
  scene.add(gltf.scene);
  let mesh; gltf.scene.traverse((o) => { if (o.isSkinnedMesh) mesh = o; });
  mesh.frustumCulled = false;
  const bone = Object.fromEntries(mesh.skeleton.bones.map((b) => [b.name.replace(/[._]/g, ""), b]));
  const rest = new Map(mesh.skeleton.bones.map((b) => [b, b.quaternion.clone()]));
  // tentáculos y luz neuronal en la GPU: el atributo _tent = (cuánto se mueve, fase propia, tipo: 0 hombre, 0.4 costillas, 1 criatura)
  const U = { uT: { value: 0 }, uReact: { value: 0 }, uMove: { value: calm ? 0 : 1 }, uGlow: { value: 0 }, uPulse: { value: 9 }, uTop: { value: 1 } };
  mesh.material.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = sh.vertexShader
      .replace("#include <common>", "#include <common>\nattribute vec3 _tent;\nuniform float uT, uReact, uMove;\nvarying float vKind, vWy;")
      .replace("#include <begin_vertex>", `#include <begin_vertex>
  {
    float a = _tent.x, ph = _tent.y * 6.2832, w = 6.2832 / (5.0 + 7.0 * fract(_tent.y * 7.31)); // 5–12 s por tentáculo
    vec3 dir = normalize(vec3(cos(ph), 0.45 * sin(ph * 1.7), sin(ph)));
    float s = sin(uT * w - a * 3.2 + ph) + 0.3 * sin(uT * w * 2.1 - a * 5.5 + ph * 1.3); // onda de la raíz a la punta + movimiento secundario
    transformed += dir * 0.032 * pow(a, 1.6) * s * (1.0 + 0.7 * uReact) * uMove;
  }
  vKind = _tent.z;`)
      .replace("#include <project_vertex>", "#include <project_vertex>\n  vWy = (modelMatrix * vec4(transformed, 1.0)).y;");
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform float uGlow, uPulse, uTop;\nvarying float vKind, vWy;")
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
  { // al recibir información: brillo suave y un pulso que baja desde lo alto del cerebro por la médula y los tentáculos
    float x = (uTop - vWy) - uPulse, band = exp(-x * x * 40.0);
    totalEmissiveRadiance += vec3(0.3, 0.85, 1.0) * vKind * (0.08 * uGlow + 0.5 * band * uGlow);
  }`);
  };
  mesh.material.needsUpdate = true;
  const cam = new PerspectiveCamera(22, 1, 0.1, 50);
  const V = new Vector3(), Q = new Quaternion(), Q2 = new Quaternion(), E = new Euler();
  const wp = (b) => b.getWorldPosition(new Vector3());
  function rot(name, x = 0, y = 0, z = 0) { const b = bone[name]; b.quaternion.copy(rest.get(b)).multiply(Q.setFromEuler(E.set(x, y, z))); }
  function aim(b, from, to, dir) { // gira el hueso para que (to − from) apunte hacia dir, en el mundo
    Q.setFromUnitVectors(V.copy(to).sub(from).normalize(), dir.clone().normalize());
    const bw = b.getWorldQuaternion(new Quaternion()), pw = b.parent.getWorldQuaternion(Q2);
    b.quaternion.copy(pw.invert().multiply(Q.multiply(bw))); b.updateMatrixWorld(true);
  }
  function ik(side, T, pole) { // brazo de dos huesos: hombro → codo → muñeca, el codo hacia el polo
    const ua = bone["upperarm" + side], fa = bone["forearm" + side], hd = bone["hand" + side];
    const S = wp(ua), El = wp(fa), W = wp(hd), L1 = S.distanceTo(El), L2 = El.distanceTo(W);
    const d = clamp(S.distanceTo(T), Math.abs(L1 - L2) + 1e-3, (L1 + L2) * 0.995), dir = T.clone().sub(S).normalize();
    const a = Math.acos(clamp((L1 * L1 + d * d - L2 * L2) / (2 * L1 * d), -1, 1));
    const n = dir.clone().cross(pole.clone().sub(S)).normalize();
    aim(ua, S, El, dir.clone().applyAxisAngle(n, a));
    const E2 = wp(fa), W2 = wp(hd);
    aim(fa, E2, W2, T.clone().sub(E2));
  }
  let flash = -1e9;
  const out = { canvas: renderer.domElement, state: "IDLE_RECEPTION", k: 0, palms: [], bundle: null, brain: null };
  const proj = (p, w, h) => { V.copy(p).project(cam); return { x: (V.x * 0.5 + 0.5) * w, y: (-V.y * 0.5 + 0.5) * h }; };

  out.deposit = (now) => { flash = now; }; // la información llegó al cerebro
  out.frame = (now, w, h, dpr) => {
    const pr = Math.min(dpr, 2);
    if (renderer.getPixelRatio() !== pr) renderer.setPixelRatio(pr);
    const cw = Math.round(w * pr), ch = Math.round(h * pr);
    if (renderer.domElement.width !== cw || renderer.domElement.height !== ch) renderer.setSize(w, h, false);
    // cámara de lado, como la imagen original, ajustada al lienzo (cabe también con los brazos arriba)
    cam.aspect = w / h; const f = Math.tan((cam.fov * Math.PI) / 360), dist = Math.max(1.2 / f, 1.0 / (f * cam.aspect));
    cam.position.copy(B(0, -0.02, 0.13)).add(V.set(1, 0.1, 0.22).normalize().multiplyScalar(dist)); cam.lookAt(B(0, -0.02, 0.13));
    cam.updateProjectionMatrix();
    const t = now / 1000, ms = calm ? 0 : now % CYCLE;
    let st = STATES[0][0]; for (const [n] of STATES) if (ms >= START[n]) st = n;
    const p = (n) => clamp((ms - START[n]) / STATES.find((s) => s[0] === n)[1]);
    // k: cuánto ha subido el bulto (0 manos abajo, 1 encima del cerebro)
    const k = calm ? 0 : st === "LIFT_BOTH_HANDS" ? ease(p(st)) : ["POSITION_HANDS_ABOVE_BRAIN", "RELEASE_INFORMATION_DOWNWARD"].includes(st) ? 1
      : st === "RETURN_TO_ORIGINAL_POSITION" ? 1 - ease(p(st)) : 0;
    const cup = calm ? 0 : st === "COLLECT_INFORMATION" ? ease(clamp(p(st) / 0.45)) : st === "RETURN_TO_ORIGINAL_POSITION" ? 1 - ease(clamp((p(st) - 0.6) / 0.4)) : 1;
    const grip = st === "GRASP_DATA_BUNDLE" ? ease(p(st)) : ["LIFT_BOTH_HANDS", "POSITION_HANDS_ABOVE_BRAIN"].includes(st) ? 1
      : st === "RELEASE_INFORMATION_DOWNWARD" ? 1 - ease(p(st)) : 0;
    const pour = st === "RELEASE_INFORMATION_DOWNWARD" ? ease(clamp(p(st) / 0.35)) : st === "RETURN_TO_ORIGINAL_POSITION" ? 1 - ease(clamp(p(st) / 0.4)) : 0;
    const react = Math.max(0, 1 - (now - flash) / 2200), m = calm ? 0 : 1;
    // cuerpo: postura del ciclo + movimientos secundarios (respira, cuello, hombros, peso)
    for (const b of mesh.skeleton.bones) b.quaternion.copy(rest.get(b));
    const breathe = Math.sin((t * 2 * Math.PI) / 5);
    rot("root", 0, 0, 0.01 * m * Math.sin((t * 2 * Math.PI) / 9));
    rot("spine", lerp(0.05 * cup, -0.25, k) + 0.008 * m * breathe, 0.08 * k, 0);
    rot("chest", lerp(0.03 * cup, -0.25, k) + 0.012 * m * breathe, 0.04 * k, 0);
    rot("neck", lerp(-0.04 * cup, 0.15, k) + 0.02 * m * Math.sin((t * 2 * Math.PI) / 6.5), 0.03 * m * Math.sin((t * 2 * Math.PI) / 7), 0);
    rot("head", 0.015 * m * Math.sin((t * 2 * Math.PI) / 4.5), 0, 0);
    for (const s of ["R", "L"]) rot("shoulder" + s, 0, 0, (s === "R" ? 1 : -1) * 0.02 * m * Math.sin((t * 2 * Math.PI) / 5.5 + (s === "R" ? 0 : 1.3)));
    // médula: onda lenta que sube segmento a segmento y se inclina hacia el hombre cuando le lleva la información
    const bow = ease(clamp((k - 0.3) / 0.7)), BOW = [0, 0.15, 0.25, 0.3];
    for (let i = 0; i < 4; i++) rot("col" + i,
      BOW[i] * bow + m * (0.035 * Math.sin((t * 2 * Math.PI) / 10 - i * 0.7) + 0.05 * react * Math.sin(t * 3 - i)),
      0, m * 0.03 * Math.sin((t * 2 * Math.PI) / 8.5 - i * 0.6));
    rot("brain", m * 0.03 * Math.sin((t * 2 * Math.PI) / 7), m * 0.04 * Math.sin((t * 2 * Math.PI) / 9), m * 0.02 * Math.sin((t * 2 * Math.PI) / 6.3));
    gltf.scene.updateMatrixWorld(true);
    // brazos: cada muñeca sigue su recorrido; los codos, hacia fuera y algo abajo
    const palms = [];
    for (const s of ["R", "L"]) {
      const sg = PATH[s], W = way(sg), base = REST[s].clone().lerp(W[0], cup);
      const T = k > 0 ? along([base, ...W.slice(1)], k) : base;
      T.y += 0.006 * m * Math.sin(t * 2.3 + sg); // las manos nunca quedan quietas del todo
      ik(s, T, wp(bone["upperarm" + s]).add(B(sg * 0.9, -0.2, -0.25)));
      // muñecas: ahuecan al recoger, sujetan al llevar y se giran hacia abajo para soltar sobre el cerebro
      bone["hand" + s].quaternion.multiply(Q.setFromEuler(E.set(-0.25 * grip - 1.0 * pour + 0.05 * m * Math.sin(t * 1.7 + sg), sg * 0.25 * cup, 0)));
      bone["hand" + s].updateMatrixWorld(true);
      const hd = bone["hand" + s], dir = V.set(0, 1, 0).applyQuaternion(hd.getWorldQuaternion(Q2));
      palms.push(wp(hd).addScaledVector(dir, 0.1));
    }
    U.uT.value = calm ? 0 : t; U.uReact.value = react; U.uGlow.value = react;
    U.uPulse.value = ((now - flash) / 1000) * 0.9; U.uTop.value = wp(bone.brain).y + 0.42;
    renderer.render(scene, cam);
    const mid = palms[0].clone().add(palms[1]).multiplyScalar(0.5);
    const bc = wp(bone.brain).add(V.set(0, 1, 0).applyQuaternion(bone.brain.getWorldQuaternion(Q2)).multiplyScalar(0.22)).clone();
    const c = proj(bc, w, h), rx = Math.abs(proj(bc.clone().add(B(0, 0.24, 0)), w, h).x - c.x), ry = Math.abs(proj(bc.clone().add(B(0, 0, 0.2)), w, h).y - c.y);
    Object.assign(out, { state: calm ? "IDLE_RECEPTION" : st, k, grip, pour, phase: p(st), ms,
      palms: palms.map((q) => proj(q, w, h)), bundle: proj(mid, w, h), brain: { x: c.x, y: c.y, rx, ry } });
    return out;
  };
  return out;
}
