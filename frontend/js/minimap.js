// GTA-style circular minimap (Leaflet in local metres: latlng = [y, x]).
const L = window.L;
export class Minimap {
  constructor(el, onClick) {
    this.map = L.map(el, { crs: L.CRS.Simple, zoomControl: false, attributionControl: false, minZoom: -4, maxZoom: 2, zoomSnap: 0.1 });
    this.map.on("click", (e) => onClick([e.latlng.lng, e.latlng.lat]));
    this.g = {};
  }
  build(scene, pal) {
    Object.values(this.g).forEach((l) => this.map.removeLayer(l));
    const ll = (ring) => ring.map((p) => [p[1], p[0]]);
    this.g.base = L.layerGroup().addTo(this.map);
    L.polygon(ll(scene.boundary), { color: "#000", weight: 3, fillColor: pal.land, fillOpacity: 1 }).addTo(this.g.base);
    this.cells = {};
    for (const c of scene.cells) this.cells[c.id] = L.polygon(ll(c.ring), { stroke: false, fillColor: "#000", fillOpacity: 0 }).addTo(this.g.base);
    L.polygon(ll(scene.river), { stroke: false, fillColor: pal.water, fillOpacity: 1 }).addTo(this.g.base);
    this.roads = {};
    for (const r of scene.roads) this.roads[r.id] = L.polyline([[r.a[1], r.a[0]], [r.b[1], r.b[0]]], { color: r.t === "bridge" ? "#ffd23f" : "#c8c8d8", weight: r.t === "street" ? 1.4 : 2.6, opacity: 0.9 }).addTo(this.g.base);
    for (const d of scene.districts) L.polyline(ll(d.ring), { color: pal.accent, weight: 2 }).addTo(this.g.base);
    for (const f of scene.facilities) L.circleMarker([f.p[1], f.p[0]], { radius: 3, color: "#000", weight: 1, fillColor: { HOSPITAL: "#fff", SHELTER: "#2ec4b6", WAREHOUSE: "#ffb703", MEDICAL_CENTRE: "#e0fbfc", EMERGENCY_STATION: "#14213d" }[f.type], fillOpacity: 1 }).addTo(this.g.base);
    this.g.dyn = L.layerGroup().addTo(this.map);
    this.cam = L.marker([1800, 1800], { icon: L.divIcon({ className: "", html: '<div class="mm-player">▲</div>', iconSize: [20, 20] }) }).addTo(this.map);
    this.map.fitBounds(L.polygon(ll(scene.boundary)).getBounds());
  }
  update(st) {
    for (const [id, c] of Object.entries(st.cells)) {
      const l = this.cells[id]; if (!l) continue;
      l.setStyle(c[1] === "UNSAFE" ? { fillColor: "#ff2e3e", fillOpacity: 0.65 } : c[1] === "CAUTION" ? { fillColor: "#ffd23f", fillOpacity: 0.45 } : { fillOpacity: 0 });
    }
    for (const [id, l] of Object.entries(this.roads)) { const s = st.roads[id]?.[0]; if (s === "BLOCKED") l.setStyle({ color: "#ff1a1a", weight: 4 }); else if (s === "DAMAGED") l.setStyle({ color: "#ff8c42" }); }
    this.g.dyn.clearLayers();
    for (const i of st.incidents) if (i.status !== "RESOLVED") L.circle([i.p[1], i.p[0]], { radius: i.radius_km * 1000, color: i.status === "CONTAINED" ? "#ffd23f" : "#ff2e63", weight: 2, fillOpacity: 0.1 }).addTo(this.g.dyn);
    for (const e of st.evacuations) L.polyline(e.xy.map((p) => [p[1], p[0]]), { color: "#2ec4ff", weight: 2, dashArray: "4 4" }).addTo(this.g.dyn);
    const z = st.zero_hour;
    if (z) {
      L.circle([z.zone.p[1], z.zone.p[0]], { radius: z.zone.r * 1.3, color: "#39ff88", weight: 3, fillColor: "#39ff88", fillOpacity: 0.35 }).addTo(this.g.dyn);
      for (const t of z.trips) if (t.status === "EN ROUTE" || t.status === "RETURNING") L.polyline(t.track.map((q) => [q[2], q[1]]), { color: t.type === "AMBULANCE" ? "#ff4d6d" : "#39ff88", weight: 2 }).addTo(this.g.dyn);
    }
    for (const h of st.heroes) L.circleMarker([h.xy[1], h.xy[0]], { radius: 5, color: "#000", weight: 2, fillColor: "#ff2e63", fillOpacity: 1 }).addTo(this.g.dyn);
  }
  setCamera(cs) {
    this.cam.setLatLng([cs.target[1], cs.target[0]]);
    const el = this.cam.getElement()?.firstChild; if (el) el.style.transform = `rotate(${cs.heading}rad)`;
  }
}
