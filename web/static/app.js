// Shipwreck web client. The server replays (seed, actions) on the real benchmark engine; this file only renders
// the observation (the same one AI models receive) and turns clicks/keys into the same actions models send.
const $ = (s) => document.querySelector(s);
const fmt = (n) => Math.round(n).toLocaleString("en-US");
const k = (n) => (Math.abs(n) >= 1000 ? (n / 1000).toFixed(1) + "k" : Math.round(n).toString());
const WX = { calm: "🌫️ calm", fair: "🌤️ fair", strong: "💨 strong", storm: "⛈️ storm" };
const IMPACT = 0.00075; // price moves 0.75% per 10 units traded (see rules)

let G = null; // game state: {seed, name, actions, secs, lastT, t0, map, view, pos, nw[], feed[], seenNews, busy}

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}
function show(id) { document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("active", s.id === id)); window.scrollTo(0, 0); }

// ---------- start ----------
async function initStart() {
  const maps = await api("/api/maps");
  $("#seed").innerHTML = maps.map((m) => `<option value="${m.seed}">${m.label}</option>`).join("");
  $("#name").value = localStorage.getItem("sw-name") || "";
  renderMiniBoard();
}
async function renderMiniBoard() {
  try {
    const b = await api("/api/leaderboard/3000");
    const ais = b.ais.filter((r) => r.kind === "model").slice(0, 5);
    const hum = b.humans.slice(0, 5);
    $("#start-board").innerHTML = `<h3>🏆 To beat on the leaderboard map</h3><div class="compare">` +
      ais.map((r) => bar(r.name, r.S, 1.4, "")).join("") +
      (hum.length ? `<h3 style="margin-top:18px">🧑 Best humans</h3>` + hum.map((r) => bar(r.name, r.S, 1.4, "you")).join("") : "") + `</div>`;
  } catch (e) { /* leaderboard is optional */ }
}
function bar(label, s, max, cls) {
  const w = Math.max(0, Math.min(100, (s / max) * 100));
  return `<div class="crow ${cls}"><div class="lbl">${label}</div><div class="track"><div class="fill" style="width:${w}%"></div></div><div class="val">${s.toFixed(2)}</div></div>`;
}

async function startGame() {
  const seed = +$("#seed").value, name = $("#name").value.trim() || "Anonymous";
  localStorage.setItem("sw-name", name);
  const map = await api(`/api/map/${seed}`);
  G = { seed, name, actions: [], secs: [], map, nw: [], feed: [], seenNews: new Set(), busy: true };
  $("#feed").innerHTML = ""; $("#context").innerHTML = "";
  layout(map);
  const v = await api("/api/state", { seed, actions: [] });
  G.t0 = G.lastT = performance.now();
  show("game"); apply(v); tick();
  setTimeout(() => { G.busy = false; }, 400); // ignore stray clicks/keys during the screen change
}
function tick() { if (!G || G.done) return; const s = Math.floor((performance.now() - G.t0) / 1000);
  $("#h-time").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  $("#h-time").style.color = s > 600 ? "var(--warn)" : ""; setTimeout(tick, 500); }

// ---------- actions ----------
async function act(action) {
  if (G.busy || G.done) return;
  G.busy = true;
  const now = performance.now();
  G.actions.push(action); G.secs.push((now - G.lastT) / 1000); G.lastT = now;
  try {
    const v = await api("/api/state", { seed: G.seed, actions: G.actions });
    apply(v);
    if (v.done) await finish();
  } catch (e) { G.actions.pop(); G.secs.pop(); log(`⚠️ ${e.message}`, "err"); }
  G.busy = false;
}
function apply(v) {
  G.view = v; const o = v.obs;
  G.nw.push(v.net_worth);
  const r = o.last_action_result;
  if (r && r.msg && G.actions.length) log((r.ok ? "" : "✗ ") + r.msg, r.ok ? "me" : "err");
  for (const n of o.news || []) if (!G.seenNews.has(n)) { G.seenNews.add(n); log("📰 " + n); }
  renderHud(o, v); renderMap(o); renderPanel(o);
}
function log(text, cls = "") { G.feed.unshift({ text, cls }); G.feed = G.feed.slice(0, 40);
  $("#feed").innerHTML = G.feed.map((f) => `<div class="${f.cls}">${f.text}</div>`).join(""); }

// ---------- HUD ----------
function renderHud(o, v) {
  $("#h-day").textContent = `${o.day} / 150`;
  $("#h-daybar").style.width = `${(o.day / 150) * 100}%`;
  $("#h-gold").textContent = fmt(o.gold) + (o.debt ? ` (−${fmt(o.debt)})` : "");
  $("#h-gold").style.color = o.debt ? "var(--bad)" : "";
  $("#h-nw").textContent = fmt(v.net_worth);
  $("#h-hull").textContent = o.ship.hull;
  $("#h-hullbar").style.width = o.ship.hull + "%";
  $("#h-hullbar").style.background = o.ship.hull < 35 ? "var(--bad)" : o.ship.hull < 65 ? "var(--warn)" : "";
  $("#h-hold").textContent = `${o.ship.hold_used}/${o.ship.hold_max}`;
  const pts = G.nw, max = Math.max(...pts, 1), n = pts.length;
  $("#spark").innerHTML = n > 1 ? `<polyline fill="none" stroke="#f2c14e" stroke-width="1.5" points="${pts.map((p, i) =>
    `${(i / (n - 1)) * 118 + 1},${27 - (p / max) * 25}`).join(" ")}"/>` : "";
}

// ---------- map ----------
function layout(map) {
  const n = map.ports.length, cx = 320, cy = 262, rx = 245, ry = 192;
  G.pos = {};
  map.ports.forEach((p, i) => {
    let h = 0; for (const c of p.name) h = (h * 31 + c.charCodeAt(0)) % 997;
    const a = -Math.PI / 2 + (i / n) * Math.PI * 2 + ((h % 7) - 3) * 0.03;
    G.pos[p.name] = [cx + Math.cos(a) * rx * (0.92 + (h % 5) * 0.02), cy + Math.sin(a) * ry * (0.92 + (h % 3) * 0.03)];
  });
  G.edgeDays = {};
  for (const e of map.edges) { G.edgeDays[e.a + "|" + e.b] = e.days; G.edgeDays[e.b + "|" + e.a] = e.days; }
}
function cargoValueAt(o, port) {
  const q = o.known_prices[port]; if (!q) return null;
  let v = 0, age = 0;
  for (const [g, c] of Object.entries(o.cargo)) { if (!q[g]) return null; v += c.qty * q[g].bid * (1 - IMPACT * c.qty); age = Math.max(age, q[g].age_days); }
  return { v, age };
}
function bestGoodTo(o, port) {
  const q = o.known_prices[port], here = o.here_prices; if (!q || !here) return null;
  let best = null;
  for (const g of Object.keys(here)) if (q[g]) { const m = q[g].bid - here[g].ask; if (!best || m > best.m) best = { g, m, age: q[g].age_days }; }
  return best;
}
function renderMap(o) {
  const la = o.legal_actions, reach = new Set([...(la.sail || []), ...(la.divert || [])]);
  const here = o.location.at_port, voy = o.location.voyage, P = G.pos;
  const zones = {}, ring = G.map.ports;
  ring.forEach((p) => (zones[p.zone] = zones[p.zone] || []).push(P[p.name]));
  let s = "";
  // zone tints + weather
  const zc = { Z1: "var(--z1)", Z2: "var(--z2)", Z3: "var(--z3)" };
  for (const [z, pts] of Object.entries(zones)) {
    const mx = pts.reduce((a, p) => a + p[0], 0) / pts.length, my = pts.reduce((a, p) => a + p[1], 0) / pts.length;
    const lx = 320 + (mx - 320) * 0.42, ly = 262 + (my - 262) * 0.42;
    const w = o.weather[z] || {}, pir = (o.threats || []).some((t) => t.zone === z);
    s += `<circle cx="${lx}" cy="${ly}" r="62" fill="${zc[z] || "transparent"}"/>` +
      `<text class="zone-label" x="${lx}" y="${ly - 14}" text-anchor="middle">${z}${pir ? " 🏴‍☠️" : ""}</text>` +
      `<text class="zone-wx" x="${lx}" y="${ly + 4}" text-anchor="middle">${WX[w.now] || ""}</text>` +
      `<text class="zone-wx" x="${lx}" y="${ly + 21}" text-anchor="middle" opacity=".7">next: ${(WX[w.forecast_2d] || "").split(" ")[1] || "?"}</text>`;
  }
  const from = here || (voy && voy.to);
  for (const e of G.map.edges) {
    const [a, b] = [P[e.a], P[e.b]], isReach = from && ((e.a === from && reach.has(e.b)) || (e.b === from && reach.has(e.a)));
    s += `<line class="edge ${isReach ? "reach" : ""}" x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}"/>`;
    if (isReach) s += `<text class="edge-days" x="${(a[0] + b[0]) / 2}" y="${(a[1] + b[1]) / 2 - 4}" text-anchor="middle">${e.days}d</text>`;
  }
  for (const p of ring) {
    const [x, y] = P[p.name], cls = [p.name === here ? "here" : "", reach.has(p.name) ? "reach" : "",
      (o.routes_from_here || []).some((r) => r.to === p.name && r.closed) ? "closed" : ""].join(" ");
    let est = "";
    if (reach.has(p.name)) {
      if (Object.keys(o.cargo).length) { const cv = cargoValueAt(o, p.name); if (cv) est = `<text class="est" x="${x}" y="${y + 34}" text-anchor="middle" fill="var(--good)">sell ≈ ${k(cv.v)}${cv.age > 6 ? " ⌛" : ""}</text>`; }
      else if (here) { const b = bestGoodTo(o, p.name); if (b && b.m > 0) est = `<text class="est" x="${x}" y="${y + 34}" text-anchor="middle" fill="var(--good)">${b.g} +${b.m.toFixed(0)}/u</text>`; }
    }
    s += `<g class="port ${cls}" data-port="${p.name}"><circle class="isle" cx="${x}" cy="${y}" r="13"/>` +
      `<text x="${x}" y="${y - 20}" text-anchor="middle">${p.name}</text>${est}</g>`;
  }
  // ship
  let sx, sy;
  if (here) { [sx, sy] = P[here]; sy -= 0; }
  else if (voy) { const a = P[voy.from] || P[voy.to], b = P[voy.to], d = G.edgeDays[voy.from + "|" + voy.to] || voy.base_days_remaining + 1;
    const t = Math.max(0, Math.min(1, 1 - voy.base_days_remaining / d)); sx = a[0] + (b[0] - a[0]) * t; sy = a[1] + (b[1] - a[1]) * t; }
  if (sx !== undefined) s += `<g class="ship" style="transform:translate(${sx}px,${sy}px)"><text x="0" y="6" font-size="24" text-anchor="middle">⛵</text></g>`;
  $("#map").innerHTML = s;
  $("#map").querySelectorAll(".port.reach").forEach((g) => g.addEventListener("click", () => {
    const p = g.dataset.port; act(la.divert && la.divert.includes(p) ? { action: "divert", to: p } : { action: "sail", to: p });
  }));
  $("#hint").textContent = here ? (reach.size ? "Click a green port to sail. Labels show what your cargo would sell for there (⌛ = old quote)." : "")
    : (la.divert ? "Click a green port to change course, or continue." : "Sailing…");
}

// ---------- side panel ----------
function maxBuy(o, good, gold = o.gold, used = o.ship.hold_used) {
  gold -= Math.min(gold * 0.25, o.ship.wage_per_day * 6); // keep ~6 days of wages so the voyage doesn't put you in debt
  const ask = o.here_prices[good].ask; let q = Math.min(o.ship.hold_max - used, Math.floor(gold / ask));
  while (q > 0 && q * ask * (1 + IMPACT * q) > gold - 1) q--;
  return Math.max(0, q);
}
function hops(from) { // islands between ports (breadth-first over the route graph)
  const adj = {}; for (const e of G.map.edges) { (adj[e.a] = adj[e.a] || []).push(e.b); (adj[e.b] = adj[e.b] || []).push(e.a); }
  const d = { [from]: 0 }, q = [from];
  while (q.length) { const x = q.shift(); for (const y of adj[x] || []) if (d[y] === undefined) { d[y] = d[x] + 1; q.push(y); } }
  return d;
}
function bestBuyer(o, good) {
  let best = null; const h = hops(o.location.at_port);
  for (const [port, q] of Object.entries(o.known_prices)) if (q[good] && port !== o.location.at_port && (!best || q[good].bid > best.bid)) best = { port, bid: q[good].bid, age: q[good].age_days, hops: h[port] };
  return best;
}
function renderPanel(o) {
  const la = o.legal_actions, ban = $("#banner"), ctx = $("#context");
  ban.className = "banner"; ban.textContent = "";
  if (o.interrupt) { ban.className = "banner show warn"; ban.textContent = `⚠️ ${o.interrupt.detail}`; }
  if (o.ship.storm_can_sink) { ban.className = "banner show danger"; ban.textContent = "⚠️ Your hull is so low a storm could sink you. Repair in port."; }

  if (o.encounter) {
    const e = o.encounter, fl = e.fight_loss || {}, can = la.respond || [];
    ctx.innerHTML = `<div class="card pirate"><h3>🏴‍☠️ Pirates!</h3><div class="sub">A pirate ship blocks your way. A lost fight costs
      ${-fl.hull || "?"} hull and ${Math.round((fl.cargo_frac || 0) * 100)}% of your cargo${fl.sinks ? ' — <b style="color:var(--bad)">and would SINK your ship</b>' : ""}.</div>
      <div class="odds">
        <button class="btn bad" data-c="fight" ${can.includes("fight") ? "" : "disabled"}><span>⚔️ Fight <kbd>X</kbd></span><b>${Math.round(e.p_win * 100)}%</b><small>to win</small></button>
        <button class="btn" data-c="flee" ${can.includes("flee") ? "" : "disabled"}><span>💨 Flee <kbd>F</kbd></span><b>${Math.round(e.p_flee * 100)}%</b><small>to escape</small></button>
        <button class="btn good" data-c="pay" ${can.includes("pay") ? "" : "disabled"}><span>💰 Pay <kbd>P</kbd></span><b>${fmt(e.toll)}</b><small>gold, safe</small></button>
      </div></div>`;
    ctx.querySelectorAll("[data-c]").forEach((b) => b.onclick = () => act({ action: "respond", choice: b.dataset.c }));
    return;
  }
  if (!o.location.at_port) {
    const v = o.location.voyage || {};
    ctx.innerHTML = `<div class="card"><h3>⛵ At sea</h3><div class="sub">Heading to <b>${v.to}</b>, about ${v.days_remaining_at_current_wind} days left.</div>
      <div class="row-actions">${la.continue ? `<button class="btn primary" id="cont">Continue to ${v.to} <kbd>Space</kbd></button>` : ""}
      ${(la.divert || []).map((p) => `<button class="btn" data-d="${p}">Divert to ${p}</button>`).join("")}</div></div>`;
    if ($("#cont")) $("#cont").onclick = () => act({ action: "continue" });
    ctx.querySelectorAll("[data-d]").forEach((b) => b.onclick = () => act({ action: "divert", to: b.dataset.d }));
    return;
  }
  // in port: market
  const here = o.here_prices || {}, held = o.cargo, goods = Object.keys(here);
  const rows = goods.map((g, i) => {
    const bb = bestBuyer(o, g), m = bb ? bb.bid - here[g].ask : null;
    return { g, i, bb, m, held: held[g] ? held[g].qty : 0 };
  });
  const top = rows.filter((r) => r.m > 0).sort((a, b) => b.m - a.m)[0];
  const canBuy = new Set((la.trade || {}).buy || []), canSell = new Set((la.trade || {}).sell || []);
  ctx.innerHTML = `<div class="card"><h3>⚓ ${o.location.at_port}</h3>
    <div class="sub">You sell at the <b>bid</b> and buy at the <b>ask</b>. "Best buyer" is the highest price you've heard elsewhere; quotes age while you sail.</div>
    <table class="market"><tr><th>Good</th><th>Bid / Ask</th><th>Held</th><th>Best buyer</th><th>Margin</th><th></th></tr>
    ${rows.map((r) => `<tr class="${top && r.g === top.g ? "best" : ""}">
      <td class="good-name">${r.g}</td><td>${here[r.g].bid.toFixed(0)} / ${here[r.g].ask.toFixed(0)}</td>
      <td>${r.held ? `${r.held}<span class="k"> @${held[r.g].avg_cost.toFixed(0)}</span>` : "–"}</td>
      <td class="where">${r.bb ? `${r.bb.port} ${r.bb.bid.toFixed(0)} <span class="k">${r.bb.age.toFixed(0)}d old${r.bb.hops > 1 ? ` · ${r.bb.hops} hops` : ""}</span>` : "–"}</td>
      <td class="margin ${r.m > 0 ? "pos" : "neg"}">${r.m === null ? "–" : (r.m > 0 ? "+" : "") + r.m.toFixed(0)}</td>
      <td class="btns">${canSell.has(r.g) ? `<button class="btn" data-sell="${r.g}">Sell</button> ` : ""}${canBuy.has(r.g) && maxBuy(o, r.g) > 0 ? `<button class="btn good" data-buy="${r.g}">Buy ${maxBuy(o, r.g)} <kbd>${r.i + 1}</kbd></button>` : ""}</td></tr>`).join("")}
    </table>
    <div class="row-actions">
      ${canSell.size ? `<button class="btn primary" id="sellall">Sell everything <kbd>A</kbd></button>` : ""}
      ${canSell.size && top && canBuy.has(top.g) ? `<button class="btn good" id="swap">Sell all + buy ${top.g} <small>(one move)</small></button>` : ""}
      ${la.repair ? `<button class="btn" id="repair">Repair <small>${Math.min(la.repair, Math.floor(o.gold / 6))} hull</small> <kbd>R</kbd></button>` : ""}
      ${la.upgrade ? `<button class="btn" id="upgrade">Upgrade ship <small>1,500 · hold 100, wage 40</small> <kbd>U</kbd></button>` : ""}
      ${la.wait ? `<button class="btn" id="wait">Wait a day <kbd>W</kbd></button>` : ""}
      ${(la.buy_info || []).length ? `<select id="infoport">${la.buy_info.map((p) => `<option>${p}</option>`).join("")}</select><button class="btn" id="info">Fresh prices <small>60 gold</small></button>` : ""}
    </div></div>`;
  ctx.querySelectorAll("[data-buy]").forEach((b) => b.onclick = () => buy(b.dataset.buy));
  ctx.querySelectorAll("[data-sell]").forEach((b) => b.onclick = () => act({ action: "trade", orders: [{ side: "sell", good: b.dataset.sell, qty: held[b.dataset.sell].qty }] }));
  if ($("#sellall")) $("#sellall").onclick = sellAll;
  if ($("#swap")) $("#swap").onclick = () => swap(top.g);
  if ($("#repair")) $("#repair").onclick = repair;
  if ($("#upgrade")) $("#upgrade").onclick = () => act({ action: "upgrade" });
  if ($("#wait")) $("#wait").onclick = () => act({ action: "wait", days: 1 });
  if ($("#info")) $("#info").onclick = () => act({ action: "buy_info", port: $("#infoport").value });
}
function sellOrders(o) { return Object.entries(o.cargo).filter(([g]) => ((o.legal_actions.trade || {}).sell || []).includes(g)).map(([g, c]) => ({ side: "sell", good: g, qty: c.qty })); }
function sellAll() { const o = G.view.obs, ord = sellOrders(o); if (ord.length) act({ action: "trade", orders: ord.slice(0, 4) }); }
function buy(g) { const o = G.view.obs, q = maxBuy(o, g); if (q > 0) act({ action: "trade", orders: [{ side: "buy", good: g, qty: q }] }); }
function swap(g) {
  const o = G.view.obs, sells = sellOrders(o).slice(0, 3);
  let gold = o.gold, used = o.ship.hold_used;
  for (const s of sells) { gold += s.qty * o.here_prices[s.good].bid * (1 - IMPACT * s.qty) * 0.99; used -= s.qty; }
  const q = maxBuy(o, g, gold, used);
  act({ action: "trade", orders: [...sells, ...(q > 0 ? [{ side: "buy", good: g, qty: q }] : [])] });
}
function repair() { const o = G.view.obs, n = Math.min(o.legal_actions.repair || 0, Math.floor(o.gold / 6)); if (n > 0) act({ action: "repair", hull: n }); }

// ---------- keyboard ----------
document.addEventListener("keydown", (e) => {
  if (!G || G.done || !$("#game").classList.contains("active") || e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  const o = G.view.obs, la = o.legal_actions, key = e.key.toLowerCase();
  if (o.encounter) { const c = { x: "fight", f: "flee", p: "pay" }[key]; if (c && (la.respond || []).includes(c)) act({ action: "respond", choice: c }); return; }
  if ((key === " " || key === "enter") && la.continue) { e.preventDefault(); act({ action: "continue" }); return; }
  if (!o.location.at_port) return;
  const goods = Object.keys(o.here_prices || {});
  if (/^[1-9]$/.test(key) && goods[+key - 1]) buy(goods[+key - 1]);
  else if (key === "a") sellAll();
  else if (key === "w" && la.wait) act({ action: "wait", days: 1 });
  else if (key === "r" && la.repair) repair();
  else if (key === "u" && la.upgrade) act({ action: "upgrade" });
});

// ---------- end ----------
async function finish() {
  G.done = true;
  const res = await api("/api/finish", { seed: G.seed, actions: G.actions, secs: G.secs, name: G.name });
  const info = res.info;
  $("#end-title").textContent = info.bankrupt ? "💀 Bankrupt" : info.sunk ? "🌊 Shipwrecked" : "🏁 Voyage complete";
  $("#end-score").textContent = (Math.abs(res.S) < 0.005 ? 0 : res.S).toFixed(2);
  $("#end-line").innerHTML = res.ais ? `You placed <b>#${res.rank_vs_ais}</b> of ${res.ais + 1}, against ${res.models} AI models and ${res.ais - res.models} scripted traders` +
    (res.beats.length ? `, beating <b>${res.beats.slice(0, 4).join(", ")}${res.beats.length > 4 ? "…" : ""}</b>.` : ".") : "";
  $("#end-stats").innerHTML = [["Net worth", fmt(res.net_worth)], ["Time", res.minutes + " min"], ["Decisions", G.actions.length],
    ["Outcome", info.bankrupt ? "bankrupt" : info.sunk ? "sank" : "survived"]].map(([a, b]) => `<div><small>${a}</small><b>${b}</b></div>`).join("");
  const b = await api(`/api/leaderboard/${G.seed}`);
  const rows = [...b.ais.map((r) => ({ ...r, cls: r.kind === "model" ? "" : "base" })), { name: `You (${G.name})`, S: res.S, cls: "you" }]
    .sort((x, y) => y.S - x.S);
  const max = Math.max(1.3, ...rows.map((r) => r.S));
  $("#end-board").innerHTML = rows.map((r) => bar(r.name, r.S, max, r.cls)).join("") || "<p class='lede'>No AI results for this map yet.</p>";
  show("end");
}

$("#go").onclick = () => startGame().catch((e) => { $("#go").textContent = "Error: " + e.message; });
$("#again").onclick = () => { show("start"); renderMiniBoard(); };
initStart();
