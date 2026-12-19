// S.H.I.E.L.D. command centre v2: 3D Spider-Verse city, ATTACK MODE vs MISSION MODE.
// Every number comes from the backend. All server text is escaped (XSS-safe).
import { City3D, PALETTES, inPoly } from "./city3d.js";
import { Minimap } from "./minimap.js";

const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => (n == null ? "-" : Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 }));
const pct = (n) => (n == null ? "-" : Math.round(n * 100) + "%");
const hex = (n) => "#" + n.toString(16).padStart(6, "0");

const S = { uid: "EARTH-1610", mode: "mission", tab: "briefing", cfg: null, mv: null, st: null, scene: null, sec: null,
            armed: null, pov: null, inspect: null, attacks: [], lastRoute: null };

async function api(path, opts = {}) {
  const r = await fetch(path, { ...opts, headers: { "Content-Type": "application/json", "X-Shield-Token": $("#role").value } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { toast("⛔ " + (j.detail || r.statusText)); throw new Error(j.detail || r.statusText); }
  return j;
}
const post = (p, b) => api(p, { method: "POST", body: JSON.stringify(b || {}) });
function toast(msg) { const d = document.createElement("div"); d.textContent = msg; $("#toast").appendChild(d); setTimeout(() => d.remove(), 5000); }

const city = new City3D($("#world"));
window.__city = city; // handy for debugging in the browser console
const mini = new Minimap($("#minimap"), (p) => { city.follow = null; city.flyTo(p, 700, 0.9); inspectPoint(p); });

/* ============================================================ universes */
async function enterUniverse(uid, animate = true) {
  const u = S.cfg.universes.find((x) => x.id === uid);
  if (animate) {
    const j = $("#jump"); j.style.setProperty("--jc", u.color);
    j.querySelector(".slices").innerHTML = Array.from({ length: 9 }, (_, i) => `<i style="animation-delay:${i * 0.025}s"></i>`).join("");
    j.querySelector(".jt").innerHTML = `<b>${esc(u.id)}</b><span>${esc(u.tagline)}</span>`;
    j.classList.remove("hidden"); j.querySelector(".jt").style.animation = "none"; void j.offsetWidth; j.querySelector(".jt").style.animation = "";
    $("#world").classList.add("glitch"); setTimeout(() => $("#world").classList.remove("glitch"), 1500);
    setTimeout(() => j.classList.add("hidden"), 1550);
    await new Promise((r) => setTimeout(r, 520));
  }
  S.uid = uid; S.pov = null; city.follow = null; closeInspector(); $("#herocam").classList.add("hidden");
  S.scene = await api(`/api/u/${uid}/scene`);
  const pal = PALETTES[uid];
  document.documentElement.style.setProperty("--acc", hex(pal.accent));
  city.build(S.scene);
  mini.build(S.scene, { land: hex(pal.land), water: hex(pal.water), accent: hex(pal.accent) });
  $("#verse-title").textContent = `${u.name} · ${PALETTES[uid].name} art style`;
  await refresh();
}

/* ============================================================== refresh */
async function refresh(force = false) {
  const [mv, st] = await Promise.all([api("/api/multiverse"), api(`/api/u/${S.uid}/state`)]);
  S.mv = mv; S.st = st;
  city.update(st); mini.update(st);
  renderTop(); renderFeed(); if (force || !S.panelHover) renderPanel(); else S.panelStale = true; renderHeroCam();
  if (S.inspect) S.inspect.kind === "facility" ? inspectFacility(S.inspect.id, false) : inspectPoint(S.inspect.p, false);
}
async function refreshSec() { S.sec = await api("/api/security"); }

function renderTop() {
  const st = S.st, mv = S.mv;
  $("#simtime").textContent = st.sim_time; $("#tick").textContent = st.tick;
  const h = st.hour; $("#sky").textContent = h >= 6 && h < 17 ? "☀️" : h >= 17 && h < 19.5 ? "🌇" : h >= 19.5 || h < 5 ? "🌙" : "🌅";
  $("#tog-auto").checked = mv.auto; $("#tog-approve").checked = mv.auto_approve;
  $("#btn-pause").textContent = mv.running ? "❚❚" : "▶";
  document.body.classList.toggle("night", h >= 19.5 || h < 5);
  $("#verses").innerHTML = mv.universes.map((u) => {
    const sc = u.index >= 80 ? "#3ddc97" : u.index >= 60 ? "#ffd23f" : u.index >= 40 ? "#ff8c42" : "#ff3b3b";
    return `<div class="verse ${u.id === S.uid ? "on" : ""}" data-uid="${esc(u.id)}" style="--vc:${esc(u.color)}" title="${esc(u.tagline)}">
      <b>${esc(u.id)}</b><div class="bar"><i style="width:${u.index}%;background:${sc}"></i></div>
      <small>${esc(u.status)} ${u.index} · ⚠${u.active_incidents}${Object.keys(u.shortages).length ? " · SHORT" : ""}</small></div>`;
  }).join("");
  document.querySelectorAll(".verse").forEach((v) => v.addEventListener("click", () => v.dataset.uid !== S.uid && enterUniverse(v.dataset.uid)));
}
function renderFeed() {
  $("#feed").innerHTML = S.mv.feed.slice(-8).reverse().map((f) => `<span class="${esc(f.kind)}"><b>[${esc(f.kind)}]</b>${esc(f.universe ? f.universe + ": " : "")}${esc(f.text)}</span>`).join("");
}

/* ================================================================ modes */
const TABS = {
  mission: [["briefing", "How we solve it"], ["command", "Fury"], ["evac", "Cap + routes"], ["heroes", "Avengers"], ["data", "F.R.I.D.A.Y."], ["cyber", "Cyber"]],
  villain: [["arsenal", "Villain arsenal"], ["shields", "S.H.I.E.L.D. shields"], ["log", "Attack results"]],
  zero: [["zlaunch", "Zero Hour"], ["ztriage", "Triage"], ["zfleet", "Fleet + orders"], ["zbeds", "Beds + supplies"], ["zcompare", "Before vs after"]],
};
function setMode(m) {
  S.mode = m; S.tab = TABS[m][0][0]; disarm();
  document.body.classList.toggle("villain", m === "villain"); document.body.classList.toggle("mission", m === "mission");
  document.body.classList.toggle("zero", m === "zero");
  if (m === "zero" && S.st?.zero_hour) { S.tab = "ztriage"; city.follow = null; city.flyTo(S.st.zero_hour.zone.p, 1500, 0.75); }
  document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("on", b.dataset.mode === m));
  city.showRoutes(null, null);
  renderPanel();
  toast(m === "villain" ? "ATTACK MODE: pick a villain, then click the city. Cyber attacks count too."
    : m === "zero" ? "ZERO HOUR: a primary sanctuary collapses. Pick it (click a ⛺ shelter or use the list), set the crisis inputs, launch. Normal operations keep running."
    : "MISSION MODE: S.H.I.E.L.D. responds. Click any block for its best escape route.");
}
// Live ticks re-render the panel; hold it still while the pointer is on it so clicks never land on a replaced node.
$("#panel").addEventListener("pointerenter", () => { S.panelHover = true; });
$("#panel").addEventListener("pointerleave", () => { S.panelHover = false; if (S.panelStale) { S.panelStale = false; renderPanel(); } });
function renderPanel() {
  $("#tabs").innerHTML = TABS[S.mode].map(([k, v]) => `<button data-tab="${k}" class="${k === S.tab ? "on" : ""}">${esc(v)}</button>`).join("");
  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => { S.tab = b.dataset.tab; renderPanel(); }));
  ({ briefing: tabBriefing, command: tabCommand, evac: tabEvac, heroes: tabHeroes, data: tabData, cyber: tabCyber,
     arsenal: tabArsenal, shields: tabShields, log: tabLog, zlaunch: tabZLaunch, ztriage: tabZTriage, zfleet: tabZFleet,
     zbeds: tabZBeds, zcompare: tabZCompare })[S.tab]();
}

/* ======================================================= ATTACK MODE */
function tabArsenal() {
  const A = S.cfg.arsenal;
  const card = ([k, a]) => `<div class="weapon ${esc(a.kind)} ${S.armed === k ? "armed" : ""}" data-weapon="${esc(k)}"><span class="k">${esc(a.kind)}</span>
    <b>${esc(k.replaceAll("_", " "))}</b><div class="v">${esc(a.villain)}</div><div class="d">${esc(a.desc)}</div></div>`;
  const armedA = S.armed && A[S.armed];
  const callout = armedA && armedA.kind !== "CYBER" || ["HYDRA_STOCK", "HYDRA_BEDS"].includes(S.armed) ? `<div class="result win"><b>🎯 ${esc(armedA.villain)} armed.</b> Move the mouse over the city: the circle shows the blast area. Click to strike, or hit a district directly:
      <div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:6px">${S.scene.districts.map((d) => `<button class="btn small" data-hit="${esc(d.id)}">${esc(d.name)}</button>`).join("")}</div>
      <button class="btn ghost small" id="disarm" style="margin-top:6px">Cancel (Esc)</button></div>` : "";
  $("#tabbody").innerHTML = callout + `<h2>Choose your villain</h2>
    <div class="note">Physical attacks hit the city. Cyber attacks hit S.H.I.E.L.D.'s data. Both are part of the same assault: a fake report or fake stock can hurt civilians as badly as a bomb. Pick one, then click a target in the city.</div>
    <h2>💥 Physical</h2><div class="arsenal">${Object.entries(A).filter(([, a]) => a.kind === "PHYSICAL").map(card).join("")}</div>
    <h2>🧬 Cyber</h2><div class="arsenal">${Object.entries(A).filter(([, a]) => a.kind === "CYBER").map(card).join("")}</div>`;
  document.querySelectorAll("[data-weapon]").forEach((w) => w.addEventListener("click", () => arm(w.dataset.weapon)));
  document.querySelectorAll("[data-hit]").forEach((b) => b.addEventListener("click", () => {
    const d = S.scene.districts.find((x) => x.id === b.dataset.hit); const k = S.armed;
    if (k === "HYDRA_STOCK" || k === "HYDRA_BEDS") {  // aim at the right kind of building in that district
      const f = S.scene.facilities.find((x) => x.d === d.id && (k === "HYDRA_STOCK" ? x.type === "WAREHOUSE" : x.type === "HOSPITAL"));
      return fire(k, f ? f.p : d.center);
    }
    fire(k, d.center);
  }));
  $("#disarm")?.addEventListener("click", () => { disarm(); renderPanel(); });
}
const NEEDS_TARGET = new Set(["PHYSICAL", "SKRULL_INFILTRATOR", "SKRULL_FORGERY", "HYDRA_STOCK", "HYDRA_BEDS", "MYSTERIO_SPOOF"]);
function arm(k) {
  const a = S.cfg.arsenal[k];
  if (a.kind === "CYBER" && !NEEDS_TARGET.has(k)) return fire(k, null);
  S.armed = k; document.body.classList.add("armed");
  const hint = { HYDRA_STOCK: "click near a 📦 warehouse", HYDRA_BEDS: "click near a 🏥 hospital", MYSTERIO_SPOOF: "click a hero badge (or anywhere for the first hero)" }[k]
    || (a.kind === "PHYSICAL" ? "move the mouse over the city, the circle is the blast zone, click to strike" : "click the target");
  $("#armed").textContent = `${a.villain.toUpperCase()} ARMED: ${hint} · Esc to cancel`; $("#armed").classList.remove("hidden");
  if (a.kind === "PHYSICAL") { city.follow = null; city.flyTo([1800, 1600], 2600, 1.05); toast("Aim: zoomed out so you can see the whole city."); }
  renderPanel();
}
function disarm() { S.armed = null; document.body.classList.remove("armed"); $("#armed").classList.add("hidden"); city.setReticle(null); }
const STRIKE_COL = { DIMENSIONAL_BREACH: 0xff2e63, PORTAL_FAILURE: 0xff9f1c, ALIEN_INVASION: 0x4cc9f0, INFRASTRUCTURE_COLLAPSE: 0xffd23f, ENERGY_DISRUPTION: 0x9ef01a };
// An attack of the same type whose zone already covers this point: the gate files it as a duplicate report.
function existingZone(etype, p) {
  return (S.st?.incidents || []).find((i) => i.status !== "RESOLVED" && i.event_type === etype && Math.hypot(i.p[0] - p[0], i.p[1] - p[1]) < i.radius_km * 1000);
}
async function fire(k, p, heroId) {
  const a = S.cfg.arsenal[k];
  disarm();
  let r;
  try { r = await post("/api/attack", { universe_id: S.uid, key: k, x: p?.[0], y: p?.[1], hero_id: heroId }); }
  catch { return; }
  S.attacks.unshift({ ...r, key: k, tick: S.st.tick });
  const win = r.outcome === "ACCEPTED" && r.kind === "CYBER";
  if (r.kind === "PHYSICAL" && p) {
    const ok = r.outcome === "ACCEPTED";
    city.strike(p, STRIKE_COL[a.event_type] || 0xff2e63, !ok);
    city.follow = null; city.flyTo(p, 1300, 0.85);
    if (ok) toast(`💥 ${r.villain} hit ${r.event_id}. Click the attack or any block to see its damage; the green line is the escape route.`);
    else toast(`🛡️ ${r.villain} BLOCKED by S.H.I.E.L.D.: ${r.reason}.${/duplicate/.test(r.reason || "") ? " That spot is already inside this attack's zone. Aim somewhere else or pick another villain." : ""}`);
    S.tab = "log"; await refresh(true);
    if (ok) { await inspectPoint(p, false); showEscape(p); }
    return;
  }
  toast(`${r.villain}: ${r.outcome}${r.damage ? " | " + r.damage : ""}`);
  S.tab = "log"; await refresh(true);
  if (win) $("#tabbody").querySelector(".result")?.scrollIntoView();
}
function tabShields() {
  const d = S.st.defenses, L = S.cfg.defense_layers;
  $("#tabbody").innerHTML = `<h2>S.H.I.E.L.D. shields</h2>
    <div class="note">What-if switches. Turn a defence OFF, launch the matching cyber attack, and watch the damage spread into the mission. This shows why every layer exists. Turn them back on before showing Mission mode.</div>
    ${Object.entries(L).map(([k, v]) => `<div class="shield"><span><b>${esc(v)}</b></span><div class="switch ${d[k] ? "on" : ""}" data-layer="${esc(k)}"></div></div>`).join("")}
    <h2>Which shield stops which villain</h2>
    <table><tr><th>Villain</th><th>Stopped by</th></tr>
    <tr><td>Skrull agent (forged)</td><td>signature</td></tr><tr><td>Skrull infiltrator (stolen key)</td><td>corroboration</td></tr>
    <tr><td>HYDRA stock / beds</td><td>plausibility</td></tr><tr><td>Mysterio spoof</td><td>plausibility (impossible speed)</td></tr>
    <tr><td>Mysterio replay</td><td>replay, then de-duplication</td></tr><tr><td>Ultron flood</td><td>rate limit + de-duplication</td></tr>
    <tr><td>Vulture heist</td><td>signature</td></tr><tr><td>HYDRA ledger rewrite</td><td>always detected by the hash chain</td></tr></table>`;
  document.querySelectorAll("[data-layer]").forEach((s) => s.addEventListener("click", async () => {
    await post("/api/defenses", { layer: s.dataset.layer, on: !s.classList.contains("on") }); await refresh();
  }));
}
function tabLog() {
  const fake = S.st.incidents.filter((i) => i.fake);
  $("#tabbody").innerHTML = `<h2>Attack results</h2>
    ${fake.length ? `<div class="result win"><b>Deceptions that got through:</b> ${fake.map((i) => esc(i.event_id + " " + i.event_type)).join(", ")}. They show as purple ??? domes.</div>` : ""}
    ${Object.keys(S.st.phantom).length ? `<div class="result win"><b>Phantom stock in the plan:</b> ${esc(Object.entries(S.st.phantom).map(([k, v]) => k + " +" + fmt(v)).join(", "))}</div>` : ""}
    ${S.attacks.map((r) => `<div class="result ${r.outcome === "ACCEPTED" && r.kind === "CYBER" ? "win" : r.kind === "CYBER" ? "blocked" : ""}">
      <div class="card .h"><b>${esc(r.villain)}</b> · ${esc(r.key)} · tick ${r.tick} · <span class="pill ${esc(r.outcome)}">${esc(r.outcome)}</span></div>
      <div>${esc(r.reason || "")}${r.target ? " · " + esc(r.target) : ""}</div>
      ${r.damage ? `<div class="unmet">DAMAGE: ${esc(r.damage)}</div>` : r.kind === "CYBER" ? `<div class="okc">No damage: trusted state unchanged = ${r.trusted_state_unchanged ? "YES" : "NO"}</div>` : ""}
      ${r.kind === "PHYSICAL" && r.evidence ? `<div class="note">Sensors confirmed it: ${r.evidence.sensors} anomalous sensors (max z ${r.evidence.max_z}).</div>` : ""}</div>`).join("") || `<div class="note">No attacks yet.</div>`}`;
}

/* ====================================================== MISSION MODE */
function tabBriefing() {
  const st = S.st, ev = st.plan.evac_summary, sum = st.plan.allocation_summary;
  const act = st.incidents.filter((i) => i.status !== "RESOLVED");
  const trapped = act.reduce((a, i) => a + i.trapped, 0), rescued = st.incidents.reduce((a, i) => a + i.rescued, 0);
  const sec = S.mv.security;
  const top = st.plan.evacuation.find((e) => e.fastest);
  const jain = Object.values(sum).map((s) => s.jain_fairness);
  const step = (n, col, title, what, tech, live) => `<div class="step" style="--sc:${col}"><div class="n">${n}</div><div><b>${title}</b><p>${what}</p><div class="tech">${tech}</div><div class="live">LIVE: ${live}</div></div></div>`;
  $("#tabbody").innerHTML = `<h2>How S.H.I.E.L.D. solves the Last Sanctuary</h2>
    <div class="note">The mission asks for safe zones, located people, evacuation priorities and routes, resource monitoring, fair distribution among universes, and adapting to change. Every attack, physical or cyber, runs through this loop:</div>
    <div class="flow">
    ${step(1, "#c77dff", "DETECT · F.R.I.D.A.Y.", "A sensor in every block streams flux, strain, power, distress calls and crowd density. Anomalies against a 7-day baseline are clustered to find where people are hurting.", "Big Data: DuckDB stream, 3.7M-row Parquet history, z-scores, DBSCAN", `${fmt(S.mv.bigdata.rows_ingested)} readings in · ${st.hotspots.length} hotspot(s) found`)}
    ${step(2, "#ff2e63", "VERIFY · Cyber Division", "No report is trusted blindly: signature, replay and rate checks, then the sensors must agree (a stolen key can sign a lie), and stock changes must be physically plausible.", "Cybersecurity: HMAC-SHA256, nonces, token bucket, corroboration, anomaly limits, hash-chained audit", `${fmt(sec.accepted)} accepted · ${fmt(sec.quarantined)} quarantined · ${fmt(sec.rejected)} rejected`)}
    ${step(3, "#ffd23f", "ASSESS · GIS", "The danger zone is a real metric buffer. It is intersected with population blocks, roads and facilities. Blocks become SAFE, CAUTION or UNSAFE.", "Shapely buffers + spatial intersections in UTM metres", `${act.length} active threat(s) · ${fmt(st.stability.people_in_unsafe_zones)} people in unsafe blocks · ${fmt(trapped)} trapped`)}
    ${step(4, "#2ec4ff", "EVACUATE · Captain America", "Triage: worst hazard first, vulnerable people count double. Each block gets the nearest SAFE shelter with room, using the recommended route: the one that trades a little time for much less danger. Blocked roads are removed from the map entirely.", "NetworkX Dijkstra, cost = time × (1 + 4 × threat)", top ? `top block ${esc(top.origin)}: recommended ${top.travel_min} min, risk ${top.max_risk} vs fastest ${top.fastest.travel_min} min, risk ${top.fastest.max_risk}` : `${fmt(ev.spare_shelter)} free shelter places`)}
    ${step(5, "#3ddc97", "SHARE FAIRLY · Nick Fury", "Demand follows people to shelters and hospitals. When stock is short, it is split by weighted max-min fairness (raise the worst-off first), then shipped from the cheapest reachable depot. Shortages are reported, never hidden.", "Water-filling allocation, Jain fairness index", `Jain ${jain.map((j) => j.toFixed(2)).join(" / ")} · unmet ${Object.entries(sum).filter(([, s]) => s.unmet).map(([r, s]) => r + " " + fmt(s.unmet)).join(", ") || "none"}`)}
    ${step(6, "#ff9f1c", "MULTIVERSE RELIEF · Doctor Strange", "When a universe runs out of shelter space or stock, Sling Ring portals carry refugees and supplies from quieter universes. Donors keep a safety reserve first.", "Capacity-limited portal transfers, signed manifests", `${S.mv.transfers.length} transfer(s) in flight · ${S.mv.relief.length} waiting for approval`)}
    ${step(7, "#ff2e63", "RESPOND · Avengers", "The best-matched hero is dispatched (capability, speed, distance). Heroes rescue trapped civilians, clear roads, restore power or contain the breach, and change the world state.", "Score = 0.40 capability + 0.25 mobility + 0.20 availability + 0.15 access", `${fmt(rescued)} civilians rescued by heroes · ${st.missions.length} mission(s) active`)}
    ${step(8, "#c77dff", "ADAPT", "New attack? Only affected plans are recomputed, and convoys on broken roads are rerouted. The city is never rebuilt from scratch.", "Event-driven world state, 1 tick = 5 sim-minutes", `${S.st.evacuations.filter((e) => e.rerouted).length} convoy(s) rerouted so far`)}
    </div>`;
}

function who(name, color, text) {
  return `<div class="who"><div class="av" style="background:${color}">${esc(name.split(" ").map((w) => w[0]).join("").slice(0, 2))}</div><div><b>${esc(name)}</b><p>${text}</p></div></div>`;
}
function tabCommand() {
  const st = S.st, p = st.plan, sum = p.allocation_summary, ev = p.evac_summary, stb = st.stability;
  const rows = Object.entries(sum).map(([r, s]) => `<tr><td>${esc(r)}</td><td class="num">${fmt(s.net_demand)}</td><td class="num">${fmt(s.supply)}</td><td class="num">${fmt(s.allocated)}</td><td class="num ${s.unmet ? "unmet" : "okc"}">${fmt(s.unmet)}</td><td class="num">${pct(s.min_coverage)}</td><td class="num">${s.jain_fairness}</td></tr>`).join("");
  const relief = S.mv.relief.map((r) => `<div class="card" style="--c:#ff9f1c"><div class="h"><span>${esc(r.portal_id)} ${esc(r.from)} → ${esc(r.to)}</span><span>${fmt(r.qty)} ${esc(r.resource)}</span></div><div class="s">${esc(r.reason)}</div></div>`).join("")
    || (S.mv.universes.some((u) => Object.keys(u.shortages).length) ? `<div class="note unmet">Shortages exist, but no universe can spare that stock without dipping below its own safety reserve. Reported, not hidden.</div>` : `<div class="note">No universe needs outside help.</div>`);
  $("#tabbody").innerHTML = who("Nick Fury", "#ffd23f", "Director of S.H.I.E.L.D. The system recommends and Fury approves. Supplies, heroes and portals need his clearance.") + `
    <div class="kpis"><div class="kpi"><b>${stb.index}</b><span>stability</span></div><div class="kpi"><b>${fmt(stb.people_in_unsafe_zones)}</b><span>in danger</span></div><div class="kpi"><b>${fmt(ev.unsheltered)}</b><span>no shelter</span></div><div class="kpi"><b>${fmt(ev.unmet_beds)}</b><span>beds short</span></div></div>
    <h2>Fair resource plan (3-day horizon)</h2>
    <table><tr><th>Resource</th><th class="num">Need</th><th class="num">Stock</th><th class="num">Plan</th><th class="num">Unmet</th><th class="num">Worst</th><th class="num">Jain</th></tr>${rows}</table>
    <div style="display:flex;gap:6px;margin:8px 0;flex-wrap:wrap">
      <button class="btn ok" data-approve="evacuation">Approve ${p.evacuation.length} evac moves</button>
      <button class="btn ok" data-approve="allocation">Approve ${p.allocation.length} supply runs</button>
      <button class="btn ok" data-approve="heroes">Dispatch ${p.heroes.length} heroes</button>
      <button class="btn ok" data-approve="relief" data-global="1">Open ${S.mv.relief.length} portal transfers</button></div>
    <h2>Multiverse relief (Sling Ring portals)</h2>${relief}
    <h2>Supply runs awaiting approval</h2>${p.allocation.slice(0, 10).map((a) => `<div class="card" style="--c:#ffd23f"><div class="h"><span>${esc(a.source)} → ${esc(a.dest)}</span><span>${fmt(a.qty)} ${esc(a.unit)} ${esc(a.resource)}</span></div><div class="s">${esc(a.reason)}</div></div>`).join("") || `<div class="note">None.</div>`}`;
  bindApprove();
}
function bindApprove() {
  document.querySelectorAll("[data-approve]").forEach((b) => b.addEventListener("click", async () => {
    const r = await post("/api/approve", { universe_id: b.dataset.global ? null : S.uid, what: b.dataset.approve });
    toast(`Approved: ${r.evacuation} evac, ${r.allocation} supply, ${r.heroes} heroes, ${r.relief} portal`); refresh();
  }));
}
function tabEvac() {
  const st = S.st, ev = st.plan.evac_summary, act = st.evacuations;
  $("#tabbody").innerHTML = who("Steve Rogers", "#2ec4ff", "Captain America runs the evacuation. Click any block in the city to see its best escape route, or pick a planned move below.") + `
    <div class="kpis"><div class="kpi"><b>${act.length}</b><span>convoys</span></div><div class="kpi"><b>${fmt(act.reduce((a, e) => a + e.people, 0))}</b><span>moving</span></div><div class="kpi"><b>${fmt(ev.spare_shelter)}</b><span>free shelter</span></div><div class="kpi"><b>${act.filter((e) => e.rerouted).length}</b><span>rerouted</span></div></div>
    ${S.lastRoute ? `<div class="card" style="--c:#3ddc97"><div class="h"><span>🟢 Recommended route</span><span>${S.lastRoute.rec.travel_min} min · risk ${S.lastRoute.rec.max_risk}</span></div>
      ${S.lastRoute.fast ? `<div class="h"><span>🔴 Naive fastest</span><span>${S.lastRoute.fast.travel_min} min · risk ${S.lastRoute.fast.max_risk}</span></div>` : ""}<div class="s">${esc(S.lastRoute.why)}</div></div>` : ""}
    <div class="note">${ev.unsheltered ? `<span class="unmet">${fmt(ev.unsheltered)} people have no local shelter, so portal evacuation to another universe is recommended.</span>` : "Every unsafe block has a shelter assignment."}</div>
    <button class="btn ok" data-approve="evacuation">Approve ${st.plan.evacuation.length} planned moves</button>
    <h2>Priority queue (click to see the optimal route)</h2>
    <table><tr><th>#</th><th>Block → shelter</th><th class="num">People</th><th class="num">Rec. min</th><th class="num">Risk</th><th class="num">Fastest risk</th></tr>
    ${st.plan.evacuation.slice(0, 25).map((e, i) => `<tr data-plan="${i}" style="cursor:pointer" title="${esc(e.reason)}"><td>${e.rank || "MED"}</td><td>${esc(e.origin || "-")} → ${esc(e.dest)}</td><td class="num">${fmt(e.people)}</td><td class="num">${e.travel_min}</td><td class="num">${e.max_risk ?? "-"}</td><td class="num ${e.fastest && !e.fastest.same ? "unmet" : ""}">${e.fastest ? e.fastest.max_risk : "-"}</td></tr>`).join("")}</table>
    <h2>Convoys on the road</h2>${act.slice(0, 20).map((e) => `<div class="card"><div class="h"><span>${esc(e.id)} ${esc(e.kind)} ${esc(e.origin || "")} → ${esc(e.dest)}</span><span class="pill ${esc(e.status)}">${esc(e.status)}</span></div><div class="s">${fmt(e.people)} people · ${e.travel_min} min · ${e.remaining} ticks left${e.rerouted ? " · <b>rerouted</b>" : ""}</div></div>`).join("") || `<div class="note">No convoys moving.</div>`}`;
  bindApprove();
  document.querySelectorAll("[data-plan]").forEach((r) => r.addEventListener("click", () => {
    const e = st.plan.evacuation[+r.dataset.plan];
    const rec = { xy: e.xy, travel_min: e.travel_min, max_risk: e.max_risk };
    S.lastRoute = { rec, fast: e.fastest, why: e.fastest?.same ? "Fastest route is already the safest." : `Recommended trades ${(e.travel_min - (e.fastest?.travel_min || e.travel_min)).toFixed(1)} min for lower peak threat (${e.fastest?.max_risk} → ${e.max_risk}).` };
    city.showRoutes(rec, e.fastest && !e.fastest.same ? e.fastest : null); city.flyTo(e.xy[Math.floor(e.xy.length / 2)], 900, 0.95); tabEvac();
  }));
}
function tabHeroes() {
  const st = S.st, active = st.incidents.filter((i) => i.status === "ACTIVE");
  const recs = st.plan.heroes;
  $("#tabbody").innerHTML = `<h2>Avengers Response Unit</h2>
    <div class="note">Pick a hero for their point of view. The camera rides with them, and you see their mission, what they have solved and how many civilians they pulled out. Heroes rescue trapped people, clear roads, restore power and contain breaches.</div>
    ${recs.map((r) => `<div class="card" style="--c:#c77dff"><div class="h"><span>⭐ Recommended: ${esc(r.hero_name)} → ${esc(r.incident)}</span><span>score ${r.score}</span></div><div class="s">${esc(r.reason)}</div></div>`).join("")}
    ${recs.length ? `<button class="btn ok" data-approve="heroes">Fury: dispatch recommended</button>` : ""}
    ${st.heroes.map((h) => `<div class="card" style="--c:${h.visiting ? "#ff9f1c" : hex(PALETTES[S.uid].accent)}"><div class="h"><span>${esc(h.name)}${h.visiting ? " (from " + esc(h.home) + ")" : ""}</span><span class="pill ${esc(h.availability)}">${esc(h.availability)}</span></div>
      <div class="s">${esc(h.capabilities.join(" · "))} · ${h.speed} km/h · ${h.missions} missions · ${fmt(h.rescued_total)} rescued</div>
      <div style="display:flex;gap:5px;margin-top:4px;flex-wrap:wrap"><button class="btn small" data-pov="${esc(h.hero_id)}">🎥 Hero POV</button>
      ${h.availability === "AVAILABLE" && active.length && !h.visiting ? `<select data-inc="${esc(h.hero_id)}">${active.map((i) => `<option>${esc(i.event_id)}</option>`).join("")}</select><button class="btn small ok" data-send="${esc(h.hero_id)}">Send</button>` : ""}</div></div>`).join("")}`;
  bindApprove();
  document.querySelectorAll("[data-pov]").forEach((b) => b.addEventListener("click", () => { S.pov = b.dataset.pov; city.followHero(S.pov); renderHeroCam(); }));
  document.querySelectorAll("[data-send]").forEach((b) => b.addEventListener("click", async () => {
    const inc = document.querySelector(`[data-inc="${b.dataset.send}"]`).value;
    await post(`/api/heroes/dispatch?universe_id=${encodeURIComponent(S.uid)}&hero_id=${encodeURIComponent(b.dataset.send)}&incident_id=${encodeURIComponent(inc)}`);
    S.pov = b.dataset.send; city.followHero(S.pov); refresh();
  }));
}
function renderHeroCam() {
  const h = S.pov && S.st.heroes.find((x) => x.hero_id === S.pov);
  if (!h) { $("#herocam").classList.add("hidden"); return; }
  const ini = h.name.replace(/\(.*\)/, "").trim().split(" ").map((w) => w[0]).join("").slice(0, 2);
  const inc = h.mission && S.st.incidents.find((i) => i.event_id === h.mission.incident);
  $("#herocam").className = "comic"; $("#herocam").style.setProperty("--hc", hex(PALETTES[S.uid].accent));
  $("#herocam").innerHTML = `<div class="portrait">${esc(ini)}</div><div style="flex:1;min-width:0">
    <h3>${esc(h.name)} <span class="pill ${esc(h.availability)}">${esc(h.availability)}</span></h3>
    <div>${h.mission ? `🎯 <b>${esc(h.mission.status)}</b> → ${esc(h.mission.incident)} ${inc ? esc(inc.event_type) + " in " + esc(inc.district_names.join(", ")) + " · " + fmt(inc.trapped) + " trapped" : ""}` : "On standby at a S.H.I.E.L.D. field station."}</div>
    <div class="s">🦸 ${h.missions} missions solved · <b class="okc">${fmt(h.rescued_total)} civilians rescued</b> · ${esc(h.capabilities.join(" · "))}</div>
    <div class="log">${h.log.map((l) => `<div>✔ tick ${l.tick}: ${esc(l.incident)} ${esc(l.event_type)} (${esc(l.universe)}): ${esc(l.outcome)}</div>`).join("") || "<div class='s'>No missions solved yet.</div>"}</div>
    <button class="btn small" id="pov-exit">Exit POV</button></div>`;
  $("#pov-exit").addEventListener("click", () => { S.pov = null; city.follow = null; renderHeroCam(); city.flyTo([1800, 1500], 3300, 0.9); });
}
async function tabData() {
  const a = await api(`/api/analytics/${S.uid}`);
  if (S.tab !== "data") return;
  const s = a.stats, q = a.queries; const trend = q.distress_trend.rows; const mx = Math.max(1, ...trend.map((r) => r[1]));
  $("#tabbody").innerHTML = who("F.R.I.D.A.Y.", "#c77dff", "Tony Stark's AI runs the Big Data layer.") + `
    <div class="kpis"><div class="kpi"><b>${(s.history_rows / 1e6).toFixed(2)}M</b><span>history rows</span></div><div class="kpi"><b>${fmt(s.rows_ingested)}</b><span>live rows</span></div><div class="kpi"><b>${fmt(s.sensors)}</b><span>sensors</span></div><div class="kpi"><b>${s.last_ingest_ms}</b><span>ms/batch</span></div></div>
    <h2>Located populations (DBSCAN hotspots)</h2>
    <table><tr><th>Hotspot</th><th class="num">Sensors</th><th class="num">People</th><th class="num">Vuln.</th><th>Signal</th></tr>${a.hotspots.map((h) => `<tr><td>${esc(h.hotspot_id)}</td><td class="num">${h.sensors}</td><td class="num">${fmt(h.people_in_area)}</td><td class="num">${fmt(h.vulnerable_in_area)}</td><td>${esc(h.dominant_signal)}</td></tr>`).join("") || `<tr><td colspan=5>No anomaly clusters.</td></tr>`}</table>
    <h2>Distress calls, last 24 ticks</h2><div class="bars">${trend.map((r) => `<i style="height:${(r[1] / mx) * 100}%"></i>`).join("")}</div>
    <h2>Depletion forecast</h2><table><tr><th>Facility</th><th>Resource</th><th class="num">Stock</th><th class="num">Hours left</th></tr>${a.depletion.slice(0, 10).map((d) => `<tr><td>${esc(d.facility_name)}</td><td>${esc(d.resource)}</td><td class="num">${fmt(d.available)}</td><td class="num ${d.hours_left < 24 ? "unmet" : ""}">${d.hours_left}</td></tr>`).join("")}</table>
    <h2>DuckDB: district pulse</h2><div class="mono">${esc(q.district_pulse.sql)} (${q.district_pulse.ms} ms)</div>
    <table><tr>${q.district_pulse.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>${q.district_pulse.rows.map((r) => `<tr>${r.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</table>`;
}
async function tabCyber() {
  await refreshSec(); if (S.tab !== "cyber") return;
  const s = S.sec;
  $("#tabbody").innerHTML = who("Maria Hill", "#ff2e63", "S.H.I.E.L.D. Cyber Division. Every message passes a 9-step gate before it can touch the mission.") + `
    <div class="kpis"><div class="kpi"><b>${fmt(s.stats.received)}</b><span>received</span></div><div class="kpi"><b>${fmt(s.stats.accepted)}</b><span>accepted</span></div><div class="kpi"><b>${fmt(s.stats.quarantined)}</b><span>quarantined</span></div><div class="kpi"><b>${fmt(s.stats.rejected)}</b><span>rejected</span></div></div>
    <div>Audit ledger (${fmt(s.ledger.length)} entries): ${s.ledger.intact ? `<b class="okc">INTACT</b>` : `<b class="unmet">TAMPERED at entry ${s.ledger.broken_at}</b>`}</div>
    <h2>Quarantine</h2>${s.quarantine.map((q) => `<div class="card" style="--c:#ffd23f"><div class="h"><span>${esc(q.id)} ${esc(q.kind)}</span><span>${esc(q.source)}</span></div><div class="mono">${esc(JSON.stringify(q.payload))}</div></div>`).join("") || `<div class="note">Empty.</div>`}
    <h2>Security events</h2><table><tr><th>Tick</th><th>Threat</th><th>Outcome</th><th>Reason</th></tr>${s.events.slice(0, 30).map((e) => `<tr><td>${e.tick}</td><td>${esc(e.threat)}</td><td><span class="pill ${esc(e.outcome)}">${esc(e.outcome)}</span></td><td>${esc(e.reason)}</td></tr>`).join("")}</table>`;
}

/* ========================================================== ZERO HOUR */
// Problem Statement 02 crisis: a primary sanctuary collapses. Runs in parallel with everything else.
S.zin = { facility_id: "", people: 100, healthy: 23, cars: 4, car_seats: 4, ambulances: 4, stretchers: 2, nearest_hospital_beds: 23, stranded: true };
const TRI = (t) => `<span class="tri ${esc(t)}">${esc(t)}</span>`;
function zNone() { $("#tabbody").innerHTML = `<h2>No Zero Hour yet</h2><div class="note">Open the <b>Zero Hour</b> tab and launch the crisis first.</div>`; }
function tabZLaunch() {
  const z = S.st.zero_hour;
  const shelters = S.scene.facilities.filter((f) => f.type === "SHELTER").map((f) => ({ ...f, d: S.st.facilities[f.id] })).filter((f) => f.d.status !== "OFFLINE");
  const primary = shelters.slice().sort((a, b) => b.d.occupancy - a.d.occupancy || b.d.capacity - a.d.capacity)[0];
  const zin = S.zin; const seatsTotal = zin.cars * zin.car_seats, pax = zin.cars * (zin.car_seats - 1);
  const status = z ? `<div class="kpis"><div><b>${esc(z.clock)}</b>T+${z.now} min</div><div><b>${(z.counts.RED || 0)}/${(z.counts.YELLOW || 0)}/${(z.counts.GREEN || 0)}</b>red / yellow / green</div>
      <div><b>${z.people.filter((p) => p.status === "ARRIVED").length}/${z.people.length}</b>safe in a bed or shelter</div></div>
      <div class="card" style="--c:#39ff88"><b>${esc(z.status === "ACTIVE" ? "ZERO HOUR ACTIVE" : "ZERO HOUR COMPLETE")}</b> at ${esc(z.sanctuary.name)} (${esc(z.event_id)})${z.revisions ? ` · re-planned ${z.revisions}x after new attacks` : ""}
      ${z.log.slice(-4).reverse().map((l) => `<div class="s">T${l.tick}: ${esc(l.text)}</div>`).join("")}</div>
      <div style="display:flex;gap:6px;margin:6px 0"><button class="btn" id="z-fly">🎥 Fly to crisis</button><button class="btn" id="z-slow">🐢 Slow motion</button><button class="btn ghost" id="z-normal">Normal speed</button></div>
      <button class="zbig stop" id="z-stop">Stand down Zero Hour</button>` : "";
  $("#tabbody").innerHTML = `<h2>⚡ Zero Hour: collapse of a primary sanctuary</h2>
    <div class="note">A sanctuary everyone relied on suddenly becomes unsafe. S.H.I.E.L.D. marks it UNSAFE, triages everyone inside,
      sends the most critical to the nearest trauma beds first, re-shelters the healthy, books vehicles trip by trip and sends each driver a signed order.
      It runs <b>in parallel</b>: attacks, evacuations and supply runs elsewhere keep going, but Zero Hour books its beds and places first.</div>
    ${status || `<div class="zform">
      <label class="wide">Sanctuary that collapses (or click a ⛺ in the city)<select id="z-fac">${shelters.map((f) => `<option value="${esc(f.id)}" ${(zin.facility_id || primary?.id) === f.id ? "selected" : ""}>${esc(f.name)} · ${fmt(f.d.occupancy)}/${fmt(f.d.capacity)} ${f.id === primary?.id ? "(primary)" : ""}</option>`).join("")}</select></label>
      <label>People inside at collapse<input type="number" data-z="people" value="${zin.people}" min="1" max="2000"></label>
      <label>Of whom healthy (re-shelter)<input type="number" data-z="healthy" value="${zin.healthy}" min="0"></label>
      <label>Cars available<input type="number" data-z="cars" value="${zin.cars}" min="0" max="30"></label>
      <label>Seats per car (incl. driver)<input type="number" data-z="car_seats" value="${zin.car_seats}" min="2" max="9"></label>
      <label>Ambulances<input type="number" data-z="ambulances" value="${zin.ambulances}" min="0" max="30"></label>
      <label>Stretchers per ambulance<input type="number" data-z="stretchers" value="${zin.stretchers}" min="1" max="4"></label>
      <label class="wide">Free beds left at the nearest hospital<input type="number" data-z="nearest_hospital_beds" value="${zin.nearest_hospital_beds}" min="0"></label>
      <label class="wide" style="flex-direction:row;gap:6px;align-items:center"><input type="checkbox" data-z="stranded" ${zin.stranded ? "checked" : ""}> Stranded civilians along the roads (cars collect them on the way)</label></div>
      <div class="note">Transport check: ${zin.cars} cars × ${zin.car_seats} seats = ${seatsTotal} seats − ${zin.cars} drivers = <b>${pax} passengers per wave</b>.
        ${zin.people - zin.healthy} injured need hospital beds; critical (RED) patients ride alone in an ambulance.</div>
      <button class="zbig" id="z-go">⚡ TRIGGER ZERO HOUR</button>`}`;
  document.querySelectorAll("[data-z]").forEach((i) => i.addEventListener("input", () => { S.zin[i.dataset.z] = i.type === "checkbox" ? i.checked : Number(i.value); }));
  $("#z-fac")?.addEventListener("change", (e) => { S.zin.facility_id = e.target.value; const f = S.scene.facilities.find((x) => x.id === e.target.value); city.flyTo(f.p, 900, 0.8); });
  $("#z-go")?.addEventListener("click", launchZero);
  $("#z-stop")?.addEventListener("click", async () => { await post("/api/zerohour/stop", { universe_id: S.uid }); await post("/api/sim/normal"); S.tab = "zlaunch"; refresh(true); });
  $("#z-fly")?.addEventListener("click", () => { city.follow = null; city.flyTo(z.zone.p, 1500, 0.75); });
  $("#z-slow")?.addEventListener("click", async () => { await post("/api/sim/slow"); toast("Slow motion: 5 sim-minutes every 3 seconds"); });
  $("#z-normal")?.addEventListener("click", async () => { await post("/api/sim/normal"); toast("Normal speed"); });
}
async function launchZero() {
  const fid = S.zin.facility_id || $("#z-fac")?.value;
  const r = await post("/api/zerohour", { universe_id: S.uid, ...S.zin, facility_id: fid });
  await post("/api/sim/slow");
  toast(`ZERO HOUR: ${r.sanctuary} collapsed. ${r.trips} signed vehicle trips planned. Slow motion on.`);
  S.tab = "ztriage"; await refresh(true);
  city.follow = null; city.flyTo(S.st.zero_hour.zone.p, 1500, 0.75);
}
function tabZTriage() {
  const z = S.st.zero_hour; if (!z) return zNone();
  const c = z.counts, unmet = z.people.filter((p) => p.status.startsWith("UNMET"));
  $("#tabbody").innerHTML = `<h2>Triage board (START method)</h2>
    <div class="note"><b>RED</b> = treat immediately (e.g. severe head injury): nearest full hospital, alone in an ambulance. <b>YELLOW</b> = urgent but stable: hospital or medical centre.
      <b>GREEN</b> = healthy enough to re-shelter: by car to the nearest safe shelter. Beds go in this priority order, not first-come-first-served.</div>
    <div class="kpis"><div><b style="color:#ff2e3e">${c.RED || 0}</b>RED</div><div><b style="color:#ffd23f">${c.YELLOW || 0}</b>YELLOW</div><div><b>${c.GREEN || 0}</b>GREEN</div></div>
    ${unmet.length ? `<div class="unmet">UNMET NEED: ${unmet.length} people have no bed or place within reach. Reported, not hidden: candidates for portal evacuation.</div>` : `<div class="okc">Everyone has a bed or a place within capacity.</div>`}
    <table><tr><th>#</th><th>ID</th><th>Age</th><th>Condition</th><th>Triage</th><th>Goes to</th><th>Vehicle</th><th>ETA</th><th>Status</th></tr>
    ${z.people.map((p, i) => `<tr><td>${i + 1}</td><td>${esc(p.id)}</td><td>${p.age}</td><td>${esc(p.condition)}</td><td>${TRI(p.triage)}</td><td>${esc(p.dest_name || "-")}</td><td>${esc(p.vehicle || "-")}</td><td>${esc(p.eta || "-")}</td><td><span class="pill ${p.status === "ARRIVED" ? "ON" : p.status === "IN_TRANSIT" ? "DEGRADED" : p.status.startsWith("UNMET") ? "ACTIVE" : ""}">${esc(p.status.replaceAll("_", " "))}</span></td></tr>`).join("")}</table>`;
}
function tabZFleet() {
  const z = S.st.zero_hour; if (!z) return zNone();
  const inp = z.inputs, veh = {};
  for (const t of z.trips) { (veh[t.vehicle] ||= { type: t.type, crew: t.crew, trips: 0, people: 0, now: "standby" }); veh[t.vehicle].trips++; veh[t.vehicle].people += t.people.length;
    if (t.status === "EN ROUTE" || t.status === "RETURNING") veh[t.vehicle].now = `${t.status.toLowerCase()} (${t.trip_id})`; }
  const st = z.stranded;
  $("#tabbody").innerHTML = `<h2>Fleet and dispatch orders</h2>
    <div class="note">${inp.cars} cars × ${inp.car_seats} seats − ${inp.cars} drivers = <b>${inp.cars * (inp.car_seats - 1)} passengers per wave</b>; ${inp.ambulances} ambulances × ${inp.stretchers} stretchers.
      Vehicles shuttle: load at the triage point, drive the safest open route, unload, come back for the next group.
      Each order is signed (HMAC-SHA256) and logged in the tamper-evident ledger, so a Mysterio-style fake order would fail verification.</div>
    <table><tr><th>Vehicle</th><th>Crew</th><th class="num">Trips</th><th class="num">People</th><th>Now</th></tr>
    ${Object.entries(veh).map(([k, v]) => `<tr><td>${v.type === "AMBULANCE" ? "🚑" : "🚗"} ${esc(k)}</td><td>${esc(v.crew)}</td><td class="num">${v.trips}</td><td class="num">${v.people}</td><td>${esc(v.now)}</td></tr>`).join("")}</table>
    ${st.length ? `<h2>Stranded civilians found on the roads</h2>${st.map((g) => `<div class="s">🆘 ${esc(g.id)}: ${g.people} ${g.people === 1 ? "person" : "people"} in ${esc(g.district)} → ${g.vehicle ? `${esc(g.vehicle)} ${g.on_the_way ? "<b>collects them on the way</b>" : "pickup run"} (+${g.detour_min} min) to ${esc(g.dest_name)}` : esc(g.status)}</div>`).join("")}` : ""}
    <h2>Orders to drivers (${z.trips.length})</h2>
    ${z.trips.map((t) => `<div class="order ${esc(t.type)}"><div class="h"><b>${esc(t.trip_id)}</b> · <span class="pill ${t.status === "DONE" ? "ON" : t.status === "EN ROUTE" ? "DEGRADED" : ""}">${esc(t.status)}</span> ${t.triage.map(TRI).join(" ")}</div>
      <div>${esc(t.order)}</div><div class="sig">sig ${esc(t.signature)}… ${t.verified ? "✓ verified by driver terminal" : "✗ INVALID"}</div></div>`).join("")}`;
}
function tabZBeds() {
  const z = S.st.zero_hour; if (!z) return zNone();
  const nh = z.facilities.find((f) => f.nearest);
  $("#tabbody").innerHTML = `<h2>Beds, places and re-prioritised supplies</h2>
    <div class="note">Capacity is a hard limit: nobody is sent to a full building. ${nh ? `The nearest hospital, <b>${esc(nh.name)}</b>, had only <b>${z.inputs.nearest_hospital_beds}</b> free beds, so the ${z.inputs.nearest_hospital_beds} highest-priority patients go there and the rest are routed to the next nearest hospital.` : ""}
      Buildings receiving Zero Hour people are raised first in Nick Fury's fair allocation (overcrowding boost), so supplies follow the people.</div>
    ${z.facilities.map((f) => { const c = f.pct >= 1 ? "#ff2e3e" : f.pct >= 0.9 ? "#ffd23f" : "#39ff88";
      return `<div class="card" style="--c:${c}"><div class="h"><b>${f.type === "SHELTER" ? "⛺" : "🏥"} ${esc(f.name)}</b>${f.nearest ? " <span class='pill DEGRADED'>nearest hospital</span>" : ""}<span>${fmt(f.occupancy)} / ${fmt(f.capacity)} (${pct(f.pct)})</span></div>
      <div class="bar2"><i style="width:${Math.min(100, f.pct * 100)}%;background:${c}"></i></div>
      <div class="s">Zero Hour: ${f.zero_hour_in} assigned · ${f.arrived} arrived${f.pct >= 0.9 ? " · <b>OVERCROWDING RISK</b>" : ""}</div>
      <div class="s">Supplies now planned: ${Object.entries(f.supplies).map(([r, q]) => `${esc(r)} ${fmt(q)}`).join(" · ") || "stock already covers the need"}</div></div>`; }).join("")}
    <h2>Resource coverage (all destinations)</h2>
    <table><tr><th>Resource</th><th class="num">Unmet</th><th class="num">Worst coverage</th><th class="num">Jain</th></tr>
    ${Object.entries(S.st.plan.allocation_summary).map(([r, v]) => `<tr><td>${esc(r)}</td><td class="num ${v.short ? "unmet" : ""}">${fmt(v.unmet)} ${esc(v.unit)}</td><td class="num">${pct(v.min_coverage)}</td><td class="num">${v.jain_fairness}</td></tr>`).join("")}</table>`;
}
function tabZCompare() {
  const z = S.st.zero_hour; if (!z) return zNone();
  const c = z.compare, b = c.before, a = c.after, o = c.original_under_new, tv = c.triage_vs_fifo, nh = c.nearest_hospital_only;
  const row = (k, x, y, goodDown) => { const cls = x === y ? "" : (y < x) === !!goodDown ? "better" : "worse"; return `<tr><td>${k}</td><td class="num">${fmt(x)}</td><td class="num ${cls}">${fmt(y)}</td></tr>`; };
  const sup = Object.entries(o.supplies_to_collapsed).map(([r, q]) => `${r} ${fmt(q)}`).join(", ") || "none";
  const lost = Object.entries(o.lost_stock).map(([r, q]) => `${r} ${fmt(q)}`).join(", ") || "none";
  $("#tabbody").innerHTML = `<h2>Original plan vs revised plan</h2>
    <div class="note">The original plan was made before the collapse. Under the new constraints it is broken; the revised plan is what S.H.I.E.L.D. runs now.</div>
    <h2>If we kept the original plan</h2>
    <div class="card" style="--c:#ff2e63">
      <div>👥 ${fmt(o.people_sent_to_collapsed)} evacuees still heading to the collapsed sanctuary → revised: <b class="okc">${fmt(c.revised.people_sent_to_collapsed)}</b></div>
      <div>🚧 ${fmt(o.routes_now_blocked)} planned routes now cross blocked roads → revised: <b class="okc">${fmt(c.revised.routes_now_blocked)}</b></div>
      <div>📦 Supplies still addressed to the collapsed site: ${esc(sup)} → revised: <b class="okc">none</b></div>
      <div>💥 Stock lost in the collapse: ${esc(lost)}</div></div>
    <h2>Safety and capacity</h2>
    <table><tr><th></th><th class="num">Before</th><th class="num">After</th></tr>
      ${row("Safe shelters", b.safe_shelters, a.safe_shelters)}${row("Total safe capacity", b.safe_capacity, a.safe_capacity)}
      ${row("Spare shelter places", b.spare_places, a.spare_places)}${row("Free hospital beds", b.free_beds, a.free_beds)}
      ${row("Evacuation moves planned", b.evac_moves, a.evac_moves)}${row("People cut off by debris (heroes must clear roads)", b.unsheltered, a.unsheltered, true)}
      ${Object.keys(a.resources).map((r) => row(`${r} unmet (${a.resources[r].unit})`, b.resources[r].unmet, a.resources[r].unmet, true)).join("")}</table>
    <h2>Triage order vs first-come-first-served</h2>
    <table><tr><th></th><th class="num">First come</th><th class="num">Triage (ours)</th></tr>
      ${row("Severe head injury reaches hospital (min)", tv.fifo.head_injury_min, tv.triage.head_injury_min, true)}
      ${row("Critical (RED) average arrival (min)", tv.fifo.red_avg_min, tv.triage.red_avg_min, true)}
      ${row("Last critical patient arrives (min)", tv.fifo.red_worst_min, tv.triage.red_worst_min, true)}
      ${row("Everyone placed by (min)", tv.fifo.all_done_min, tv.triage.all_done_min, true)}
      ${row("People with unmet need", tv.fifo.unmet, tv.triage.unmet, true)}</table>
    <h2>"Send everyone to the nearest hospital"</h2>
    <div class="card" style="--c:#ffd23f">${esc(nh.hospital || "-")} has ${nh.beds} free beds for ${nh.injured} injured: that naive plan would overload it by <b class="unmet">${nh.over_capacity}</b> patients.
      Our plan never exceeds a bed limit; the overflow goes to the next hospitals by road time.</div>`;
}

/* ======================================================= inspector */
function closeInspector() { S.inspect = null; $("#inspector").classList.add("hidden"); }
function districtAt(p) { return S.scene.districts.find((d) => inPoly(p, d.ring)); }
function cellAt(p) { return S.scene.cells.find((c) => inPoly(p, c.ring)); }
async function inspectPoint(p, fly = true) {
  const d = districtAt(p); if (!d) return;
  const c = cellAt(p);
  S.inspect = { kind: "point", p };
  const roll = S.st.districts.find((x) => x.district_id === d.id);
  const cs = c && S.st.cells[c.id];
  const incs = S.st.incidents.filter((i) => i.districts.includes(d.id) && i.status !== "RESOLVED");
  const facIds = new Set(S.scene.facilities.filter((f) => f.d === d.id).map((f) => f.id));
  if (!S.sec || fly) await refreshSec().catch(() => {});
  const cyber = (S.sec?.events || []).filter((e) => [...facIds].some((f) => String(e.entity).includes(f)) || (e.kind === "INCIDENT" && e.universe === S.uid && incs.length === 0 && false)).slice(0, 5);
  const sfx = { DIMENSIONAL_BREACH: "SKRRAAAK!", ALIEN_INVASION: "CHITAURI!", INFRASTRUCTURE_COLLAPSE: "KRA-KOOM!", ENERGY_DISRUPTION: "BZZZT!", PORTAL_FAILURE: "VWORP!" };
  $("#inspector").className = "comic";
  $("#inspector").innerHTML = `<span class="x" id="ix">✕</span><h3>${esc(d.name)}</h3>
    <div class="s">${fmt(roll.population)} people (${fmt(roll.vulnerable)} vulnerable) · 🏥 ${roll.hospitals} ⛺ ${roll.shelters} 📦 ${roll.warehouses} · offline ${roll.offline} · blocked roads ${roll.roads_blocked}</div>
    ${cs ? `<div>Block ${esc(c.id)}: <b>${fmt(cs[0])}</b> people · <span class="pill ${cs[1] === "UNSAFE" ? "ACTIVE" : cs[1] === "CAUTION" ? "DEGRADED" : "ON"}">${esc(cs[1])}</span> hazard ${cs[2]} · evacuated ${fmt(cs[3])}</div>` : ""}
    <h2 style="font-size:19px">Attacks on this district</h2>
    ${incs.map((i) => `<div class="attack-card"><span class="sfx">${i.fake ? "???" : sfx[i.event_type]}</span> <b>${esc(i.event_id)} ${esc(i.event_type)}</b> <span class="pill ${esc(i.status)}">${esc(i.status)}</span>
      ${i.villain ? `<div>by <b>${esc(i.villain)}</b></div>` : ""}<div class="s">${esc(i.reference)}</div>
      <div>👥 ${fmt(i.exposed)} exposed · ${fmt(i.vulnerable)} vulnerable · 🆘 ${fmt(i.trapped)} trapped · ✔ ${fmt(i.rescued)} rescued</div>
      <div class="s">${i.fake ? "<span class='unmet'>FAKE: no sensor ever confirmed this (defences were off)</span>" : `confirmed by ${i.evidence?.sensors ?? "?"} sensors`}</div>
      <button class="btn small" data-flyinc="${esc(i.event_id)}">🎥 Go to attack</button></div>`).join("") || `<div class="note">No physical attack here right now.</div>`}
    ${cyber.length ? `<h2 style="font-size:19px">Cyber attacks on facilities here</h2>${cyber.map((e) => `<div class="attack-card" style="border-left-color:#1fd18a"><b>${esc(e.threat)}</b> <span class="pill ${esc(e.outcome)}">${esc(e.outcome)}</span><div class="s">${esc(e.reason)}</div></div>`).join("")}` : ""}
    <button class="btn ok" id="escape">🛟 Best escape route from here</button>
    <div id="esc-out">${S.lastRoute?.p && S.lastRoute.p[0] === p[0] && S.lastRoute.p[1] === p[1] ? S.lastRoute.html : ""}</div>`;
  $("#ix").addEventListener("click", closeInspector);
  document.querySelectorAll("[data-flyinc]").forEach((b) => b.addEventListener("click", () => { const i = S.st.incidents.find((x) => x.event_id === b.dataset.flyinc); city.follow = null; city.flyTo(i.p, 900, 0.6); }));
  $("#escape")?.addEventListener("click", () => showEscape(p));
  if (fly && cs && cs[1] !== "SAFE") showEscape(p);
}
async function showEscape(p) {
  const r = await api(`/api/u/${S.uid}/escape?x=${p[0]}&y=${p[1]}`);
  if (!r.ok) { S.lastRoute = { p, html: `<div class="unmet">${esc(r.why)}</div>` }; if ($("#esc-out")) $("#esc-out").innerHTML = S.lastRoute.html; return; }
  city.showRoutes(r.recommended, r.same ? null : r.fastest);
  const html = `<div class="card" style="--c:#3ddc97"><b>Escape route to ${esc(r.shelter_name)}</b> (${fmt(r.free)} free places)${r.walk_m > 30 ? `<div class="s">Roads here are cut: walk ${fmt(r.walk_m)} m to the nearest open junction first.</div>` : ""}
    <div>🟢 Recommended (thick green line): ${r.recommended.travel_min} min, peak threat ${r.recommended.max_risk}</div>
    ${r.same ? "" : `<div>🔴 Naive fastest (thin red line): ${r.fastest.travel_min} min, peak threat ${r.fastest.max_risk}</div>`}<div class="s">${esc(r.why)}</div></div>`;
  S.lastRoute = { p, rec: r.recommended, fast: r.same ? null : r.fastest, why: r.why, html };
  if ($("#esc-out")) $("#esc-out").innerHTML = html;
}
function inspectFacility(fid, fly = true) {
  const f = S.scene.facilities.find((x) => x.id === fid), d = S.st.facilities[fid];
  S.inspect = { kind: "facility", id: fid };
  const label = f.type === "HOSPITAL" || f.type === "MEDICAL_CENTRE" ? "beds" : f.type === "SHELTER" ? "places" : "storage";
  const phantom = Object.entries(S.st.phantom).filter(([k]) => k.startsWith(fid + "/"));
  $("#inspector").className = "comic";
  $("#inspector").innerHTML = `<span class="x" id="ix">✕</span><h3>${esc(f.name)}</h3>
    <div>${esc(fid)} · ${esc(f.type)} · <span class="pill ${esc(d.status)}">${esc(d.status)}</span> damage ${d.damage}</div>
    <div>${label}: <b>${fmt(d.occupancy)} / ${fmt(d.capacity)}</b> ${d.refugees ? `· <b>${fmt(d.refugees)}</b> multiverse refugees` : ""}</div>
    ${d.phantom_beds ? `<div class="unmet">${fmt(d.phantom_beds)} phantom beds from HYDRA tampering</div>` : ""}
    ${phantom.length ? `<div class="unmet">Phantom stock: ${esc(phantom.map(([k, v]) => k.split("/")[1] + " +" + fmt(v)).join(", "))}</div>` : ""}
    <table><tr><th>Stock</th><th class="num">avail</th><th class="num">reserved</th><th>unit</th></tr>${Object.entries(d.inventory).map(([r, v]) => `<tr><td>${esc(r)}</td><td class="num">${fmt(v[0])}</td><td class="num">${fmt(v[1])}</td><td>${esc(v[2])}</td></tr>`).join("")}</table>
    <div style="display:flex;gap:6px;margin-top:6px"><button class="btn" id="street">👁 Street view from here</button><button class="btn ghost" id="overview">Overview</button></div>`;
  $("#ix").addEventListener("click", closeInspector);
  $("#street").addEventListener("click", () => streetView(f));
  $("#overview").addEventListener("click", () => city.flyTo(f.p, 700, 0.9));
  if (fly) city.flyTo(f.p, 420, 0.7);
}
function streetView(f) {
  const act = S.st.incidents.filter((i) => i.status !== "RESOLVED");
  const look = act.length ? act.reduce((a, b) => (Math.hypot(a.p[0] - f.p[0], a.p[1] - f.p[1]) < Math.hypot(b.p[0] - f.p[0], b.p[1] - f.p[1]) ? a : b)).p : [1800, 1800];
  const dx = look[0] - f.p[0], dy = look[1] - f.p[1], L = Math.hypot(dx, dy) || 1;
  S.pov = null; renderHeroCam();
  city.streetView([f.p[0] + (dx / L) * 40, f.p[1] + (dy / L) * 40], [f.p[0] + (dx / L) * 600, f.p[1] + (dy / L) * 600]);
  toast(`Street view from ${f.name}, looking toward ${act.length ? "the nearest attack" : "downtown"}. Drag to look around.`);
}

/* ========================================================= interaction */
let downAt = null;
$("#world").addEventListener("pointerdown", (e) => (downAt = [e.clientX, e.clientY]));
// While a physical villain is armed, a reticle sized to the real blast radius follows the mouse.
// Grey = that spot is already inside an attack of the same type (S.H.I.E.L.D. would file it as a duplicate).
$("#world").addEventListener("pointermove", (e) => {
  const a = S.armed && S.cfg.arsenal[S.armed];
  if (!a || a.kind !== "PHYSICAL" || !S.scene) return;
  const { ground } = city.pick(e);
  if (!ground || !inPoly(ground, S.scene.boundary)) return city.setReticle(null);
  const dup = existingZone(a.event_type, ground);
  city.setReticle(ground, S.cfg.event_types[a.event_type].radius_km * 1000, dup ? 0x9aa0b4 : STRIKE_COL[a.event_type] || 0xff2e63);
  const d = districtAt(ground);
  $("#armed").textContent = `${a.villain.toUpperCase()} ARMED · ${d ? d.name : "city edge"}${dup ? ` · already hit by ${dup.event_id}, aim elsewhere` : " · click to strike"} · Esc to cancel`;
});
$("#world").addEventListener("pointerup", async (e) => {
  if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 12) return;
  const { obj, ground } = city.pick(e);
  if (S.armed) {
    const k = S.armed;
    if (k === "MYSTERIO_SPOOF") return fire(k, ground, obj?.kind === "hero" ? obj.id : null);
    if (!ground || !inPoly(ground, S.scene.boundary)) return toast("Target must be inside the city.");
    return fire(k, ground);
  }
  if (obj?.kind === "facility" && S.mode === "zero" && !S.st.zero_hour) {
    const f = S.scene.facilities.find((x) => x.id === obj.id);
    if (f?.type === "SHELTER") { S.zin.facility_id = obj.id; S.tab = "zlaunch"; renderPanel(); return toast(`Sanctuary selected: ${f.name}`); }
  }
  if (obj?.kind === "facility") return inspectFacility(obj.id);
  if (obj?.kind === "hero") { S.pov = obj.id; city.followHero(obj.id); return renderHeroCam(); }
  if (ground) inspectPoint(ground);
});
addEventListener("keydown", (e) => { if (e.key === "Escape") { disarm(); renderPanel(); } });
setInterval(() => {
  if (!city.data) return;
  const cs = city.cameraState(); mini.setCamera(cs);
  const d = S.scene && districtAt(cs.target); $("#mm-label").textContent = d ? d.name.toUpperCase() : "NEXUS CITY";
}, 200);

async function init() {
  S.cfg = await api("/api/config");
  document.querySelectorAll(".mode-btn").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $("#btn-pause").addEventListener("click", async () => { await post(`/api/sim/${S.mv.running ? "pause" : "resume"}`); refresh(); });
  $("#btn-skip").addEventListener("click", async () => { toast("Time skip: +1 hour"); await post("/api/sim/skip"); refresh(); });
  $("#btn-step").addEventListener("click", async () => { await post("/api/sim/step"); refresh(); });
  $("#tog-auto").addEventListener("change", (e) => post(`/api/sim/${e.target.checked ? "auto_on" : "auto_off"}`));
  $("#tog-approve").addEventListener("change", (e) => post(`/api/sim/${e.target.checked ? "autoapprove_on" : "autoapprove_off"}`));
  $("#btn-scenario").addEventListener("click", async () => { await post("/api/sim/scenario"); S.attacks = []; setMode("mission"); await enterUniverse("EARTH-1610"); toast("Story mode: Operation Last Sanctuary. Watch Brooklyn Heights."); });
  $("#btn-reset").addEventListener("click", async () => { await post("/api/sim/reset"); S.attacks = []; enterUniverse(S.uid, false); });
  $("#role").addEventListener("change", async () => toast("Clearance: " + (await api("/api/whoami")).role));
  await enterUniverse(S.uid, false);
  connect();
}
let busy = false;
function connect() {
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
  ws.onmessage = async () => {
    if (busy) return; busy = true;
    try { await refresh(); } catch (e) { console.warn(e); } finally { busy = false; }
  };
  ws.onclose = () => setTimeout(connect, 1500);
}
init();
