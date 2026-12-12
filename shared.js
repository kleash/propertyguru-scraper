// Helpers, saved filters and marks shared by dashboard.html and map.html, so both pages show the same listings.
const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-SG"));
const S = { data: { rows: [] }, marks: {}, view: "list", shown: 30, status: {}, dataMtime: null,
  f: JSON.parse(localStorage.getItem("filters") || "{}") };

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

const commuteOf = (r, name) => (r.commute || {})[name];
function sortKey(r, by) {
  const none = 1e9;
  if (by === "total") return r.commute_total_min ?? none;
  if (by === "max") return r.commute_max_min ?? none;
  if (by.startsWith("o:")) return commuteOf(r, by.slice(2))?.min ?? none;
  if (by === "price") return r.price_sgd ?? none;
  if (by === "psf") return r.price_psf ?? none;
  if (by === "newest") return -(r.posted_unix || 0);
  if (by === "built") return -(r.build_year || 0);
  if (by === "size") return -(r.floor_area_sqft || 0);
  if (by === "mrt") return r.mrt_walk_min ?? none;
  if (by === "fairprice") return r.fairprice_m ?? none;
  if (by === "park") return r.park_m ?? none;
  if (by === "viewing") return S.marks[r.listing_id]?.viewing || "9999";
  return 0;
}

function filtered() {
  const f = S.f, q = (f.q || "").toLowerCase().trim();
  const num = (k) => (f[k] === "" || f[k] == null ? null : Number(f[k]));
  const rows = S.data.rows.filter((r) => {
    if (f.condo) return r.project_id === f.condo;  // "all listings in this condo" overrides every other filter
    const mark = S.marks[r.listing_id]?.mark;
    if (mark === "hide" && !f.showHidden) return false;
    if (f.favOnly && mark !== "fav") return false;
    if (f.newOnly && !r.is_new) return false;
    if (num("price") != null && (r.price_sgd ?? 0) > num("price")) return false;
    if (num("total") != null && (r.commute_total_min ?? 1e9) > num("total")) return false;
    if (num("max") != null && (r.commute_max_min ?? 1e9) > num("max")) return false;
    if (num("mrt") != null && (r.mrt_walk_min ?? 1e9) > num("mrt")) return false;
    if (num("beds") != null && (r.bedrooms ?? 0) < num("beds")) return false;
    if (num("sqft") != null && (r.floor_area_sqft ?? 0) < num("sqft")) return false;
    // a listing whose year nobody published stays in, labelled, rather than vanish under an age filter
    if (num("age") != null && r.build_year && new Date().getFullYear() - r.build_year > num("age")) return false;
    if (f.kind && r.property_group !== f.kind) return false;
    if (f.furn && r.furnishing !== f.furn) return false;
    if (f.floor && !(r.floor_level || "").startsWith(f.floor)) return false;
    // a "3-bedroom" under 400 sqft is one room in a shared flat
    if (!f.showRooms && r.floor_area_sqft && r.floor_area_sqft < 400 && (r.bedrooms || 0) >= 2) return false;
    if (q && ![r.title, r.full_address, r.district_name, r.nearest_mrt, r.unit_type, r.agent_name, r.description]
      .some((v) => (v || "").toLowerCase().includes(q))) return false;
    return true;
  });
  const by = f.sort || "total";
  const cmp = (x, y) => (typeof x === "string" ? x.localeCompare(y) : x - y);
  return rows.sort((a, b) => cmp(sortKey(a, by), sortKey(b, by)) || (a.price_sgd || 0) - (b.price_sgd || 0));
}

const dist = (m) => (m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1)} km`);

async function saveMark(id, change) {
  const m = { ...(S.marks[id] || {}), ...change };
  if (m.mark || m.note || m.viewing) S.marks[id] = m; else delete S.marks[id];
  try { await api("/api/mark", { id: Number(id), mark: m.mark || null, note: m.note || "", viewing: m.viewing || "" }); } catch (err) { (window.alertError || alert)(err); }  // the dashboard shows it in its settings panel
}
