// Nexus City in 3D: a Spider-Verse style city built from the backend's real GIS data.
// Local metres: x east, y north, mapped to three.js X = x - C, Z = -(y - C).
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";

const C = 1800;
export const toV = (p, h = 0) => new THREE.Vector3(p[0] - C, h, -(p[1] - C));
export const fromV = (v) => [v.x + C, -v.z + C];

// Each universe gets its own art direction.
export const PALETTES = {
  "EARTH-1610": { name: "Ultimate", ground: 0x2a1a48, land: 0x3a2558, road: 0x120c22, avenue: 0x3a2d5a, water: 0x4b2db0,
    bld: [0x5a4fc0, 0x7a3a9e, 0x3a6aa8, 0x9a3f86, 0x4c46a0], accent: 0xff2e63, win: 0xffc46b,
    sky: { day: 0x8ec5ff, dusk: 0xff6a88, night: 0x1b0d3a }, fog: 0x2a1040, tree: 0x2b7a4b },
  "EARTH-199999": { name: "MCU", ground: 0x1b2230, land: 0x2a3242, road: 0x111621, avenue: 0x333d52, water: 0x1f4f7a,
    bld: [0x8090ab, 0x667894, 0x96a2ba, 0x5e6f8a, 0xa4b0c8], accent: 0xffc93c, win: 0xfff1c1,
    sky: { day: 0x9cc9f0, dusk: 0xf4a261, night: 0x0b1426 }, fog: 0x1b2638, tree: 0x3f7d4f },
  "EARTH-838": { name: "Illuminati", ground: 0xd8d2c2, land: 0xece6d6, road: 0xb9b2a0, avenue: 0xcfc7b4, water: 0x58b7c9,
    bld: [0xf4efe3, 0xe8dcc0, 0xfbf7ee, 0xd9cfb6, 0xf0e6cc], accent: 0xd4a017, win: 0xfff6d6,
    sky: { day: 0xbfe9f5, dusk: 0xf7c59f, night: 0x1d2b3a }, fog: 0xd8e6ea, tree: 0x6fae6a },
  "EARTH-65": { name: "Gwen-verse", ground: 0xf3d6e4, land: 0xfbe6ef, road: 0xc9b6d9, avenue: 0xe0c8e8, water: 0x8fd3f4,
    bld: [0xffc2d9, 0xb5e8f5, 0xd7c4f2, 0xfff0b3, 0xc4f0d8], accent: 0xff5fa2, win: 0xffffff,
    sky: { day: 0xffe0ef, dusk: 0xff9fc8, night: 0x2c2350 }, fog: 0xf8dbe9, tree: 0x9bd9b0 },
};

function seeded(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619);
  return () => ((h = Math.imul(h ^ (h >>> 15), 2246822507), h = Math.imul(h ^ (h >>> 13), 3266489909), (h ^= h >>> 16) >>> 0) / 4294967296);
}
export function inPoly(p, ring) {
  let ins = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) ins = !ins;
  }
  return ins;
}
function segDist(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}

function textSprite(text, { size = 64, color = "#fff", stroke = "#000", bg = null, font = "Bangers", pad = 14, scale = 1 } = {}) {
  const c = document.createElement("canvas"), g = c.getContext("2d");
  g.font = `${size}px ${font}, Impact, sans-serif`;
  const w = Math.ceil(g.measureText(text).width) + pad * 2, h = size + pad * 2;
  c.width = w; c.height = h;
  g.font = `${size}px ${font}, Impact, sans-serif`;
  if (bg) { g.fillStyle = bg; g.strokeStyle = "#000"; g.lineWidth = 6; g.beginPath(); g.roundRect(3, 3, w - 6, h - 6, 10); g.fill(); g.stroke(); }
  g.textBaseline = "middle"; g.lineWidth = 8; g.strokeStyle = stroke; g.strokeText(text, pad, h / 2 + 2);
  g.fillStyle = color; g.fillText(text, pad, h / 2 + 2);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
  sp.scale.set((w / h) * 40 * scale, 40 * scale, 1); sp.renderOrder = 10;
  return sp;
}
export function badgeSprite(initials, ring, label) {
  const c = document.createElement("canvas"); c.width = 256; c.height = 300; const g = c.getContext("2d");
  g.fillStyle = "#000"; g.beginPath(); g.arc(128, 118, 110, 0, 7); g.fill();
  g.fillStyle = ring; g.beginPath(); g.arc(128, 118, 100, 0, 7); g.fill();
  g.fillStyle = "#fff"; g.beginPath(); g.arc(128, 118, 78, 0, 7); g.fill();
  for (let i = 0; i < 60; i++) { g.fillStyle = "rgba(0,0,0,.08)"; g.beginPath(); g.arc(70 + (i % 10) * 12, 70 + Math.floor(i / 10) * 16, 3, 0, 7); g.fill(); }
  g.font = "92px Bangers, Impact"; g.textAlign = "center"; g.textBaseline = "middle"; g.lineWidth = 8; g.strokeStyle = "#000";
  g.strokeText(initials, 128, 124); g.fillStyle = ring; g.fillText(initials, 128, 124);
  g.font = "34px Bangers, Impact"; g.fillStyle = "#000"; g.fillRect(8, 238, 240, 52); g.fillStyle = "#fff"; g.fillText(label.slice(0, 16), 128, 266);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false })); sp.scale.set(64, 75, 1); sp.renderOrder = 20;
  return sp;
}

export class City3D {
  constructor(el) {
    this.el = el;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.setSize(el.clientWidth, el.clientHeight);
    this.renderer.toneMapping = THREE.NoToneMapping;
    el.appendChild(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(50, el.clientWidth / el.clientHeight, 2, 20000);
    this.camera.position.set(0, 2200, 2600);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true; this.controls.maxPolarAngle = Math.PI * 0.49; this.controls.minDistance = 30; this.controls.maxDistance = 6000;
    this.clock = new THREE.Clock();
    this.uniforms = { uNight: { value: 0 }, uTime: { value: 0 }, uWin: { value: new THREE.Color(0xffc46b) } };
    this.hour = 6; this.follow = null; this.fly = null; this.dyn = {}; this.pickables = [];
    this.sun = new THREE.DirectionalLight(0xffffff, 2.2); this.scene.add(this.sun);
    this.hemi = new THREE.HemisphereLight(0xbfd8ff, 0x302040, 1.1); this.scene.add(this.hemi);
    this.scene.fog = new THREE.Fog(0x2a1040, 3000, 9000);
    addEventListener("resize", () => this.resize());
    this.renderer.setAnimationLoop(() => this.frame());
  }
  resize() {
    const w = this.el.clientWidth, h = this.el.clientHeight;
    this.renderer.setSize(w, h); this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
  }

  // --------------------------------------------------------------- build
  build(scene) {
    if (this.root) this.scene.remove(this.root);
    this.root = new THREE.Group(); this.scene.add(this.root);
    this.data = scene; this.pal = PALETTES[scene.universe.id];
    this.uniforms.uWin.value.set(this.pal.win);
    this.pickables = []; this.dyn = {}; this._zeroKey = null; this.zeroVeh = {}; this.incObjs = {}; this.heroObjs = {}; this.facObjs = {};
    const P = this.pal;
    // ground + land + river
    const g = new THREE.Mesh(new THREE.PlaneGeometry(40000, 40000), new THREE.MeshLambertMaterial({ color: P.ground }));
    g.rotation.x = -Math.PI / 2; g.position.y = -2; this.root.add(g); this.ground = g;
    const shape = (ring) => new THREE.Shape(ring.map((p) => new THREE.Vector2(p[0] - C, p[1] - C)));
    const flat = (ring, color, y, mat) => {
      const m = new THREE.Mesh(new THREE.ShapeGeometry(shape(ring)), mat || new THREE.MeshLambertMaterial({ color }));
      m.rotation.x = -Math.PI / 2; m.position.y = y; this.root.add(m); return m;
    };
    flat(scene.boundary, P.land, -1);
    this.waterMat = new THREE.MeshLambertMaterial({ color: P.water, emissive: P.water, emissiveIntensity: 0.25 });
    flat(scene.river, 0, 0.5, this.waterMat);
    // halftone dots on land (Ben-Day dots are the Spider-Verse signature)
    const dots = document.createElement("canvas"); dots.width = dots.height = 64; const dg = dots.getContext("2d");
    dg.fillStyle = "rgba(0,0,0,0)"; dg.fillRect(0, 0, 64, 64); dg.fillStyle = "rgba(255,255,255,0.13)";
    dg.beginPath(); dg.arc(16, 16, 7, 0, 7); dg.arc(48, 48, 7, 0, 7); dg.fill();
    const dt = new THREE.CanvasTexture(dots); dt.wrapS = dt.wrapT = THREE.RepeatWrapping; dt.repeat.set(160, 160);
    flat(scene.boundary, 0, -0.5, new THREE.MeshBasicMaterial({ map: dt, transparent: true, depthWrite: false }));
    // district borders + floating names
    for (const d of scene.districts) {
      const pts = d.ring.map((p) => toV(p, 1.5));
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: P.accent }));
      this.root.add(line);
      const s = textSprite(d.name.toUpperCase(), { size: 60, color: "#ffd23f", scale: 3.2 }); s.position.copy(toV(d.center, 260));
      s.userData = { kind: "district", id: d.id }; this.root.add(s);
    }
    this.buildRoads(scene); this.buildBuildings(scene); this.buildFacilities(scene);
    // dynamic groups
    for (const k of ["zones", "flows", "heroes", "routes", "hotspots", "fx", "zero"]) { this.dyn[k] = new THREE.Group(); this.root.add(this.dyn[k]); }
    this.flyTo([1800, 1600], 2300, 0.85);
  }

  buildRoads(scene) {
    const P = this.pal, pos = [], col = [], idx = {};
    const cBase = new THREE.Color(P.road), cAve = new THREE.Color(P.avenue), cBridge = new THREE.Color(P.accent);
    scene.roads.forEach((r, i) => {
      const a = toV(r.a, 0), b = toV(r.b, 0); const w = r.t === "avenue" ? 22 : r.t === "bridge" ? 24 : 14;
      const dir = new THREE.Vector3().subVectors(b, a).normalize(); const n = new THREE.Vector3(-dir.z, 0, dir.x).multiplyScalar(w / 2);
      const y = r.t === "bridge" ? 6 : 0.8;
      const q = [a.clone().add(n), a.clone().sub(n), b.clone().add(n), b.clone().sub(n)].map((v) => (v.y = y, v));
      for (const v of [q[0], q[1], q[2], q[2], q[1], q[3]]) pos.push(v.x, v.y, v.z);
      const c = r.t === "bridge" ? cBridge : r.t === "avenue" ? cAve : cBase;
      for (let k = 0; k < 6; k++) col.push(c.r, c.g, c.b);
      idx[r.id] = { i, base: c.clone() };
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    this.roadMesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true }));
    this.root.add(this.roadMesh); this.roadIdx = idx;
    // spatial hash for building placement
    this.roadHash = new Map();
    for (const r of scene.roads) {
      const k = `${Math.floor((r.a[0] + r.b[0]) / 2 / 200)},${Math.floor((r.a[1] + r.b[1]) / 2 / 200)}`;
      (this.roadHash.get(k) || this.roadHash.set(k, []).get(k)).push(r);
    }
  }
  nearRoad(p, d) {
    const cx = Math.floor(p[0] / 200), cy = Math.floor(p[1] / 200);
    for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (const r of this.roadHash.get(`${cx + i},${cy + j}`) || []) if (segDist(p, r.a, r.b) < d) return true;
    return false;
  }

  buildBuildings(scene) {
    const P = this.pal;
    const PROFILE = { D01: [14, 38, 0.8], D02: [45, 170, 0.75], D03: [9, 22, 0.55], D04: [12, 45, 0.6], D05: [20, 70, 0.6], D06: [7, 18, 0.45] };
    const list = [], trees = [];
    const facPts = scene.facilities.map((f) => f.p);
    for (const cell of scene.cells) {
      const rnd = seeded(scene.universe.id + cell.id);
      const [hmin, hmax, fill] = PROFILE[cell.d];
      const xs = cell.ring.map((p) => p[0]), ys = cell.ring.map((p) => p[1]);
      const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
      const target = Math.round((cell.area / 2600) * fill) + 2;
      let placed = 0;
      for (let t = 0; t < target * 10 && placed < target; t++) {
        const fw = 24 + rnd() * (cell.d === "D03" ? 55 : 34), fd = 24 + rnd() * 32;
        const p = [x0 + rnd() * (x1 - x0), y0 + rnd() * (y1 - y0)];
        if (!inPoly(p, cell.ring) || this.nearRoad(p, Math.max(fw, fd) / 2 + 9)) continue;
        if (facPts.some((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) < 45)) continue;
        if (list.some((b) => b.cell === cell.id && Math.abs(b.p[0] - p[0]) < (b.w + fw) / 2 + 3 && Math.abs(b.p[1] - p[1]) < (b.d + fd) / 2 + 3)) continue;
        const h = hmin + Math.pow(rnd(), 1.6) * (hmax - hmin) * (0.6 + Math.min(cell.pop / 1500, 0.8));
        list.push({ cell: cell.id, p, w: fw, d: fd, h, c: P.bld[Math.floor(rnd() * P.bld.length)], r: (rnd() - 0.5) * 0.25 });
        placed++;
      }
      if (cell.d === "D06" || rnd() < 0.15) for (let k = 0; k < 4; k++) {
        const p = [x0 + rnd() * (x1 - x0), y0 + rnd() * (y1 - y0)];
        if (inPoly(p, cell.ring) && !this.nearRoad(p, 14)) trees.push(p);
      }
    }
    this.blds = list;
    const geo = new THREE.BoxGeometry(1, 1, 1); geo.translate(0, 0.5, 0);
    const mat = new THREE.MeshLambertMaterial({ color: 0xffffff });
    const U = this.uniforms;
    const powerAttr = new THREE.InstancedBufferAttribute(new Float32Array(list.length).fill(1), 1);
    geo.setAttribute("aPower", powerAttr);
    mat.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, U);
      sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nattribute float aPower; varying vec3 vWP; varying vec3 vWN; varying float vPow;")
        .replace("#include <worldpos_vertex>", "#include <worldpos_vertex>\nvec4 wpp = modelMatrix * instanceMatrix * vec4(transformed,1.0); vWP = wpp.xyz; vWN = normalize(mat3(modelMatrix * instanceMatrix) * normal); vPow = aPower;");
      sh.fragmentShader = sh.fragmentShader.replace("#include <common>", "#include <common>\nuniform float uNight; uniform float uTime; uniform vec3 uWin; varying vec3 vWP; varying vec3 vWN; varying float vPow;")
        .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
          float side = 1.0 - step(0.9, abs(vWN.y));
          vec2 uvw = vec2(abs(vWN.x) > 0.5 ? vWP.z : vWP.x, vWP.y);
          vec2 cellw = fract(uvw / vec2(7.0, 6.0));
          float win = side * step(0.25, cellw.x) * step(cellw.x, 0.75) * step(0.3, cellw.y) * step(cellw.y, 0.8) * step(4.0, vWP.y);
          float lit = step(0.42, fract(sin(dot(floor(uvw / vec2(7.0, 6.0)), vec2(12.9898, 78.233))) * 43758.5453));
          diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * 0.45, win);
          totalEmissiveRadiance += uWin * win * lit * uNight * vPow * 1.6;
          float roofLine = step(0.92, abs(vWN.y)) * 0.0;
          diffuseColor.rgb *= 1.0 - 0.18 * step(0.5, fract(vWP.y / 3.0 + 0.0)) * side * 0.4;`);
    };
    this.bldMesh = new THREE.InstancedMesh(geo, mat, list.length);
    const outline = new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.BackSide });
    outline.onBeforeCompile = (sh) => { sh.vertexShader = sh.vertexShader.replace("#include <begin_vertex>", "#include <begin_vertex>\ntransformed += normal * vec3(0.06, 0.02, 0.06);"); };
    this.bldOutline = new THREE.InstancedMesh(geo, outline, list.length);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0);
    this.cellBlds = {};
    list.forEach((b, i) => {
      q.setFromAxisAngle(up, b.r); s.set(b.w, b.h, b.d);
      m.compose(toV(b.p, 0), q, s); this.bldMesh.setMatrixAt(i, m); this.bldOutline.setMatrixAt(i, m);
      this.bldMesh.setColorAt(i, new THREE.Color(b.c)); (this.cellBlds[b.cell] ||= []).push(i);
    });
    this.bldMesh.instanceColor.needsUpdate = true;
    this.root.add(this.bldOutline, this.bldMesh);
    // trees: cartoon cones
    const tg = new THREE.ConeGeometry(7, 22, 6); tg.translate(0, 13, 0);
    const tm = new THREE.InstancedMesh(tg, new THREE.MeshLambertMaterial({ color: P.tree }), trees.length);
    trees.forEach((p, i) => { m.compose(toV(p, 0), q.identity(), s.set(1, 0.8 + (i % 5) * 0.12, 1)); tm.setMatrixAt(i, m); });
    this.root.add(tm);
  }

  buildFacilities(scene) {
    const P = this.pal;
    const ICON = { HOSPITAL: "🏥", SHELTER: "⛺", WAREHOUSE: "📦", MEDICAL_CENTRE: "⚕️", EMERGENCY_STATION: "🛡️" };
    for (const f of scene.facilities) {
      const grp = new THREE.Group(); grp.position.copy(toV(f.p, 0));
      let body;
      if (f.type === "HOSPITAL") { body = new THREE.Mesh(new THREE.BoxGeometry(40, 34, 40), new THREE.MeshLambertMaterial({ color: 0xf5f7ff })); body.position.y = 17;
        const cr = new THREE.Mesh(new THREE.BoxGeometry(26, 2, 8), new THREE.MeshBasicMaterial({ color: 0xff2e3e })); cr.position.y = 35; const cr2 = cr.clone(); cr2.rotation.y = Math.PI / 2; grp.add(cr, cr2); }
      else if (f.type === "SHELTER") { body = new THREE.Mesh(new THREE.SphereGeometry(24, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2), new THREE.MeshLambertMaterial({ color: 0x2ec4b6 })); }
      else if (f.type === "WAREHOUSE") { body = new THREE.Mesh(new THREE.BoxGeometry(56, 14, 30), new THREE.MeshLambertMaterial({ color: 0xffb703 })); body.position.y = 7; }
      else if (f.type === "MEDICAL_CENTRE") { body = new THREE.Mesh(new THREE.CylinderGeometry(14, 14, 20, 12), new THREE.MeshLambertMaterial({ color: 0xe0fbfc })); body.position.y = 10; }
      else { body = new THREE.Mesh(new THREE.CylinderGeometry(18, 18, 22, 6), new THREE.MeshLambertMaterial({ color: 0x14213d })); body.position.y = 11; }
      const ol = new THREE.Mesh(body.geometry, new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.BackSide })); ol.scale.setScalar(1.08); body.add(ol);
      grp.add(body);
      const ring = new THREE.Mesh(new THREE.RingGeometry(30, 36, 32), new THREE.MeshBasicMaterial({ color: 0x3ddc97, side: THREE.DoubleSide }));
      ring.rotation.x = -Math.PI / 2; ring.position.y = 1.2; grp.add(ring);
      const icon = textSprite(ICON[f.type], { size: 60, font: "sans-serif", pad: 8, scale: 0.9 }); icon.position.y = 70; grp.add(icon);
      body.userData = icon.userData = { kind: "facility", id: f.id };
      this.pickables.push(body, icon); this.root.add(grp);
      this.facObjs[f.id] = { grp, ring, body };
    }
  }

  // -------------------------------------------------------------- updates
  update(st) {
    this.st = st;
    this.setHour(st.hour);
    // roads
    const col = this.roadMesh.geometry.attributes.color;
    for (const [rid, o] of Object.entries(this.roadIdx)) {
      const s = st.roads[rid]?.[0] || "OPEN";
      const c = s === "BLOCKED" ? new THREE.Color(0xff1a1a) : s === "DAMAGED" ? new THREE.Color(0xff8c42) : o.base;
      for (let k = 0; k < 6; k++) col.setXYZ(o.i * 6 + k, c.r, c.g, c.b);
    }
    col.needsUpdate = true;
    // buildings: damage tint, collapse, blackout
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0);
    const power = this.bldMesh.geometry.attributes.aPower;
    const blackout = st.incidents.filter((i) => i.status !== "RESOLVED" && i.event_type === "ENERGY_DISRUPTION");
    for (const [cid, ids] of Object.entries(this.cellBlds)) {
      const c = st.cells[cid]; const inten = c ? c[2] : 0;
      for (const i of ids) {
        const b = this.blds[i];
        const col2 = new THREE.Color(b.c);
        if (c && c[1] === "UNSAFE") col2.lerp(new THREE.Color(0xff2040), 0.55);
        else if (c && c[1] === "CAUTION") col2.lerp(new THREE.Color(0xffd23f), 0.3);
        this.bldMesh.setColorAt(i, col2);
        const crushed = inten > 0.62 ? 0.35 + (1 - inten) * 0.5 : 1;
        q.setFromAxisAngle(up, b.r + (crushed < 1 ? 0.08 : 0)); s.set(b.w, b.h * crushed, b.d);
        m.compose(toV(b.p, 0), q, s); this.bldMesh.setMatrixAt(i, m); this.bldOutline.setMatrixAt(i, m);
        power.setX(i, blackout.some((z) => Math.hypot(z.p[0] - b.p[0], z.p[1] - b.p[1]) < z.radius_km * 1000) ? 0 : 1);
      }
    }
    this.bldMesh.instanceColor.needsUpdate = true; this.bldMesh.instanceMatrix.needsUpdate = true;
    this.bldOutline.instanceMatrix.needsUpdate = true; power.needsUpdate = true;
    // facilities status rings
    for (const [fid, o] of Object.entries(this.facObjs)) {
      const f = st.facilities[fid]; if (!f) continue;
      o.ring.material.color.set(f.status === "OFFLINE" ? 0xff2e3e : f.status === "DEGRADED" ? 0xffd23f : 0x3ddc97);
      o.body.material.emissive?.set(f.status === "OFFLINE" ? 0x550000 : 0x000000);
    }
    this.updateIncidents(st); this.updateFlows(st); this.updateHeroes(st); this.updateHotspots(st); this.updateZero(st.zero_hour);
  }

  updateIncidents(st) {
    const live = new Set();
    for (const inc of st.incidents) {
      if (inc.status === "RESOLVED") continue;
      live.add(inc.event_id);
      let o = this.incObjs[inc.event_id];
      if (!o) { o = this.incObjs[inc.event_id] = this.makeIncident(inc); this.dyn.zones.add(o.grp); }
      o.grp.userData.status = inc.status;
      o.dome.material.color.set(inc.status === "CONTAINED" ? 0xffd23f : inc.fake ? 0x9d4edd : 0xff2e63);
    }
    for (const [id, o] of Object.entries(this.incObjs)) if (!live.has(id)) { this.dyn.zones.remove(o.grp); delete this.incObjs[id]; }
  }

  makeIncident(inc) {
    const grp = new THREE.Group(); grp.position.copy(toV(inc.p, 0));
    const r = inc.radius_km * 1000;
    const dome = new THREE.Mesh(new THREE.SphereGeometry(r, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: 0xff2e63, transparent: true, opacity: 0.12, depthWrite: false, side: THREE.DoubleSide }));
    const wire = new THREE.Mesh(dome.geometry, new THREE.MeshBasicMaterial({ color: 0xffffff, wireframe: true, transparent: true, opacity: 0.08 }));
    const ring = new THREE.Mesh(new THREE.RingGeometry(r - 10, r, 64), new THREE.MeshBasicMaterial({ color: 0xff2e63, side: THREE.DoubleSide }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 2;
    grp.add(dome, wire, ring);
    const fx = new THREE.Group(); grp.add(fx);
    const t = inc.event_type;
    if (t === "DIMENSIONAL_BREACH" || t === "PORTAL_FAILURE") {
      const cols = t === "PORTAL_FAILURE" ? [0xff9f1c, 0xffd23f, 0xff6b00] : [0xff2e63, 0x2ec4ff, 0xc77dff, 0xffd23f];
      for (let i = 0; i < 6; i++) {
        const tor = new THREE.Mesh(new THREE.TorusGeometry(50 + i * 22, 4, 6, 48), new THREE.MeshBasicMaterial({ color: cols[i % cols.length] }));
        tor.position.y = 140; tor.userData.spin = (i % 2 ? 1 : -1) * (0.6 + i * 0.2); fx.add(tor);
      }
      for (let i = 0; i < 26; i++) { // glitch shards
        const sh = new THREE.Mesh(new THREE.PlaneGeometry(14 + Math.random() * 40, 6 + Math.random() * 30), new THREE.MeshBasicMaterial({ color: cols[i % cols.length], side: THREE.DoubleSide, transparent: true, opacity: 0.85 }));
        sh.position.set((Math.random() - 0.5) * 220, 40 + Math.random() * 220, (Math.random() - 0.5) * 220); sh.userData.glitch = true; fx.add(sh);
      }
      const l = new THREE.PointLight(t === "PORTAL_FAILURE" ? 0xff9f1c : 0xff2e63, 4, 900, 1.2); l.position.y = 140; fx.add(l);
    } else if (t === "ALIEN_INVASION") {
      for (let i = 0; i < 9; i++) {
        const ship = new THREE.Mesh(new THREE.ConeGeometry(8, 34, 5), new THREE.MeshLambertMaterial({ color: 0x8d99ae, emissive: 0x4cc9f0, emissiveIntensity: 0.4 }));
        ship.rotation.z = Math.PI / 2; ship.userData.orbit = { r: 120 + Math.random() * r * 0.6, h: 90 + Math.random() * 120, s: 0.4 + Math.random() * 0.6, a: Math.random() * 7 }; fx.add(ship);
      }
      const beam = new THREE.Mesh(new THREE.CylinderGeometry(30, 70, 600, 16, 1, true), new THREE.MeshBasicMaterial({ color: 0x4cc9f0, transparent: true, opacity: 0.18, side: THREE.DoubleSide }));
      beam.position.y = 300; fx.add(beam);
    } else if (t === "INFRASTRUCTURE_COLLAPSE") {
      for (let i = 0; i < 40; i++) {
        const d = new THREE.Mesh(new THREE.BoxGeometry(6 + Math.random() * 14, 4 + Math.random() * 10, 6 + Math.random() * 14), new THREE.MeshLambertMaterial({ color: 0x6c6f7d }));
        d.position.set((Math.random() - 0.5) * r * 1.4, Math.random() * 8, (Math.random() - 0.5) * r * 1.4); d.rotation.set(Math.random(), Math.random(), Math.random()); fx.add(d);
      }
      for (let i = 0; i < 8; i++) { const dust = new THREE.Mesh(new THREE.SphereGeometry(30 + Math.random() * 30, 8, 6), new THREE.MeshBasicMaterial({ color: 0xc9b79c, transparent: true, opacity: 0.25 }));
        dust.position.set((Math.random() - 0.5) * r, 20 + Math.random() * 40, (Math.random() - 0.5) * r); dust.userData.dust = true; fx.add(dust); }
    } else if (t === "ENERGY_DISRUPTION") {
      for (let i = 0; i < 7; i++) { const arc = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0x9ef01a })); arc.userData.arc = r; fx.add(arc); }
    }
    const word = { DIMENSIONAL_BREACH: "SKRRAAAK!", ALIEN_INVASION: "CHITAURI!", INFRASTRUCTURE_COLLAPSE: "KRA-KOOM!", ENERGY_DISRUPTION: "BZZZT!", PORTAL_FAILURE: "VWORP!" }[t];
    if (inc.villain === "ZERO HOUR") {  // the Zero Hour layer draws its own green crisis zone and labels
      dome.visible = wire.visible = ring.visible = false;
      grp.userData = { kind: "incident", id: inc.event_id }; return { grp, dome, fx };
    }
    const label = textSprite(inc.fake ? "???" : word, { size: 80, color: "#ffd23f", stroke: "#000", scale: 2.2 }); label.position.y = 330; grp.add(label);
    const tag = textSprite(`${inc.event_id}${inc.villain ? " · " + inc.villain : ""}`, { size: 40, color: "#fff", bg: "#ff2e63", scale: 1.1 }); tag.position.y = 270; grp.add(tag);
    grp.userData = { kind: "incident", id: inc.event_id };
    dome.userData = { kind: "incident", id: inc.event_id }; this.pickables.push(dome);
    return { grp, dome, fx };
  }

  routeCurve(xy, h = 4) {
    const pts = xy.map((p) => toV(p, h));
    const lens = [0]; for (let i = 1; i < pts.length; i++) lens.push(lens[i - 1] + pts[i].distanceTo(pts[i - 1]));
    return { pts, lens, total: lens[lens.length - 1] || 1 };
  }
  along(rc, t) {
    const d = (t % 1) * rc.total; let i = 1;
    while (i < rc.lens.length - 1 && rc.lens[i] < d) i++;
    const a = rc.pts[i - 1], b = rc.pts[i] || a; const seg = rc.lens[i] - rc.lens[i - 1] || 1;
    return a.clone().lerp(b, (d - rc.lens[i - 1]) / seg);
  }
  updateFlows(st) {
    const key = JSON.stringify([st.evacuations.map((e) => [e.id, e.xy.length, e.rerouted]), st.shipments.map((s) => [s.id, s.rerouted])]);
    if (key === this._flowKey) return;
    this._flowKey = key;
    this.dyn.flows.clear(); this.flows = [];
    const civGeo = new THREE.CapsuleGeometry(2.2, 4, 2, 6), civMat = new THREE.MeshBasicMaterial({ color: 0x2ec4ff });
    const truckGeo = new THREE.BoxGeometry(9, 7, 16), truckMat = new THREE.MeshLambertMaterial({ color: 0xffd23f, emissive: 0x553300 });
    const medMat = new THREE.MeshBasicMaterial({ color: 0xff8c42 });
    for (const e of st.evacuations) {
      if (e.xy.length < 2) continue;
      const rc = this.routeCurve(e.xy, 5); const n = Math.max(3, Math.min(28, Math.round(e.people / 60)));
      const mesh = new THREE.InstancedMesh(civGeo, e.kind === "MEDEVAC" ? medMat : civMat, n);
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(rc.pts), new THREE.LineDashedMaterial({ color: e.kind === "MEDEVAC" ? 0xff8c42 : 0x2ec4ff, dashSize: 14, gapSize: 10 }));
      line.computeLineDistances(); this.dyn.flows.add(line, mesh);
      this.flows.push({ rc, mesh, n, speed: 0.05 + Math.random() * 0.03 });
    }
    for (const s of st.shipments) {
      if (s.xy.length < 2) continue;
      const rc = this.routeCurve(s.xy, 6); const mesh = new THREE.InstancedMesh(truckGeo, truckMat, 2);
      this.dyn.flows.add(mesh); this.flows.push({ rc, mesh, n: 2, speed: 0.04, truck: true });
    }
  }
  showRoutes(rec, fast) {
    this.dyn.routes.clear();
    const tube = (xy, color, r, h) => {
      const rc = this.routeCurve(xy, h);
      const curve = new THREE.CatmullRomCurve3(rc.pts, false, "catmullrom", 0.01);
      return new THREE.Mesh(new THREE.TubeGeometry(curve, Math.max(8, rc.pts.length * 4), r, 6), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.9 }));
    };
    if (fast && fast.xy) this.dyn.routes.add(tube(fast.xy, 0xff3b3b, 4, 12));
    if (rec && rec.xy) this.dyn.routes.add(tube(rec.xy, 0x3ddc97, 7, 18));
  }
  updateHeroes(st) {
    const live = new Set();
    for (const h of st.heroes) {
      live.add(h.hero_id);
      let o = this.heroObjs[h.hero_id];
      if (!o) {
        const ini = h.name.replace(/\(.*\)/, "").trim().split(" ").map((w) => w[0]).join("").slice(0, 2);
        const sp = badgeSprite(ini, "#" + new THREE.Color(this.pal.accent).getHexString(), h.name.match(/\((.*)\)/)?.[1] || h.name);
        const beam = new THREE.Mesh(new THREE.CylinderGeometry(2, 2, 60, 6), new THREE.MeshBasicMaterial({ color: this.pal.accent }));
        beam.position.y = 30;
        const grp = new THREE.Group(); sp.position.y = 95; grp.add(sp, beam);
        sp.userData = { kind: "hero", id: h.hero_id }; this.pickables.push(sp);
        grp.position.copy(toV(h.xy, 0)); this.dyn.heroes.add(grp);
        o = this.heroObjs[h.hero_id] = { grp, target: toV(h.xy, 0) };
      }
      o.target = toV(h.xy, 0); o.data = h;
    }
    for (const [id, o] of Object.entries(this.heroObjs)) if (!live.has(id)) { this.dyn.heroes.remove(o.grp); delete this.heroObjs[id]; }
  }
  updateHotspots(st) {
    this.dyn.hotspots.clear();
    for (const h of st.hotspots) {
      const r = 60 + Math.sqrt(h.sensors) * 30;
      const m = new THREE.Mesh(new THREE.RingGeometry(r - 6, r, 48), new THREE.MeshBasicMaterial({ color: 0xc77dff, side: THREE.DoubleSide, transparent: true, opacity: 0.8 }));
      m.rotation.x = -Math.PI / 2; m.position.copy(toV(h.xy, 3)); m.userData.pulse = true; this.dyn.hotspots.add(m);
    }
  }

  // --------------------------------------------------------------- time
  setHour(hour) { this.targetHour = hour; }
  applyHour(hour) {
    const P = this.pal; if (!P) return;
    const sunUp = Math.sin(((hour - 6) / 12) * Math.PI); // 1 at noon, <0 at night
    const day = THREE.MathUtils.clamp((sunUp + 0.12) * 1.8, 0, 1);
    const dusk = THREE.MathUtils.clamp(1 - Math.abs(sunUp) * 3.2, 0, 1);
    const sky = new THREE.Color(P.sky.night).lerp(new THREE.Color(P.sky.day), day).lerp(new THREE.Color(P.sky.dusk), dusk * 0.7);
    this.scene.background = sky; this.scene.fog.color.copy(sky);
    const ang = ((hour - 6) / 24) * Math.PI * 2;
    this.sun.position.set(Math.cos(ang) * 3000, Math.max(Math.sin(ang), 0.15) * 3000, 1200);
    this.sun.intensity = 0.35 + 2.6 * day; this.sun.color.set(dusk > 0.3 ? 0xffa36c : 0xffffff);
    this.hemi.intensity = 0.9 + 1.4 * day;
    this.hemi.color.set(day > 0.3 ? 0xcfe3ff : 0x6a4cff);
    this.uniforms.uNight.value = 1 - day;
    this.waterMat.emissiveIntensity = 0.15 + 0.5 * (1 - day);
  }

  // ------------------------------------------------------------- camera
  flyTo(p, dist = 900, tilt = 0.8, look = null) {
    const target = toV(p, 0);
    const dir = new THREE.Vector3(0.0, Math.sin(tilt), Math.cos(tilt)).normalize();
    this.fly = { from: this.camera.position.clone(), fromT: this.controls.target.clone(),
      to: look ? toV(p, dist) : target.clone().add(dir.multiplyScalar(dist)), toT: look ? toV(look, dist * 0.6) : target, t: 0 };
  }
  streetView(p, lookAt) { this.follow = null; this.flyTo(p, 14, 0, lookAt); }

  // ------------------------------------------------- attack-mode targeting
  // A reticle that follows the mouse while a villain is armed, sized to the attack's real radius.
  setReticle(p, radiusM, color = 0xff2e63) {
    if (!p) { if (this.aim) this.aim.visible = false; return; }
    if (!this.aim) {
      const g = new THREE.Group();
      const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.85, side: THREE.DoubleSide, depthTest: false });
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.94, 1, 64), mat); ring.rotation.x = -Math.PI / 2;
      const fill = new THREE.Mesh(new THREE.CircleGeometry(1, 64), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.12, depthTest: false }));
      fill.rotation.x = -Math.PI / 2;
      const cross = new THREE.Group();
      for (const a of [0, Math.PI / 2]) {
        const bar = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 0.03), mat); bar.rotation.x = -Math.PI / 2; bar.rotation.z = a; cross.add(bar);
      }
      g.add(fill, ring, cross); g.renderOrder = 999; g.userData = { ring, fill, mat };
      this.scene.add(g); this.aim = g;
    }
    this.aim.visible = true;
    this.aim.userData.mat.color.set(color); this.aim.userData.fill.material.color.set(color);
    this.aim.position.copy(toV(p, 6)); this.aim.scale.setScalar(Math.max(radiusM, 40));
  }
  // A shockwave and a light pillar where a strike lands (or a grey X where the gate blocked it).
  strike(p, color = 0xff2e63, blocked = false) {
    const g = new THREE.Group(); g.position.copy(toV(p, 4));
    const wave = new THREE.Mesh(new THREE.RingGeometry(0.8, 1, 64), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 1, side: THREE.DoubleSide, depthTest: false }));
    wave.rotation.x = -Math.PI / 2; g.add(wave);
    let pillar = null;
    if (blocked) {
      for (const a of [Math.PI / 4, -Math.PI / 4]) {
        const bar = new THREE.Mesh(new THREE.BoxGeometry(260, 30, 40), new THREE.MeshBasicMaterial({ color: 0x9aa0b4, transparent: true, opacity: 0.95 }));
        bar.position.y = 160; bar.rotation.z = a; g.add(bar);
      }
    } else {
      pillar = new THREE.Mesh(new THREE.CylinderGeometry(40, 90, 1400, 24, 1, true), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false }));
      pillar.position.y = 700; g.add(pillar);
      const l = new THREE.PointLight(color, 8, 1500, 1.2); l.position.y = 200; g.add(l);
    }
    this.scene.add(g);
    (this.strikes ||= []).push({ g, wave, pillar, t: 0, life: blocked ? 2.2 : 3.2 });
  }
  followHero(id) { this.follow = id; }

  frame() {
    const dt = Math.min(this.clock.getDelta(), 0.1), t = (this.uniforms.uTime.value += dt);
    if (this.targetHour != null) {
      if (this.curHour == null || Math.abs(this.targetHour - this.curHour) > 3) this.curHour = this.targetHour;
      this.curHour += (this.targetHour - this.curHour) * Math.min(dt * 2, 1);
      this.applyHour(this.curHour);
    }
    if (this.fly) {
      this.fly.t = Math.min(this.fly.t + dt / 1.4, 1); const e = 1 - Math.pow(1 - this.fly.t, 3);
      this.camera.position.lerpVectors(this.fly.from, this.fly.to, e); this.controls.target.lerpVectors(this.fly.fromT, this.fly.toT, e);
      if (this.fly.t >= 1) this.fly = null;
    }
    for (const o of Object.values(this.heroObjs || {})) {
      o.grp.position.lerp(o.target, Math.min(dt * 1.5, 1));
      o.grp.children[0].position.y = 95 + Math.sin(t * 3 + o.grp.position.x) * 6; // web-swing bob
    }
    if (this.follow && this.heroObjs?.[this.follow]) {
      const hp = this.heroObjs[this.follow].grp.position;
      const desired = hp.clone().add(new THREE.Vector3(0, 170, 260));
      this.camera.position.lerp(desired, Math.min(dt * 2, 1)); this.controls.target.lerp(hp.clone().setY(40), Math.min(dt * 3, 1));
    }
    for (const o of Object.values(this.incObjs || {})) {
      o.dome.material.opacity = 0.1 + 0.06 * Math.sin(t * 3);
      for (const c of o.fx.children) {
        if (c.userData.spin) { c.rotation.y += dt * c.userData.spin; c.rotation.x = Math.sin(t + c.userData.spin) * 0.5; }
        if (c.userData.glitch) { if (Math.random() < 0.08) { c.position.x += (Math.random() - 0.5) * 40; c.position.y = 40 + Math.random() * 220; } c.visible = Math.random() > 0.1; }
        if (c.userData.orbit) { const ob = c.userData.orbit; ob.a += dt * ob.s; c.position.set(Math.cos(ob.a) * ob.r, ob.h, Math.sin(ob.a) * ob.r); c.rotation.y = -ob.a; }
        if (c.userData.dust) c.scale.setScalar(1 + 0.15 * Math.sin(t * 2 + c.position.x));
        if (c.userData.arc && Math.random() < 0.5) {
          const r = c.userData.arc, pts = []; let p = new THREE.Vector3((Math.random() - 0.5) * r, 220, (Math.random() - 0.5) * r);
          for (let k = 0; k < 9; k++) { pts.push(p.clone()); p.add(new THREE.Vector3((Math.random() - 0.5) * 60, -25, (Math.random() - 0.5) * 60)); }
          c.geometry.setFromPoints(pts);
        }
      }
    }
    if (this.flows) {
      const m = new THREE.Matrix4();
      for (const f of this.flows) for (let i = 0; i < f.n; i++) {
        const p = this.along(f.rc, t * f.speed + i / f.n); const p2 = this.along(f.rc, t * f.speed + i / f.n + 0.002);
        m.lookAt(p2, p, new THREE.Vector3(0, 1, 0)); m.setPosition(p.x, p.y + (f.truck ? 4 : 3 + Math.abs(Math.sin(t * 8 + i)) * 1.5), p.z); f.mesh.setMatrixAt(i, m);
      }
      for (const f of this.flows) f.mesh.instanceMatrix.needsUpdate = true;
    }
    for (const c of this.dyn.hotspots?.children || []) c.scale.setScalar(1 + 0.12 * Math.sin(t * 4));
    if (this.aim?.visible) this.aim.children[2].rotation.y += dt * 1.5;
    if (this.strikes?.length) {
      for (const s of this.strikes) {
        s.t += dt; const k = s.t / s.life;
        s.wave.scale.setScalar(60 + k * 900); s.wave.material.opacity = Math.max(0, 1 - k);
        if (s.pillar) { s.pillar.material.opacity = Math.max(0, 0.55 * (1 - k)); s.pillar.scale.x = s.pillar.scale.z = 1 + k; }
      }
      for (const s of this.strikes.filter((s) => s.t >= s.life)) this.scene.remove(s.g);
      this.strikes = this.strikes.filter((s) => s.t < s.life);
    }
    this.animateZero(t);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  /* ---------------------------------------------------------- ZERO HOUR */
  // The crisis area glows green; cars and ambulances drive their scheduled trips minute by minute.
  updateZero(zh) {
    const g = this.dyn.zero; if (!g) return;
    if (!zh) { if (this._zeroKey) { g.clear(); this._zeroKey = null; this.zeroVeh = {}; this.zh = null; } return; }
    this.zh = zh;
    const key = [zh.event_id, zh.revisions, zh.trips.length, zh.trips.map((t) => t.status[0]).join("")].join("|");
    if (key !== this._zeroKey) {
      this._zeroKey = key; g.clear(); this.zeroVeh = {};
      const r = zh.zone.r;
      const dome = new THREE.Mesh(new THREE.SphereGeometry(r, 40, 16, 0, Math.PI * 2, 0, Math.PI / 2),
        new THREE.MeshBasicMaterial({ color: 0x39ff88, transparent: true, opacity: 0.2, depthWrite: false, side: THREE.DoubleSide }));
      dome.position.copy(toV(zh.zone.p, 0)); g.add(dome); this.zeroDome = dome;
      const glow = new THREE.Mesh(new THREE.CircleGeometry(r * 1.35, 64), new THREE.MeshBasicMaterial({ color: 0x39ff88, transparent: true, opacity: 0.28, depthWrite: false }));
      glow.rotation.x = -Math.PI / 2; glow.position.copy(toV(zh.zone.p, 3)); g.add(glow); this.zeroGlow = glow;
      for (let k = 0; k < 3; k++) {
        const ring = new THREE.Mesh(new THREE.RingGeometry(r * (0.5 + k * 0.35), r * (0.5 + k * 0.35) + 10, 64), new THREE.MeshBasicMaterial({ color: 0x9dffc4, transparent: true, opacity: 0.7, side: THREE.DoubleSide }));
        ring.rotation.x = -Math.PI / 2; ring.position.copy(toV(zh.zone.p, 4 + k)); ring.userData.zring = k; g.add(ring);
      }
      const lab = textSprite("⚡ ZERO HOUR", { size: 90, color: "#39ff88", scale: 2.4 }); lab.position.copy(toV(zh.zone.p, r + 190)); g.add(lab);
      const lab2 = textSprite(zh.sanctuary.name.toUpperCase() + " COLLAPSED", { size: 44, color: "#fff", bg: "#0b3d24", scale: 1.1 }); lab2.position.copy(toV(zh.zone.p, r + 110)); g.add(lab2);
      const ccp = textSprite("✚ TRIAGE POINT", { size: 40, color: "#fff", bg: "#16a34a", scale: 0.9 }); ccp.position.copy(toV(zh.ccp, 70)); g.add(ccp);
      const pole = new THREE.Mesh(new THREE.CylinderGeometry(2, 2, 60, 6), new THREE.MeshBasicMaterial({ color: 0x16a34a })); pole.position.copy(toV(zh.ccp, 30)); g.add(pole);
      for (const f of zh.facilities) {
        if (!f.zero_hour_in) continue;
        const t = textSprite(`+${f.zero_hour_in} → ${f.name}`, { size: 46, color: "#000", bg: "#39ff88", font: "Arial Black", scale: 1.25 });
        t.position.copy(toV(f.p, 110)); g.add(t);
      }
      // routes of trips under way (thick tubes so they read from above)
      for (const t of zh.trips) {
        if (!["EN ROUTE", "RETURNING", "ORDER SENT"].includes(t.status)) continue;
        const pts = []; for (const q of t.track) { const v = toV([q[1], q[2]], 8); if (!pts.length || pts[pts.length - 1].distanceTo(v) > 1) pts.push(v); }
        if (pts.length < 2) continue;
        const curve = new THREE.CatmullRomCurve3(pts, false, "catmullrom", 0.01);
        const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, Math.min(pts.length * 6, 400), 3.5, 6, false),
          new THREE.MeshBasicMaterial({ color: t.type === "AMBULANCE" ? 0xff4d6d : 0x39ff88, transparent: true, opacity: t.status === "ORDER SENT" ? 0.35 : 0.85 }));
        g.add(tube);
      }
      // vehicles
      const carGeo = new THREE.BoxGeometry(10, 7, 17), ambGeo = new THREE.BoxGeometry(12, 11, 22);  // drawn 2.6x so they read from the sky
      for (const t of zh.trips) {
        if (!this.zeroVeh[t.vehicle]) {
          const amb = t.type === "AMBULANCE";
          const grp = new THREE.Group();
          const body = new THREE.Mesh(amb ? ambGeo : carGeo, new THREE.MeshLambertMaterial({ color: amb ? 0xffffff : 0xffd23f, emissive: amb ? 0x331111 : 0x332200 }));
          body.position.y = amb ? 7 : 5; grp.add(body);
          const top = new THREE.Mesh(new THREE.BoxGeometry(amb ? 12.5 : 8, 2, amb ? 5 : 8), new THREE.MeshBasicMaterial({ color: amb ? 0xff2e3e : 0x111111 }));
          top.position.y = amb ? 13.5 : 9.5; grp.add(top);
          if (amb) { const l = new THREE.PointLight(0xff2e3e, 2, 120); l.position.y = 20; grp.add(l); grp.userData.siren = l; }
          const tag = textSprite((amb ? "🚑 " : "🚗 ") + t.vehicle, { size: 34, color: "#fff", bg: amb ? "#e11d48" : "#16a34a", font: "Arial Black", scale: 0.12 }); tag.position.y = 14; grp.add(tag);
          grp.scale.setScalar(4.5); grp.visible = false; g.add(grp);
          this.zeroVeh[t.vehicle] = { grp, trips: [] };
        }
        this.zeroVeh[t.vehicle].trips.push(t.track);
      }
      this.zeroStranded = [];
      for (const s of zh.stranded) {
        const sp = textSprite(`🆘 ${s.people}`, { size: 40, color: "#fff", bg: "#e11d48", scale: 0.7 }); sp.position.copy(toV(s.p, 45)); g.add(sp);
        this.zeroStranded.push({ sp, s });
      }
    }
    for (const o of this.zeroStranded || []) {
      const s = zh.stranded.find((x) => x.id === o.s.id);
      o.sp.visible = !(s && (s.arrived || (s.arrive != null && zh.now >= s.arrive - 2)));
    }
    this.zeroBase = { now: zh.now, at: performance.now(), tickMs: (this.st?.tick_seconds || 1) * 1000, tickMin: zh.tick_minutes };
  }
  zeroMinute() {
    const b = this.zeroBase; if (!b) return 0;
    return b.now + Math.min((performance.now() - b.at) / b.tickMs, 1) * b.tickMin;
  }
  animateZero(t) {
    if (!this.zh || !this.zeroDome) return;
    this.zeroDome.material.opacity = 0.12 + 0.07 * Math.sin(t * 2.5);
    this.zeroGlow.material.opacity = 0.2 + 0.12 * Math.sin(t * 2.5 + 1);
    for (const c of this.dyn.zero.children) if (c.userData.zring != null) { const k = c.userData.zring; const sc = 1 + ((t * 0.35 + k / 3) % 1) * 0.6; c.scale.setScalar(sc); c.material.opacity = 0.8 * (1 - ((t * 0.35 + k / 3) % 1)); }
    const m = this.zeroMinute();
    for (const v of Object.values(this.zeroVeh)) {
      let pos = null, dir = null;
      for (const tr of v.trips) {
        if (m < tr[0][0] || m > tr[tr.length - 1][0]) continue;
        let i = 1; while (i < tr.length - 1 && tr[i][0] < m) i++;
        const a = tr[i - 1], b = tr[i]; const f = b[0] > a[0] ? (m - a[0]) / (b[0] - a[0]) : 1;
        pos = [a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]; dir = [b[1] - a[1], b[2] - a[2]];
        break;
      }
      if (!pos) { v.grp.visible = false; continue; }
      v.grp.visible = true; v.grp.position.copy(toV(pos, 0));
      if (dir && (dir[0] || dir[1])) v.grp.rotation.y = Math.atan2(dir[0], dir[1]);
      if (v.grp.userData.siren) v.grp.userData.siren.intensity = Math.sin(t * 14) > 0 ? 3 : 0.3;
    }
  }

  pick(ev) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    const ray = new THREE.Raycaster(); ray.setFromCamera(ndc, this.camera);
    const hit = ray.intersectObjects(this.pickables, false).find((h) => h.object.userData.kind);
    const g = ray.intersectObject(this.ground)[0];
    return { obj: hit?.object.userData || null, ground: g ? fromV(g.point) : null };
  }
  cameraState() { return { target: fromV(this.controls.target), pos: fromV(this.camera.position), heading: Math.atan2(this.controls.target.x - this.camera.position.x, -(this.controls.target.z - this.camera.position.z)) }; }
}
