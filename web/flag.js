// Bandera de tela de las tarjetas del Top 5: el logo del equipo con arrugas de verdad (los pliegues lo deforman y le dan luz y sombra).
// Una sola superficie WebGL dibuja todas las tarjetas visibles y se copia a cada una. Sin WebGL queda la bandera sencilla de app.css.
const FRAG = `precision highp float; varying vec2 p; uniform sampler2D logo; uniform vec3 team; uniform vec2 size; uniform vec2 fit; uniform float t; uniform float folds;
float cloth(vec2 q) { // altura de la tela: olas grandes desde el mástil (izquierda), pliegues en diagonal y arrugas finas entre ellos
  float a = dot(q, vec2(3.6, 2.2)) - t * 1.1, b = dot(q, vec2(10.5, 3.2)) - t * 2.1 + 1.1 * sin(a), c = dot(q, vec2(21., -4.5)) - t * 3. + 1.5 * sin(b * .5), d = dot(q, vec2(13., 17.)) - t * 1.6 + 1.8 * sin(a * 1.7);
  float k = .5 + .5 * sin(b), m = .5 + .5 * sin(a * 2. + 1.);
  return .4 * sin(a) + .46 * k * k * (1.6 - .6 * k) + .085 * sin(c) * (.35 + m) + .06 * pow(.5 + .5 * sin(d), 3.) * (1.3 - m); }
vec4 ink(vec2 u) { return texture2D(logo, clamp(u, 0., 1.), mix(1.6, .5, folds)); } // en las filas, más difuminado y tenue: mandan las letras
void main() {
  vec2 q = p * size / size.x; float e = .008, h = cloth(q);
  vec2 g = vec2(cloth(q + vec2(e, 0.)) - h, cloth(q + vec2(0., e)) - h) / e;
  vec2 u = (p - vec2(fit.x, .5)) * size / (max(size.x, size.y) * fit.y) + .5 + g * .0055; float r = mix(.012, .0045, folds), k = mix(.4, .62, folds);
  vec4 c = (ink(u) * 2. + ink(u + vec2(r, r)) + ink(u + vec2(-r, r)) + ink(u + vec2(r, -r)) + ink(u - r) + ink(u + vec2(0., r * 1.5)) + ink(u - vec2(0., r * 1.5))) / 8.;
  vec3 n = normalize(vec3(-g * .34, 1.)), base = team * (1. - c.a * k) + c.rgb * k;
  float d = dot(n, normalize(vec3(-.62, -.42, .75))), s = pow(max(dot(n, normalize(vec3(-.5, -.3, 1.))), 0.), 26.);
  gl_FragColor = vec4(base * mix(.9, .44 + .64 * smoothstep(-.1, 1., d), folds) + s * .1 * folds, 1.); }`;
const VERT = "attribute vec2 a; varying vec2 p; void main() { p = vec2(a.x, 1. - a.y); gl_Position = vec4(a * 2. - 1., 0., 1.); }";
let gl, U, running = false, last = 0, turn = 0, flags = [], ready = []; // ready: logos descargados que esperan turno para subir a la gráfica
const sharp = () => (document.documentElement.classList.contains("lite") ? 0.8 : 1.25); // nitidez de la tela del Top 5
const tex = new Map(); // logo -> textura (null mientras llega)

function init() {
  const cv = document.createElement("canvas"); gl = cv.getContext("webgl", { alpha: false, antialias: false, depth: false });
  if (!gl) return;
  const pr = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]]) { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); gl.attachShader(pr, s); }
  gl.bindAttribLocation(pr, 0, "a"); gl.linkProgram(pr); if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) { gl = null; return; }
  gl.useProgram(pr); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  U = Object.fromEntries(["team", "size", "fit", "t", "folds"].map((k) => [k, gl.getUniformLocation(pr, k)]));
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
  cv.addEventListener("webglcontextlost", () => { gl = undefined; tex.clear(); document.querySelectorAll(".flag.cloth").forEach((f) => { f.classList.remove("cloth"); f.replaceChildren(); }); setTimeout(() => wave(document), 800); }); // el iPhone la libera en segundo plano: mientras se rehace, la sencilla
}
function load(src) {
  if (tex.has(src)) return; tex.set(src, null);
  const im = new Image(); im.crossOrigin = "anonymous";
  im.onload = () => ready.push(() => { // uno por fotograma: todos a la vez daban un tirón
    if (!gl) return;
    const c = document.createElement("canvas"); c.width = c.height = 256; c.getContext("2d").drawImage(im, 4, 4, 248, 248); // margen: el borde se estira transparente
    const x = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, x); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c); gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    tex.set(src, x);
  });
  im.src = src;
}
function draw(f, now) {
  const x = tex.get(f.dataset.logo); if (!x) return load(f.dataset.logo); // se pide cuando la tarjeta se ve
  let c = f.firstChild;
  if (!c) { // el tamaño se mide una vez; app.css estira el lienzo si la tarjeta cambia
    const q = f.closest(".row-item") ? 0.8 : sharp(); c = document.createElement("canvas"); c.width = Math.round((f.offsetWidth || 350) * q); c.height = Math.round((f.offsetHeight || 450) * q);
    c.folds = f.closest(".row-item") ? 0 : 1; // filas: el logo ondea sin la sombra de los pliegues (al usuario le molestaba); el Top 5 la conserva
    c.rgb = getComputedStyle(f).getPropertyValue("--team").match(/[\d.]+/g).map((v) => v / 255); f.append(c); f.classList.add("cloth");
  }
  const { width: w, height: h } = c, g = gl.canvas; if (g.width < w) g.width = w; if (g.height < h) g.height = h;
  gl.viewport(0, 0, w, h); gl.bindTexture(gl.TEXTURE_2D, x); gl.uniform3fv(U.team, c.rgb); gl.uniform2f(U.size, w, h); gl.uniform2f(U.fit, ...(w > h * 2.6 ? [0.68, 0.42] : [0.5, 1.12])); gl.uniform1f(U.folds, c.folds); gl.uniform1f(U.t, now / 1000 + f.dataset.i * 2.3);
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); c.getContext("2d", { alpha: false }).drawImage(g, 0, g.height - h, w, h, 0, 0, w, h);
}
function loop(now) {
  if (!gl || !flags[0]?.f.isConnected) flags = gl ? find() : []; // la pantalla cambió
  running = flags.length > 0; if (!running) return;
  requestAnimationFrame(loop);
  // ondea siempre, también en modo ligero (.lite: ahorro de batería o equipo modesto), solo que ahí a 30 por segundo; si no, a 60 aunque la pantalla vaya a 120
  if (now - last < (document.documentElement.classList.contains("lite") ? 30 : 14)) return; last = now;
  if (ready.length) return ready.shift()();
  const still = document.body.classList.contains("sheet-open"); // tapada por el panel del jugador
  turn ^= 1;
  for (const { f, card, row, sheet } of flags) {
    if (!card.classList.contains("vis") || card.classList.contains("gone")) continue; // fuera de la pantalla no gasta
    if (f.firstChild && ((row && (f.dataset.i & 1) === turn) || (still && !sheet))) continue; // las filas, que son muchas, se turnan: la mitad en cada fotograma
    draw(f, now);
  }
}
const find = () => [...document.querySelectorAll(".flag[data-logo]")].map((f) => ({ f, card: f.closest(".card, .row-item"), row: !!f.closest(".row-item"), sheet: !!f.closest("#sheet") }));
export function wave(el) {
  if (!el.querySelector(".flag[data-logo]")) return;
  if (gl === undefined) init(); if (!gl) return;
  flags = find();
  if (!running) { running = true; requestAnimationFrame(loop); }
}
addEventListener("toggle", (e) => e.target.querySelector?.(".flag")?.replaceChildren(), true); // Historial: al abrir una predicción cambia de alto y la tela se mide otra vez
