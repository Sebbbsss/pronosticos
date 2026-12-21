"use strict";
const $ = (s, el = document) => el.querySelector(s);
const pct = (p, d = 1) => (p == null ? "—" : (p * 100).toFixed(d) + "%");
const fair = (p) => (p ? (1 / p).toFixed(2) : "—");
const evCls = (e) => (e == null ? "" : e > 0 ? "pos" : "neg");
const evTxt = (e) => (e == null ? "—" : (e > 0 ? "+" : "") + (e * 100).toFixed(1) + "%");
const when = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString("es-EC", { weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "America/Guayaquil" });
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------- distribuciones ----------
function nbOver(mean, disp, line) {
  // P(X > line) con binomial negativa (Poisson si disp≈1)
  const k = Math.floor(line);
  let cdf = 0;
  if (disp <= 1.02) {
    let p = Math.exp(-mean);
    for (let i = 0; i <= k; i++) { cdf += p; p *= mean / (i + 1); }
  } else {
    const r = mean / (disp - 1), q = r / (r + mean);
    let p = Math.pow(q, r);
    for (let i = 0; i <= k; i++) { cdf += p; p *= ((i + r) / (i + 1)) * (1 - q); }
  }
  return Math.max(0, Math.min(1, 1 - cdf));
}
function normCdf(x, m, s) {
  const z = (x - m) / (s * Math.SQRT2);
  const t = 1 / (1 + 0.3275911 * Math.abs(z));
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-z * z);
  return 0.5 * (1 + (z >= 0 ? y : -y));
}

// ---------- tabs ----------
document.querySelectorAll("#tabs button").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === b.dataset.tab));
  })
);
const modal = $("#modal");
$("#modal-x").onclick = () => modal.classList.add("hidden");
modal.onclick = (e) => { if (e.target === modal) modal.classList.add("hidden"); };
function openModal(html, onReady) { $("#modal-body").innerHTML = html; modal.classList.remove("hidden"); onReady && onReady($("#modal-body")); }

async function load(name) {
  try { const r = await fetch(`data/${name}.json?v=${Date.now()}`); return r.ok ? r.json() : null; } catch { return null; }
}

// ---------- calculadora de línea (modal) ----------
function lineCalc({ title, sub, overFn, defLine, l10 }) {
  openModal(`
    <h3>${esc(title)}</h3><div class="muted">${esc(sub || "")}</div><br>
    <label>Línea <input id="m-line" type="number" step="0.5" value="${defLine}"></label>
    <label>Cuota Más de <input id="m-oo" type="number" step="0.01" placeholder="ej. 1.85"></label>
    <label>Cuota Menos de <input id="m-ou" type="number" step="0.01" placeholder="ej. 1.95"></label>
    <div id="m-out" class="out"></div>`, (el) => {
    const upd = () => {
      const line = parseFloat($("#m-line", el).value);
      const pO = overFn(line), pU = 1 - pO;
      const oo = parseFloat($("#m-oo", el).value), ou = parseFloat($("#m-ou", el).value);
      const e = (p, o) => (o > 1 ? `<span class="${evCls(p * o - 1)} ev-pill">EV ${evTxt(p * o - 1)}</span>` : "");
      let h = `<div class="row"><span>Más de ${line}</span><span>${pct(pO)} · justa ${fair(pO)} ${e(pO, oo)}</span></div>
               <div class="row"><span>Menos de ${line}</span><span>${pct(pU)} · justa ${fair(pU)} ${e(pU, ou)}</span></div>`;
      if (l10) {
        const hits = l10.filter((v) => v > line).length;
        h += `<div class="row"><span>Últimos 10</span><span class="l10">${l10.map((v) => `<span class="${v > line ? "hit" : ""}">${v}</span>`).join("")} (${hits}/10)</span></div>`;
      }
      $("#m-out", el).innerHTML = h;
    };
    el.querySelectorAll("input").forEach((i) => i.addEventListener("input", upd));
    upd();
  });
}

// ---------- VALUE ----------
function renderPicks(p) {
  const list = $("#picks-list");
  if (!p || !p.value.length) { list.innerHTML = `<div class="card muted">No hay picks con value ahora mismo. Vuelve después de la próxima actualización.</div>`; }
  else {
    list.innerHTML = `<div class="card scroll"><table>
      <tr><th>Deporte</th><th>Partido</th><th>Mercado</th><th>Pick</th><th class="num">Prob. final</th><th class="num">Modelo</th><th class="num">Mercado</th><th class="num">Cuota ref.</th><th class="num">EV</th><th>Hora</th></tr>
      ${p.value.map((x) => `<tr>
        <td>${esc(x.sport)}</td><td>${esc(x.event)}${x.league ? `<span class="tag">${esc(x.league)}</span>` : ""}</td>
        <td>${esc(x.market)}</td><td><b>${esc(x.pick)}</b>${x.warning ? ` <span class="warn" title="${esc(x.warning)}">⚠</span>` : ""}</td>
        <td class="num">${pct(x.prob)}</td><td class="num">${pct(x.prob_model)}</td><td class="num">${pct(x.mkt_prob)}</td>
        <td class="num">${x.odds}</td><td class="num ${evCls(x.ev)} ev-pill">${evTxt(x.ev)}</td><td class="muted">${when(x.when)}</td></tr>`).join("")}
    </table><p class="muted">⚠ = el modelo y el mercado discrepan mucho: suele ser una baja o rotación que el modelo no ve. Verifica antes de apostar.</p></div>`;
  }
  const a = $("#arbs-list");
  a.innerHTML = p && p.arbs.length
    ? `<div class="card scroll"><table><tr><th>Partido</th><th>Mercado</th><th>Cuotas</th><th class="num">Ganancia</th><th>Reparto %</th></tr>
      ${p.arbs.map((x) => `<tr><td>${esc(x.event)}</td><td>${x.market}</td><td>${x.odds.join(" / ")}</td><td class="num pos">${pct(x.margin, 2)}</td><td>${x.stakes_pct.join(" / ")}</td></tr>`).join("")}</table></div>`
    : `<div class="card muted">Sin arbitrajes en las cuotas de referencia. Para tus casas (Ecuabet, Bet593, DoradoBet…) usa la calculadora de arbitraje.</div>`;
}

// ---------- NBA ----------
const NBA_STATS = ["pts", "reb", "ast", "fg3m", "pra", "pr", "pa", "ra", "stl", "blk"];
function renderNBA(d) {
  const box = $("#nba-games");
  if (!d || !d.games.length) { box.innerHTML = `<div class="card muted">No hay partidos NBA próximos.</div>`; return; }
  const mi = d.model_info;
  $("#nba-info").innerHTML = `Modelo entrenado con ${mi.games_used} partidos · localía +${mi.home_adv} pts · back-to-back ${mi.b2b_effect} pts · desviación diferencia ±${mi.sd_margin}, total ±${mi.sd_total}`;
  box.innerHTML = d.games.map((g, gi) => {
    const m = g.model, mk = g.mkt || {};
    const chips = [
      `<span class="chip">${g.home} ${pct(m.p_home, 0)}</span>`,
      `<span class="chip">${g.away} ${pct(m.p_away, 0)}</span>`,
      `<span class="chip">Total ${m.total}</span>`,
      mk.home_line != null ? `<span class="chip">Línea ${g.home} ${mk.home_line > 0 ? "+" : ""}${mk.home_line}</span>` : "",
      m.b2b_home ? `<span class="chip warn">${g.home} back-to-back</span>` : "",
      m.b2b_away ? `<span class="chip warn">${g.away} back-to-back</span>` : "",
      ...(m.picks || []).filter((p) => p.ev > 0.03).map((p) => `<span class="chip good">${esc(p.pick)} ${evTxt(p.ev)}</span>`),
    ].join("");
    return `<div class="game" data-g="${gi}">
      <div class="game-head"><div><div class="teams">${esc(g.away_name)} @ ${esc(g.home_name)}</div><div class="chips">${chips}</div></div><div class="when">${when(g.date)}</div></div>
      <div class="game-body"></div></div>`;
  }).join("");
  box.querySelectorAll(".game-head").forEach((h) => h.addEventListener("click", () => {
    const el = h.parentElement, g = d.games[+el.dataset.g];
    el.classList.toggle("open");
    const body = $(".game-body", el);
    if (!body.innerHTML) renderNBAGame(body, g, d);
  }));
}

function renderNBAGame(body, g, d) {
  const m = g.model, mk = g.mkt || {};
  const teamBox = `<div class="grid">
    <div class="box"><h4>Partido completo</h4>
      <div class="row"><span>Marcador proyectado</span><span>${g.away} ${m.pts_away} – ${m.pts_home} ${g.home}</span></div>
      <div class="row"><span>Gana ${g.home}</span><span>${pct(m.p_home)} · justa ${m.fair_home}${mk.home_ml ? ` · ref ${mk.home_ml}` : ""}</span></div>
      <div class="row"><span>Gana ${g.away}</span><span>${pct(m.p_away)} · justa ${m.fair_away}${mk.away_ml ? ` · ref ${mk.away_ml}` : ""}</span></div>
      <div class="row"><span class="clickable" data-calc="margin">Hándicap (cualquier línea)</span><span>dif. ${m.margin > 0 ? "+" : ""}${m.margin}</span></div>
      <div class="row"><span class="clickable" data-calc="total">Más/menos (cualquier línea)</span><span>${m.total}</span></div>
    </div>
    ${m.h1 ? `<div class="box"><h4>Primera mitad</h4>
      <div class="row"><span>Proyección</span><span>${g.away} ${m.h1.pts_away} – ${m.h1.pts_home} ${g.home}</span></div>
      <div class="row"><span>Gana 1ª mitad ${g.home}</span><span>${pct(m.h1.p_home)}</span></div>
      <div class="row"><span>Empate 1ª mitad</span><span>${pct(m.h1.p_tie)}</span></div>
      <div class="row"><span>Gana 1ª mitad ${g.away}</span><span>${pct(m.h1.p_away)}</span></div>
      <div class="row"><span class="clickable" data-calc="h1total">Total 1ª mitad (cualquier línea)</span><span>${m.h1.total}</span></div>
    </div>` : ""}
    <div class="box"><h4>Picks vs. cuota de referencia (${esc(mk.book || "—")})</h4>
      ${(m.picks || []).map((p) => `<div class="row"><span>${esc(p.pick)}</span><span>${pct(p.prob)} @ ${p.odds} <span class="${evCls(p.ev)}">${evTxt(p.ev)}</span></span></div>`).join("") || `<span class="muted">Sin cuotas todavía</span>`}
    </div></div>`;
  body.innerHTML = teamBox + `<div class="stat-tabs">${NBA_STATS.map((s, i) => `<button data-s="${s}" class="${i ? "" : "on"}">${d.stat_labels[s]}</button>`).join("")}</div><div class="props scroll"></div>`;
  body.querySelectorAll("[data-calc]").forEach((c) => c.addEventListener("click", () => {
    const t = c.dataset.calc;
    if (t === "margin") lineCalc({ title: `Hándicap ${g.home}`, sub: "Línea del local (ej. -4.5). 'Más de' = el local cubre.", defLine: mk.home_line ?? 0,
      overFn: (L) => 1 - normCdf(-L, m.margin, m.sd_margin) });
    if (t === "total") lineCalc({ title: "Total de puntos", defLine: mk.total ?? Math.round(m.total) + 0.5, overFn: (L) => 1 - normCdf(L, m.total, m.sd_total) });
    if (t === "h1total") lineCalc({ title: "Total 1ª mitad", defLine: Math.round(m.h1.total) + 0.5, overFn: (L) => 1 - normCdf(L, m.h1.total, m.h1.sd_total) });
  }));
  const drawProps = (s) => {
    const rows = [...g.players.away.map((p) => ({ ...p, side: g.away })), ...g.players.home.map((p) => ({ ...p, side: g.home }))]
      .filter((p) => p.stats[s]).sort((a, b) => b.stats[s].mean - a.stats[s].mean);
    $(".props", body).innerHTML = `<table><tr><th>Jugador</th><th>Eq.</th><th class="num">Min</th><th class="num">Proy.</th><th class="num">L85</th><th class="num">L75</th><th class="num">Mediana</th><th>Últimos 10</th></tr>
      ${rows.map((p, i) => { const st = p.stats[s]; const ref = st.l75 ?? st.l50 ?? 0.5;
        return `<tr><td><span class="clickable" data-i="${i}">${esc(p.player)}</span>${p.status ? ` <span class="warn tag">${esc(p.status)}</span>` : ""}</td>
        <td>${p.side}</td><td class="num">${p.min}</td><td class="num"><b>${st.mean}</b></td><td class="num">${st.l85 ?? "—"}</td><td class="num">${st.l75 ?? "—"}</td><td class="num">${st.l50 ?? "—"}</td>
        <td class="l10">${st.l10.map((v) => `<span class="${v > ref ? "hit" : ""}">${v}</span>`).join("")}</td></tr>`; }).join("")}</table>
      <p class="muted">Toca un jugador para calcular cualquier línea y cuota de tu casa. Verde = superó la línea L75.</p>`;
    $(".props", body).querySelectorAll("[data-i]").forEach((c) => c.addEventListener("click", () => {
      const p = rows[+c.dataset.i], st = p.stats[s];
      lineCalc({ title: `${p.player} · ${d.stat_labels[s]}`, sub: `vs ${p.opp} · ${p.min} min proyectados · media ${st.mean}`,
        defLine: st.l50 ?? 0.5, l10: st.l10, overFn: (L) => nbOver(st.mean, st.disp, L) });
    }));
  };
  body.querySelectorAll(".stat-tabs button").forEach((b) => b.addEventListener("click", () => {
    body.querySelectorAll(".stat-tabs button").forEach((x) => x.classList.toggle("on", x === b));
    drawProps(b.dataset.s);
  }));
  drawProps("pts");
}

// ---------- FÚTBOL ----------
function renderFutbol(d) {
  const sel = $("#fut-league"), box = $("#fut-matches");
  if (!d || !d.matches.length) { box.innerHTML = `<div class="card muted">No hay partidos próximos en las ligas con datos.</div>`; return; }
  const leagues = [...new Set(d.matches.map((m) => `${m.country} · ${m.league}`))].sort();
  sel.innerHTML = `<option value="">Todas las ligas (${d.matches.length})</option>` + leagues.map((l) => `<option>${esc(l)}</option>`).join("");
  const draw = () => {
    const f = sel.value;
    const ms = d.matches.map((m, i) => ({ m, i })).filter(({ m }) => !f || `${m.country} · ${m.league}` === f);
    box.innerHTML = ms.map(({ m, i }) => {
      const g = m.goals;
      const chips = [
        `<span class="chip">1 ${pct(g["1"], 0)}</span><span class="chip">X ${pct(g.X, 0)}</span><span class="chip">2 ${pct(g["2"], 0)}</span>`,
        `<span class="chip">+2.5 ${pct(g["o2.5"], 0)}</span><span class="chip">AM ${pct(g.btts, 0)}</span>`,
        m.stats.corners ? `<span class="chip">Córners ${m.stats.corners.total_mean}</span>` : "",
        m.low_data ? `<span class="chip warn">pocos datos</span>` : "",
        ...m.picks.filter((p) => p.ev > 0.03).slice(0, 3).map((p) => `<span class="chip good">${esc(p.pick)} ${evTxt(p.ev)}</span>`),
      ].join("");
      return `<div class="game" data-i="${i}"><div class="game-head"><div><div class="teams">${esc(m.home)} vs ${esc(m.away)} <span class="tag">${esc(m.league)}</span></div>
        <div class="chips">${chips}</div></div><div class="when">${when(m.kickoff)}<br>xG ${m.xg_home} – ${m.xg_away}</div></div><div class="game-body"></div></div>`;
    }).join("");
    box.querySelectorAll(".game-head").forEach((h) => h.addEventListener("click", () => {
      const el = h.parentElement, m = d.matches[+el.dataset.i];
      el.classList.toggle("open");
      const body = $(".game-body", el);
      if (!body.innerHTML) renderMatch(body, m);
    }));
  };
  sel.onchange = draw;
  draw();
}

function renderMatch(body, m) {
  const g = m.goals, H = m.home, A = m.away;
  const r = (l, p) => `<div class="row"><span>${l}</span><span>${pct(p)} · ${fair(p)}</span></div>`;
  const ah = Object.entries(g.ah_home).map(([k, v]) =>
    `<div class="row"><span>${esc(H)} ${k}</span><span>${pct(v.win)}${v.push ? ` (dev. ${pct(v.push, 0)})` : ""}</span></div>`).join("");
  let html = `<div class="grid">
    <div class="box"><h4>Resultado</h4>${r("1 · " + H, g["1"])}${r("X · Empate", g.X)}${r("2 · " + A, g["2"])}${r("1X", g["1X"])}${r("X2", g.X2)}${r("12", g["12"])}
      ${m.mkt && m.mkt.p ? `<div class="muted">Mercado (${m.mkt.ref}): ${m.mkt.p.map((x) => pct(x, 0)).join(" / ")}</div>` : ""}</div>
    <div class="box"><h4>Goles</h4>${r("Marca " + H, g.home_scores)}${r("Marca " + A + " (fuera)", g.away_scores)}${r("Ambos marcan", g.btts)}
      ${r("Más de 1.5", g["o1.5"])}${r("Más de 2.5", g["o2.5"])}${r("Más de 3.5", g["o3.5"])}${r(H + " más de 1.5", g.home_o15)}${r(A + " más de 1.5", g.away_o15)}
      <div class="muted">Marcadores probables: ${g.top_scores.map((s) => `${s.s} (${pct(s.p, 0)})`).join(", ")}</div></div>
    <div class="box"><h4>Hándicap asiático (${esc(H)})</h4>${ah}</div>`;
  for (const [k, s] of Object.entries(m.stats)) {
    const rows = (obj, who) => Object.entries(obj).map(([l, p]) => `<div class="row"><span>${who} más de ${l}</span><span>${pct(p)} · ${fair(p)}</span></div>`).join("");
    html += `<div class="box"><h4>${s.label}${s.ref_factor ? ` <span class="tag">árbitro ×${s.ref_factor}</span>` : ""}</h4>
      <div class="row"><span>Esperado</span><span>${esc(H)} ${s.home_mean} · ${esc(A)} ${s.away_mean} · total ${s.total_mean}</span></div>
      ${rows(s.total, "Total")}${rows(s.home, H)}${rows(s.away, A)}
      <div class="row"><span class="clickable" data-k="${k}">Calcular otra línea…</span></div></div>`;
  }
  html += `</div><div class="box" style="margin-top:10px"><h4>Value vs mejores cuotas publicadas</h4>
    ${m.picks.map((p) => `<div class="row"><span>${esc(p.market)} · ${esc(p.pick)}</span><span>modelo ${pct(p.prob)}${p.mkt_prob != null ? ` · mercado ${pct(p.mkt_prob)}` : ""} @ ${p.odds} <span class="${evCls(p.ev)}">${evTxt(p.ev)}</span></span></div>`).join("") || `<span class="muted">Sin cuotas</span>`}</div>`;
  if (!Object.keys(m.stats).length) html += `<p class="muted">Esta liga no publica córners/tarjetas/tiros en la fuente gratuita: se añadirán con API-Football.</p>`;
  body.innerHTML = html;
  body.querySelectorAll("[data-k]").forEach((c) => c.addEventListener("click", () => {
    const s = m.stats[c.dataset.k];
    openModal(`<h3>${s.label}</h3><div class="stat-tabs"><button data-w="total" class="on">Total</button><button data-w="home">${esc(H)}</button><button data-w="away">${esc(A)}</button></div><div id="mm"></div>`, (el) => {
      const go = (w) => {
        const mean = s[w + "_mean"], disp = s[w + "_disp"];
        lineCalcInline($("#mm", el), mean, disp);
      };
      el.querySelectorAll("[data-w]").forEach((b) => b.addEventListener("click", () => { el.querySelectorAll("[data-w]").forEach((x) => x.classList.toggle("on", x === b)); go(b.dataset.w); }));
      go("total");
    });
  }));
}
function lineCalcInline(el, mean, disp) {
  el.innerHTML = `<div class="muted">Media esperada ${mean}</div><label>Línea <input id="i-line" type="number" step="0.5" value="${Math.floor(mean) + 0.5}"></label>
    <label>Cuota Más de <input id="i-oo" type="number" step="0.01"></label><label>Cuota Menos de <input id="i-ou" type="number" step="0.01"></label><div id="i-out" class="out"></div>`;
  const upd = () => {
    const L = parseFloat($("#i-line", el).value), pO = nbOver(mean, disp, L), pU = 1 - pO;
    const oo = parseFloat($("#i-oo", el).value), ou = parseFloat($("#i-ou", el).value);
    const e = (p, o) => (o > 1 ? ` <span class="${evCls(p * o - 1)} ev-pill">EV ${evTxt(p * o - 1)}</span>` : "");
    $("#i-out", el).innerHTML = `<div class="row"><span>Más de ${L}</span><span>${pct(pO)} · justa ${fair(pO)}${e(pO, oo)}</span></div>
      <div class="row"><span>Menos de ${L}</span><span>${pct(pU)} · justa ${fair(pU)}${e(pU, ou)}</span></div>`;
  };
  el.querySelectorAll("input").forEach((i) => i.addEventListener("input", upd));
  upd();
}

// ---------- calculadoras ----------
function calcValue() {
  const p = parseFloat($("#v-prob").value) / 100, o = parseFloat($("#v-odds").value);
  if (!(p > 0 && o > 1)) { $("#v-out").textContent = ""; return; }
  const e = p * o - 1;
  $("#v-out").innerHTML = `Cuota justa <b>${fair(p)}</b> · EV <span class="${evCls(e)} ev-pill">${evTxt(e)}</span> ${e > 0 ? "→ hay value" : "→ no hay value"}`;
}
function calcArb() {
  const odds = ["#a1", "#a2", "#a3"].map((s) => parseFloat($(s).value)).filter((x) => x > 1);
  const T = parseFloat($("#a-total").value) || 100;
  if (odds.length < 2) { $("#a-out").textContent = ""; return; }
  const s = odds.reduce((a, o) => a + 1 / o, 0);
  const stakes = odds.map((o) => (T / o) / s);
  const ret = T / s;
  $("#a-out").innerHTML = s < 1
    ? `<span class="pos ev-pill">Arbitraje: +${((1 / s - 1) * 100).toFixed(2)}%</span><br>Apuesta: ${stakes.map((x, i) => `${String.fromCharCode(65 + i)} ${x.toFixed(2)}`).join(" · ")} → cobras ${ret.toFixed(2)} pase lo que pase`
    : `<span class="neg">Sin arbitraje</span> (margen combinado ${((s - 1) * 100).toFixed(2)}%)`;
}
["#v-prob", "#v-odds"].forEach((s) => $(s).addEventListener("input", calcValue));
["#a1", "#a2", "#a3", "#a-total"].forEach((s) => $(s).addEventListener("input", calcArb));
calcValue(); calcArb();

// ---------- arranque ----------
(async () => {
  const [meta, picks, nba, fut] = await Promise.all([load("meta"), load("picks"), load("nba"), load("futbol")]);
  if (meta) $("#updated").textContent = "Actualizado: " + when(meta.updated) + (meta.errors && meta.errors.length ? " · ⚠ errores en la última corrida" : "");
  renderPicks(picks); renderNBA(nba); renderFutbol(fut);
})();
