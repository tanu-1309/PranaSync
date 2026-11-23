// A rotatable 3D anatomy drawn with plain WebGL (no outside library). The organs, skin, arteries, veins and pelvis are real human anatomy: the HuBMAP CCF 3D reference
// objects (CC BY 4.0), made from the Visible Human scans and, for the brain, the Allen Human Reference Atlas, simplified by scripts/build_body_models.py (web/models/).
// It is a reference body of the person's sex, not the person's own body. The heart beats at their recorded resting rate, pulses run along the vessels and the lungs breathe.
// One view is made and reused, so redrawing the page keeps the angle and never piles up graphics contexts. Returns null when the browser has no WebGL (body.js then draws in 2D).
import { h } from "./ui.js";

const COLOR = { outside: [0.98, 0.42, 0.2], watch: [1.0, 0.74, 0.18], ok: [0.15, 0.85, 0.7], info: [0.68, 0.48, 1.0], none: [0.55, 0.6, 0.75] };
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------- vectors and matrices (column-major, as WebGL wants)
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const mat = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3]; return o; };
const ident = () => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
const move = (x, y, z) => { const m = ident(); m[12] = x; m[13] = y; m[14] = z; return m; };
const size = (x, y, z) => { const m = ident(); m[0] = x; m[5] = y; m[10] = z; return m; };
const rotX = (a) => new Float32Array([1, 0, 0, 0, 0, Math.cos(a), Math.sin(a), 0, 0, -Math.sin(a), Math.cos(a), 0, 0, 0, 0, 1]);
const rotY = (a) => new Float32Array([Math.cos(a), 0, -Math.sin(a), 0, 0, 1, 0, 0, Math.sin(a), 0, Math.cos(a), 0, 0, 0, 0, 1]);
const persp = (fov, asp, n, f) => { const t = 1 / Math.tan(fov / 2); return new Float32Array([t / asp, 0, 0, 0, 0, t, 0, 0, 0, 0, (f + n) / (n - f), -1, 0, 0, (2 * f * n) / (n - f), 0]); };
const about = (c, s) => mat(move(c[0], c[1], c[2]), mat(size(s, s, s), move(-c[0], -c[1], -c[2])));   // grow or shrink around a point

// ---------------------------------------------------------------- the anatomy files
export const CREDIT = "Anatomy: HuBMAP 3D Reference Objects (Browne et al., 2022), CC BY 4.0, from Visible Human scans; brain from the Allen Human Reference Atlas. Shapes simplified for the web.";
const NATURAL = { heart: [0.66, 0.12, 0.13], lungs: [0.86, 0.52, 0.53], liver: [0.48, 0.16, 0.11], pancreas: [0.87, 0.68, 0.42], kidneys: [0.58, 0.22, 0.17], brain: [0.83, 0.65, 0.63],
  arteries: [0.8, 0.1, 0.13], veins: [0.17, 0.31, 0.72], bones: [0.9, 0.86, 0.74], hormones: [0.82, 0.43, 0.52] };
// which meshes belong to each part of the body in the list; parts with no model in the atlas (thyroid, blood, muscles) show a marker only
const MESHES = { heart: ["heart"], vessels: ["arteries", "veins"], pancreas: ["pancreas"], lungs: ["lungs"], liver: ["liver"], kidneys: ["kidneys"], hormones: ["hormones"], brain: ["brain"], bones: ["bones"] };
const TALL = 3.4;      // the body's height in view units, centred on zero

async function loadAnatomy(female) {
  const base = `/assets/models/body_${female ? "f" : "m"}`;
  const [meta, bytes] = await Promise.all([fetch(`${base}.json`).then((r) => { if (!r.ok) throw new Error("models"); return r.json(); }), fetch(`${base}.bin`).then((r) => { if (!r.ok) throw new Error("models"); return r.arrayBuffer(); })]);
  const get = (e) => ({ pos: new Int16Array(bytes, e.pos[0], e.pos[1]), nor: new Int8Array(bytes, e.nor[0], e.nor[1]), idx: new Uint16Array(bytes, e.idx[0], e.idx[1]) });
  const skin = meta.organs.skin, mid = [0, 1, 2].map((k) => (skin.min[k] + skin.max[k]) / 2), k = TALL / (skin.max[1] - skin.min[1]);
  const view = (p) => [(p[0] - mid[0]) * k, (p[1] - mid[1]) * k, (p[2] - mid[2]) * k];
  const centreOf = (name) => view([0, 1, 2].map((i) => (meta.organs[name].min[i] + meta.organs[name].max[i]) / 2));
  // a point on the skin at a given height: used for markers on the arm and thigh, which have no organ model
  const decode = (i, pos) => [meta.centre[0] + meta.half * pos[i * 3] / 32767, meta.centre[1] + meta.half * pos[i * 3 + 1] / 32767, meta.centre[2] + meta.half * pos[i * 3 + 2] / 32767];
  const skinPos = get(skin).pos;
  const onSkin = (height, score) => { let best = null, top = -Infinity; for (let i = 0; i < skinPos.length / 3; i++) { const p = view(decode(i, skinPos)); if (Math.abs(p[1] - height) > 0.05) continue; const v = score(p); if (v > top) { top = v; best = p; } } return best || [0, height, 0]; };
  const heart = centreOf("heart"), brain = centreOf("brain");
  const front = (c, dx = 0) => [c[0] + dx, c[1], c[2] + 0.18];
  const anchors = { heart: front(heart, 0.04), vessels: front([heart[0] - 0.02, (heart[1] + centreOf("bones")[1]) / 2 - 0.12, heart[2]]), pancreas: front(centreOf("pancreas"), 0.07), lungs: front(centreOf("lungs"), -0.2),
    liver: front(centreOf("liver"), -0.14), kidneys: [centreOf("kidneys")[0] - 0.12, centreOf("kidneys")[1] - 0.04, centreOf("kidneys")[2] - 0.12], hormones: front(centreOf("hormones"), 0.08), brain: front(brain, 0.12), bones: front(centreOf("bones"), -0.2),
    thyroid: [0.03, heart[1] + (brain[1] - heart[1]) * 0.42, brain[2] + 0.12], blood: onSkin(heart[1] - 0.18, (p) => -p[0]), movement: onSkin(centreOf("bones")[1] - 0.55, (p) => (p[0] > 0.05 && p[0] < 0.4 ? p[2] : -Infinity)) };
  return { meshes: Object.fromEntries(Object.entries(meta.organs).map(([name, e]) => [name, get(e)])), anchors, heart, lungs: centreOf("lungs"),
    decode: mat(move((meta.centre[0] - mid[0]) * k, (meta.centre[1] - mid[1]) * k, (meta.centre[2] - mid[2]) * k), size(meta.half * k, meta.half * k, meta.half * k)) };
}

const ORDER = ["heart", "vessels", "pancreas", "blood", "lungs", "liver", "kidneys", "thyroid", "hormones", "brain", "bones", "movement"];

// ---------------------------------------------------------------- shaders
const VS = "attribute vec3 p, n; uniform mat4 vp, m; varying vec3 vn, vw, vo; void main(){ vec4 w = m * vec4(p, 1.0); vw = w.xyz; vo = p; vn = mat3(m) * n; gl_Position = vp * w; }";
const FS = `precision mediump float; varying vec3 vn, vw, vo; uniform vec3 color, rimColor, eye, heartAt; uniform float alpha, mode, glow, time, pulse, phase;
float hash(vec3 p){ return fract(sin(dot(p, vec3(12.99, 78.23, 37.71))) * 43758.55); }
float noise(vec3 p){ vec3 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y), mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z); }
void main(){
  vec3 n = normalize(vn), v = normalize(eye - vw); float facing = abs(dot(n, v)), rim = pow(1.0 - facing, 2.2);
  if (mode > 1.5) { gl_FragColor = vec4(color, 1.0); return; }
  if (mode > 0.5) {                                   // see-through skin: bright at the edges, with a slow scanning band
    float band = exp(-pow((vw.y - (mod(time * 0.45, 4.2) - 2.1)) * 9.0, 2.0));
    float a = (pow(1.0 - facing, 1.5) * 0.75 + 0.06 + band * 0.24) * alpha;
    gl_FragColor = vec4(color + band * vec3(0.15, 0.4, 0.5), a); return; }
  if (dot(n, v) < 0.0) n = -n;
  vec3 l = normalize(vec3(0.45, 0.65, 0.75)); float wrap = clamp((dot(n, l) + 0.45) / 1.45, 0.0, 1.0), back = max(dot(n, normalize(vec3(-0.7, 0.2, -0.5))), 0.0);
  float spec = pow(max(dot(reflect(-l, n), v), 0.0), 36.0);
  float grain = 0.86 + 0.28 * noise(vo * 55.0) * 0.5 + 0.14 * noise(vo * 140.0);      // a little unevenness, as living tissue has
  vec3 c = color * grain * (0.22 + 0.86 * wrap + 0.2 * back) + vec3(spec * 0.38) + rimColor * rim * (0.75 + glow * 1.6) + rimColor * glow * 0.16;
  if (pulse != 0.0) { float w = pow(max(0.0, sin(distance(vw, heartAt) * 11.0 - pulse * phase * 6.2832)), 10.0); c += w * vec3(0.5, 0.36, 0.36); }
  gl_FragColor = vec4(c, alpha);
}`;
const PVS = "attribute vec3 p; uniform mat4 vp, m; uniform float px; void main(){ gl_Position = vp * m * vec4(p, 1.0); gl_PointSize = px / gl_Position.w; }";
const PFS = "precision mediump float; uniform vec3 color; void main(){ float d = length(gl_PointCoord - 0.5) * 2.0; if (d > 1.0) discard; gl_FragColor = vec4(color + (1.0 - d) * 0.5, 1.0 - d * d); }";

// ---------------------------------------------------------------- the view
let cached = null;

export function view3d(female) {
  if (cached && cached.female === female && !cached.lost) return cached;
  if (cached) cached.destroy();
  cached = null;
  const canvas = h("canvas", { class: "bm3-canvas", role: "img", "aria-label": "A rotating three-dimensional drawing of a body with organs and blood vessels. The list beside it holds the same information." });
  let gl = null;
  try { gl = canvas.getContext("webgl", { antialias: true, alpha: true, premultipliedAlpha: false }); } catch { gl = null; }
  if (!gl) return null;

  const program = (vs, fs) => {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh); if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) return null; gl.attachShader(p, sh); }
    gl.linkProgram(p);
    return gl.getProgramParameter(p, gl.LINK_STATUS) ? p : null;
  };
  const solid = program(VS, FS), dots = program(PVS, PFS);
  if (!solid || !dots) return null;
  const loc = (p, names) => Object.fromEntries(names.map((n) => [n, n === "p" || n === "n" ? gl.getAttribLocation(p, n) : gl.getUniformLocation(p, n)]));
  const S = loc(solid, ["p", "n", "vp", "m", "color", "rimColor", "eye", "heartAt", "alpha", "mode", "glow", "time", "pulse", "phase"]), D = loc(dots, ["p", "vp", "m", "px", "color"]);

  const buffer = (data, kind = gl.ARRAY_BUFFER) => { const b = gl.createBuffer(); gl.bindBuffer(kind, b); gl.bufferData(kind, data, gl.STATIC_DRAW); return b; };
  const upload = (g) => ({ pos: buffer(g.pos), nor: buffer(g.nor), idx: buffer(g.idx, gl.ELEMENT_ARRAY_BUFFER), n: g.idx.length });
  const floor = buffer(new Float32Array(Array.from({ length: 360 }, (_, i) => { const a = (i % 120) / 120 * Math.PI * 2, r = 0.42 + Math.floor(i / 120) * 0.2; return [Math.cos(a) * r, -1.74, Math.sin(a) * r]; }).flat()));
  let body = null, meshes = {};

  const marks = ORDER.map((id, i) => h("button", { type: "button", class: "bm3-mark", tabindex: "-1", "aria-hidden": "true", "data-sys": id, onclick: () => api.onPick(id) }, String(i + 1)));
  const loading = h("p", { class: "bm3-loading", role: "status" }, "Loading the anatomy…");
  const el = h("div", { class: "bm3" }, canvas, h("div", { class: "bm3-marks" }, marks), loading);

  let yaw = 0.35, pitch = 0.04, dist = 4.5, lookY = 0, spin = !still(), paused = still(), selected = "heart", status = {}, bpm = 70, clock = 0, last = 0, raf = 0, dirty = true, visible = true, show = { skin: true, bones: true, status: false };
  let vp = ident(), model = ident(), eye = [0, 0, dist];

  function camera() {
    const w = Math.max(1, canvas.clientWidth), hgt = Math.max(1, canvas.clientHeight), dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(hgt * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(hgt * dpr); }
    gl.viewport(0, 0, canvas.width, canvas.height);
    vp = mat(persp(0.72, w / hgt, 0.1, 30), move(0, -lookY, -dist));
    model = mat(move(0, lookY, 0), mat(rotX(pitch), mat(rotY(yaw), move(0, -lookY, 0))));
    eye = [0, lookY, dist];
  }
  function draw(mesh, color, alpha, mode, glow, m, rimColor = color, pulse = 0) {
    gl.bindBuffer(gl.ARRAY_BUFFER, mesh.pos); gl.enableVertexAttribArray(S.p); gl.vertexAttribPointer(S.p, 3, gl.SHORT, true, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, mesh.nor); gl.enableVertexAttribArray(S.n); gl.vertexAttribPointer(S.n, 3, gl.BYTE, true, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, mesh.idx);
    gl.uniformMatrix4fv(S.m, false, mat(m, body.decode)); gl.uniform3fv(S.color, color); gl.uniform3fv(S.rimColor, rimColor); gl.uniform1f(S.alpha, alpha); gl.uniform1f(S.mode, mode); gl.uniform1f(S.glow, glow); gl.uniform1f(S.pulse, pulse);
    gl.drawElements(gl.TRIANGLES, mesh.n, gl.UNSIGNED_SHORT, 0);
  }
  const beat = () => { const t = (clock * bpm / 60) % 1; return 1 + 0.085 * Math.exp(-Math.pow((t - 0.12) * 14, 2)) + 0.05 * Math.exp(-Math.pow((t - 0.34) * 14, 2)); };
  function matrixFor(id) {
    if (id === "heart") return mat(model, about(body.heart, beat()));
    if (id === "lungs") return mat(model, about(body.lungs, 1 + 0.018 * Math.sin(clock * 1.6)));
    return model;
  }

  function render(pick = false) {
    camera();
    gl.clearColor(0, 0, 0, pick ? 1 : 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (!body) return;
    gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.disable(gl.BLEND);
    gl.useProgram(solid); gl.uniformMatrix4fv(S.vp, false, vp); gl.uniform3fv(S.eye, eye); gl.uniform1f(S.time, clock); gl.uniform1f(S.phase, clock * bpm / 60);
    const hw = body.heart, m0 = model;
    gl.uniform3f(S.heartAt, m0[0] * hw[0] + m0[4] * hw[1] + m0[8] * hw[2] + m0[12], m0[1] * hw[0] + m0[5] * hw[1] + m0[9] * hw[2] + m0[13], m0[2] * hw[0] + m0[6] * hw[1] + m0[10] * hw[2] + m0[14]);
    const glowNow = 0.55 + 0.45 * Math.sin(clock * 3.2);
    for (const [id, names] of Object.entries(MESHES)) {
      if (id === "bones" && !show.bones && selected !== "bones") continue;
      const sel = id === selected, st = status[id] || "none", m = matrixFor(id), code = (ORDER.indexOf(id) + 1) * 20 / 255;
      for (const name of names) {
        const mesh = meshes[name];
        if (pick) { draw(mesh, [code, 0, 0], 1, 2, 0, m); continue; }
        const vessel = name === "arteries" || name === "veins";
        const color = show.status && !vessel ? COLOR[st] : NATURAL[name];
        const rim = sel ? [1, 1, 1] : vessel || st === "none" ? color : COLOR[st];          // the edge of each organ carries its status colour
        draw(mesh, color, 1, 0, sel ? glowNow : 0, m, rim, paused || !vessel ? 0 : name === "arteries" ? 1 : -0.6);
      }
    }
    if (pick) return;

    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE); gl.depthMask(false);
    if (show.skin) draw(meshes.skin, [0.45, 0.66, 1.0], 0.85, 1, 0, model);
    gl.useProgram(dots); gl.uniformMatrix4fv(D.vp, false, vp); gl.uniformMatrix4fv(D.m, false, model);
    gl.bindBuffer(gl.ARRAY_BUFFER, floor); gl.enableVertexAttribArray(D.p); gl.vertexAttribPointer(D.p, 3, gl.FLOAT, false, 0, 0); gl.uniform1f(D.px, canvas.height * 0.03); gl.uniform3fv(D.color, [0.3, 0.5, 0.95]); gl.drawArrays(gl.POINTS, 0, 360);
    gl.depthMask(true); gl.disable(gl.BLEND);

    // the numbered markers follow their organ; those on the far side fade
    const m = mat(vp, model), w = canvas.clientWidth, hgt = canvas.clientHeight, cy = Math.cos(yaw), sy = Math.sin(yaw);
    marks.forEach((b) => {
      const a = body.anchors[b.dataset.sys], x = m[0] * a[0] + m[4] * a[1] + m[8] * a[2] + m[12], y = m[1] * a[0] + m[5] * a[1] + m[9] * a[2] + m[13], q = m[3] * a[0] + m[7] * a[1] + m[11] * a[2] + m[15];
      const left = (x / q * 0.5 + 0.5) * w, top = (0.5 - y / q * 0.5) * hgt, behind = -sy * a[0] + cy * a[2] < -0.12;
      b.style.transform = `translate(${(left - 11).toFixed(1)}px, ${(top - 11).toFixed(1)}px)`;
      b.style.opacity = behind && b.dataset.sys !== selected ? "0.28" : "1";
      b.style.visibility = left < 8 || left > w - 8 || top < 8 || top > hgt - 8 ? "hidden" : "visible";
    });
  }

  // draw only while on screen; stop work in a hidden tab or when the page has been replaced
  function loop(now) {
    raf = requestAnimationFrame(loop);
    const dt = Math.min(0.05, (now - last) / 1000 || 0); last = now;
    if (!el.isConnected || !visible || document.hidden) return;
    if (!paused) { clock += dt; if (spin && !drag) yaw += dt * 0.28; }
    if (!paused || dirty || canvas.width !== Math.round(canvas.clientWidth * Math.min(2, window.devicePixelRatio || 1))) { render(); dirty = false; }
  }

  let drag = null;
  canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, moved: 0 }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    yaw += dx * 0.011; pitch = Math.max(-0.45, Math.min(0.45, pitch + dy * 0.006));
    drag = { x: e.clientX, y: e.clientY, moved: drag.moved + Math.abs(dx) + Math.abs(dy) }; dirty = true;
  });
  canvas.addEventListener("pointerup", (e) => {
    const click = drag && drag.moved < 6; drag = null;
    if (!click) return;
    const r = canvas.getBoundingClientRect(), x = Math.round((e.clientX - r.left) / r.width * canvas.width), y = Math.round((1 - (e.clientY - r.top) / r.height) * canvas.height), px = new Uint8Array(4);
    render(true); gl.readPixels(x, y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); render();
    const id = ORDER[Math.round(px[0] / 20) - 1];
    if (id) api.onPick(id);
  });
  canvas.addEventListener("pointercancel", () => { drag = null; });
  canvas.addEventListener("webglcontextlost", () => { api.lost = true; cancelAnimationFrame(raf); });
  const seen = "IntersectionObserver" in window ? new IntersectionObserver((es) => { visible = es[es.length - 1].isIntersecting; dirty = true; }) : null;
  seen?.observe(el);

  const zoom = (k) => { dist = Math.max(0.7, Math.min(7, dist * k)); dirty = true; };
  const api = {
    el, female, lost: false, onPick: () => {},
    setData(statuses, rate) {
      status = statuses; bpm = rate || 70; dirty = true;
      marks.forEach((b) => { b.className = `bm3-mark st-${statuses[b.dataset.sys] || "none"}${b.dataset.sys === selected ? " sel" : ""}`; });
    },
    select(id) { selected = id; dirty = true; marks.forEach((b) => b.classList.toggle("sel", b.dataset.sys === id)); },
    focus(id) { if (!body) return; lookY = body.anchors[id][1]; dist = id === "movement" || id === "vessels" ? 2.4 : 1.35; yaw = id === "kidneys" ? Math.PI : 0; pitch = 0; spin = false; dirty = true; },
    reset() { lookY = 0; dist = 4.5; yaw = 0.35; pitch = 0.04; spin = !still(); dirty = true; },
    turn(k) { yaw += k; spin = false; dirty = true; },
    zoom,
    toggle(what) { if (what === "spin") { spin = !spin; if (spin) paused = false; } else if (what === "play") paused = !paused; else show[what] = !show[what]; dirty = true; return this.state(); },
    state: () => ({ spin: spin && !paused, paused, skin: show.skin, bones: show.bones, status: show.status, yaw, dist }),
    destroy() { cancelAnimationFrame(raf); seen?.disconnect(); gl.getExtension("WEBGL_lose_context")?.loseContext(); },
  };
  raf = requestAnimationFrame(loop);
  cached = api;
  loadAnatomy(female).then((a) => {
    if (api.lost) return;
    meshes = Object.fromEntries(Object.entries(a.meshes).map(([name, g]) => [name, upload(g)]));
    body = a; loading.remove(); marks.forEach((b) => (b.style.visibility = "")); el.dataset.ready = "true"; dirty = true;
  }).catch(() => { loading.textContent = "The 3D models could not be loaded. The list beside this holds the same information."; });
  return api;
}
