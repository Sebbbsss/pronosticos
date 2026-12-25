"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (p, d = 1) => (p == null ? "—" : (p * 100).toFixed(d) + "%");
// push: probabilidad de que devuelvan la apuesta (hándicaps enteros)
const fair = (p, push = 0) => (p > 0 ? ((1 - push) / p).toFixed(2) : "—");
const MIN_EV = 0.03;
const minOdd = (p, push = 0) => (p > 0 && p < 1 ? ((1 + MIN_EV - push) / p).toFixed(2) : "—");
const minNote = (src) => `<details class="note legend"><summary>Probabilidad: ${TAGS[/mercado/.test(src.split(/[,;:(]/)[0]) ? 1 : 2]} <u>¿Qué es la mín.?</u></summary><b>Mín.</b> = cuota desde la que hay value (EV ≥ ${MIN_EV * 100}%). Si Ecuabet u otra casa paga eso o más, conviene; si paga menos, no. Probabilidad: ${esc(src)}.</details>`;
const evTxt = (e) => (e == null ? "—" : ((e > 0 ? "+" : "") + (e * 100).toFixed(1) + "%").replace("-", "−"));
const evCls = (e) => (!e ? "" : e > 0 ? "pos" : "neg");
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const dec = (o) => (typeof o === "number" ? o.toFixed(2) : esc(o));
// el navegador puede tener el almacenamiento bloqueado o lleno: la página sigue y avisa al guardar
const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); return true; } catch { toast("Tu navegador no dejó guardar el dato (almacenamiento lleno o bloqueado)"); return false; } },
};
// un dato incompleto quita solo su parte, no la página
const BROKEN = `<div class="empty">Esta parte llegó con datos incompletos y no se puede mostrar. Se corrige con la siguiente actualización.</div>`;
const NO_DATA = "No se pudieron cargar los datos. Revisa tu conexión y recarga la página.";
const attempt = (fn, box) => { try { return fn(); } catch (x) { console.error(x); if (box) box.innerHTML = BROKEN; } };
const each = (list, fn) => (Array.isArray(list) ? list : []).forEach((x, i) => attempt(() => fn(x, i)));
const TZ = "America/Guayaquil";
// preparar un formato de fecha es lento y la lista pide cientos: cada uno se prepara una vez
const FORMATS = {};
const dateIn = (d, o) => (isNaN(d) ? String(d) : (FORMATS[JSON.stringify(o)] ??= new Intl.DateTimeFormat("es-EC", { timeZone: TZ, ...o })).format(d));
const fmt = (iso, o) => (iso ? dateIn(new Date(iso), { hour12: false, ...o }) : "");
const hhmm = (iso) => fmt(iso, { hour: "2-digit", minute: "2-digit" });
const dayLabel = (iso) => ({ 0: "Hoy", 1: "Mañana" }[dayOffset(iso)] || fmt(iso, { weekday: "short", day: "2-digit", month: "short" }));
const ecDays = (t) => Math.floor((new Date(t).getTime() - 5 * 36e5) / 864e5); // días enteros, hora de Ecuador (siempre UTC-5)
const dayOffset = (iso) => ecDays(iso) - ecDays(Date.now());
const started = (iso) => Date.parse(iso) <= Date.now();
const initials = (n) => String(n).replace(/[^A-Za-zÁÉÍÓÚÑáéíóúñ ]/g, "").split(" ").filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
const FLAGS = { "Inglaterra": "gb-eng", "Escocia": "gb-sct", "Gales": "gb-wls", "España": "es", "Alemania": "de", "Italia": "it", "Francia": "fr", "Países Bajos": "nl", "Holanda": "nl",
  "Portugal": "pt", "Bélgica": "be", "Turquía": "tr", "Grecia": "gr", "Argentina": "ar", "Brasil": "br", "México": "mx", "Estados Unidos": "us", "Austria": "at", "Suiza": "ch",
  "Dinamarca": "dk", "Noruega": "no", "Suecia": "se", "Polonia": "pl", "Rumanía": "ro", "Rusia": "ru", "Japón": "jp", "China": "cn", "Irlanda": "ie",
  "Finlandia": "fi", "Ecuador": "ec", "Colombia": "co", "Chile": "cl", "Perú": "pe", "Uruguay": "uy", "Paraguay": "py", "Bolivia": "bo", "Venezuela": "ve",
  "Arabia Saudita": "sa", "Australia": "au", "Croacia": "hr", "Serbia": "rs", "Ucrania": "ua", "República Checa": "cz", "Chequia": "cz", "Corea del Sur": "kr", "Europa": "eu",
  "Bulgaria": "bg", "Hungría": "hu", "Eslovaquia": "sk", "Eslovenia": "si", "Estonia": "ee", "Letonia": "lv", "Lituania": "lt", "Islandia": "is",
  "Moldavia": "md", "Kazajistán": "kz", "Catar": "qa", "Emiratos Árabes Unidos": "ae", "Egipto": "eg", "Canadá": "ca", "Nicaragua": "ni", "Chipre": "cy",
  "Israel": "il", "Costa Rica": "cr", "Sudáfrica": "za" };
const flag = (c) => (FLAGS[c] ? `<img class="flag" src="https://flagcdn.com/w40/${FLAGS[c]}.png" data-n="${esc(initials(c))}" alt="" loading="lazy">` : "");
// versión ligera de cada escudo (los originales pesan 40-100 KB y tardaban en salir) y, en ESPN, la de fondo oscuro: Juventus o Tottenham no se veían
const noDark = new Set(); // los que no la tienen
const small = (u) => (/^https:\/\/a\.espncdn\.com\/i\//.test(u) ? `https://a.espncdn.com/combiner/i?img=${u.slice("https://a.espncdn.com".length).replace("/500/", noDark.has(u) ? "/500/" : "/500-dark/")}&w=80&h=80` : /^https:\/\/r2\.thesportsdb\.com\/.*\.png$/.test(u) ? u + "/tiny" : u);
const hue = (n) => [...String(n)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
const dot = (n) => `<span class="dot" style="--h:${hue(n)}">${esc(initials(n))}</span>`;
// Foto de un jugador en un disco claro, con la cara acercada: ESPN y TheSportsDB la dan recortada, con los hombros; API-Football, con el
// fondo blanco. De qué sitio es lo dice su enlace. Hasta que carga, y si no hay («-») o falla, salen las iniciales
const FACES = [["e", /^https:\/\/a\.espncdn\.com\/i\/headshots\/[a-z]+\/players\/full\/\d+\.png$/], ["t", /^https:\/\/r2\.thesportsdb\.com\/images\/media\/player\/cutout\/\w+\.png$/], ["a", /^https:\/\/media\.api-sports\.io\/football\/players\/\d+\.png$/]];
const faceOf = (u) => FACES.find((f) => f[1].test(u))?.[0];
const headshot = (sport, id) => `https://a.espncdn.com/i/headshots/${sport}/players/full/${id}.png`; // NBA, NFL, NHL y MLB: con el número de jugador basta
const ready = new Set(); // las que ya cargaron: al repintar la lista salen de una vez, sin pasar por las iniciales
const face = (u, name, { crest = "", big = false } = {}) => {
  const k = faceOf(u), src = k === "e" ? `https://a.espncdn.com/combiner/i?img=${u.slice(21)}&w=${big ? 304 : 152}&h=${big ? 220 : 110}` : k === "t" ? `${u}/small` : u, ok = ready.has(src);
  return `<span class="face${ok ? ` f-${k}` : ""}${big ? " big" : ""}"><span aria-hidden="true">${ok ? "" : esc(initials(name))}${k ? `<img src="${esc(src)}" data-k="${k}" data-n="${esc(name)}" alt="" loading="lazy" decoding="async">` : ""}</span>${crest}</span>`;
};
document.addEventListener("load", (e) => { const i = e.target;
  if (!i.matches?.(".face > span > img")) return;
  ready.add(i.getAttribute("src")); i.closest(".face").classList.add(`f-${i.dataset.k}`); i.previousSibling?.remove(); }, true);
const logo = (url, name) => (faceOf(url) || url === "-" ? face(url, name) : url ? `<img class="logo" src="${esc(small(url))}" data-n="${esc(name)}" data-o="${esc(url)}" alt="" decoding="async">` : dot(name));
// si la versión ligera no carga, prueba el original; si tampoco, sale el distintivo con las iniciales
document.addEventListener("error", (e) => { const i = e.target;
  if (i.matches?.("img.flag")) return i.replaceWith(i.dataset.n);
  if (i.matches?.(".face > span > img")) {
    if (!i.dataset.r) { i.dataset.r = 1; return setTimeout(() => { i.src = i.src; }, 1500); } // un corte pasajero: una segunda oportunidad
    ready.delete(i.getAttribute("src")); i.closest(".face").classList.remove(`f-${i.dataset.k}`); i.parentNode.textContent = initials(i.dataset.n); return;
  }
  if (!i.matches?.("img.logo")) return;
  if (/500-dark/.test(i.src)) { noDark.add(i.dataset.o); i.src = small(i.dataset.o); }
  else if (i.dataset.o && i.src !== i.dataset.o) { i.src = i.dataset.o; delete i.dataset.o; } else i.outerHTML = dot(i.dataset.n); }, true);
// escudos de un partido a partir de su clave "deporte|partido" (vacío si ya no está en la lista)
const crests = (key) => {
  const e = S.events?.find((x) => x.vkey === key), two = e && (e.homeLogo || e.awayLogo) ? [logo(e.homeLogo, e.home), logo(e.awayLogo, e.away)] : [];
  return two.length ? `<span class="crests">${(key.includes(" @ ") ? two.reverse() : two).join("")}</span>` : ""; // en el orden del nombre
};
const nbaLogo = (abbr) => `https://a.espncdn.com/i/teamlogos/nba/500/${String(abbr).toLowerCase()}.png`;

// iconos de trazo propio (16×16, mismo grosor); decorativos salvo que lleven título
const ICO = {
  nba: '<circle cx="8" cy="8" r="6.2"/><path d="M8 1.8v12.4M1.8 8h12.4M3.7 3.5c2.6 2.4 2.6 6.6 0 9M12.3 3.5c-2.6 2.4-2.6 6.6 0 9"/>',
  nfl: '<path d="M2 14C1.4 6.600 6.600 1.400 14 2c.6 7.400-4.600 12.600-12 12Z"/><path d="m5.600 10.400 4.800-4.800M6.400 7.600l2 2M8 6l2 2"/>',
  nhl: '<path d="M12.500 1.800 8 11.200c-.4.800-1.100 1.300-2 1.300H2.200v-2.300h3.300"/><path d="M10.500 13.200h3.600"/>',
  mlb: '<circle cx="8" cy="8" r="6.2"/><path d="M4 3.300c1.900 2.600 1.900 6.800 0 9.400M12 3.300c-1.900 2.600-1.900 6.800 0 9.400"/>',
  tenis: '<circle cx="8" cy="8" r="6.2"/><path d="M2 6.500c4 .4 7-1 7.700-4.400M14 9.500c-4-.4-7 1-7.700 4.400"/>',
  save: '<path d="M4 2h8v12l-4-3.200L4 14Z"/>', x: '<path d="m4 4 8 8M12 4l-8 8"/>', ok: '<path d="m3 8.500 3.300 3.300L13 5"/>',
  ok2: '<path d="m1 8.500 3 3L10 5M7.500 11l.6.500L15 5"/>', dash: '<path d="M3.500 8h9"/>', star: '<path d="M8 1.800 9.700 6.050 14.280 6.360 10.760 9.300 11.880 13.740 8 11.300 4.120 13.740 5.240 9.300 1.720 6.360 6.300 6.050Z"/>', drop: '<path d="M8 3v9.600M4.200 9 8 12.800 11.800 9"/>', rise: '<path d="M8 13V3.400M4.200 7 8 3.200 11.800 7"/>', down: '<path d="M3.500 5.800 8 10.300l4.500-4.500"/>', back: '<path d="M9.500 3.500 5 8l4.500 4.500"/>', next: '<path d="M6.500 3.500 11 8l-4.500 4.500"/>',
  wait: '<circle cx="8" cy="8" r="6.2"/><path d="M8 4.500V8l2.400 1.600"/>', hand: '<path d="M3 13.200 3.600 10.500 10.800 3.300l2 2-7.200 7.200Z"/>',
  warn: '<path d="M8 2.200 14.300 13.500H1.700ZM8 6.500v3.300M8 11.600v.2"/>',
};
const ico = (n, label = "") => `<svg class="ico" viewBox="0 0 16 16" ${label ? `role="img" aria-label="${label}"` : 'aria-hidden="true"'}>${ICO[n]}</svg>`;
const RES = { won: `<span class="pos">${ico("ok", "Ganada")}</span>`, lost: `<span class="neg">${ico("x", "Perdida")}</span>`, void: ico("dash", "Nula"), pending: ico("wait", "Pendiente"), manual: ico("hand", "La marcas tú") };

// ---------- distribuciones ----------
// Binomial negativa, menos una parte z de partidos en blanco o, con `half`, a medias: 1 = repartidos por igual entre 0 y lo
// normal, 2 = más cerca del 0
function nbOver(mean, disp, line, z = 0, half = 0) {
  if (!(mean > 0)) return 0;
  const k = Math.floor(line);
  let cdf = 0;
  mean /= 1 - z * (half ? half / (half + 1) : 1);
  if (disp <= 1.0001) { let p = Math.exp(-mean); for (let i = 0; i <= k; i++) { cdf += p; p *= mean / (i + 1); } }
  else { const r = mean / (disp - 1), q = r / (r + mean); let p = Math.pow(q, r); for (let i = 0; i <= k; i++) { cdf += p; p *= ((i + r) / (i + 1)) * (1 - q); } }
  return Math.min(1, Math.max(0, (1 - z) * (1 - cdf) + (half ? z * Math.max(0, 1 - (k + 1) / (Math.floor(mean) + 1)) ** half : 0)));
}
function normCdf(x, m, s) {
  const z = (x - m) / (s * Math.SQRT2), t = 1 / (1 + 0.3275911 * Math.abs(z));
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-z * z);
  return 0.5 * (1 + (z >= 0 ? y : -y));
}

// ---------- estado ----------
const US_SPORTS = ["nfl", "nhl", "mlb"];
const SPORT_NAME = { futbol: "fútbol", nba: "NBA", nfl: "NFL", nhl: "NHL", mlb: "MLB", tenis: "tenis (Grand Slams, Masters / WTA 1000 y Finales)" };
const S = { sport: "value", day: "all", onlyValue: false, league: "", sel: null, data: {}, events: [] };

async function load(name) {
  try { const r = await fetch(`data/${name}.json?v=${Date.now()}`); const j = r.ok ? await r.json() : null; return j && typeof j === "object" ? j : null; } catch { return null; }
}

function buildEvents() {
  const ev = [];
  each(S.data.nba?.games, (g) => {
    const m = g.model;
    ev.push({
      id: "nba-" + g.event_id, sport: "nba", comp: "NBA", compSub: "Estados Unidos", compIco: ico("nba"), when: g.date,
      home: g.home_name, away: g.away_name, homeLogo: nbaLogo(g.home), awayLogo: nbaLogo(g.away),
      p: [m.final?.p_home ?? m.p_home, 0, 1 - (m.final?.p_home ?? m.p_home)], ph: m.final?.p_home ?? m.p_home, pa: 1 - (m.final?.p_home ?? m.p_home),
      proj: [Math.round(m.final?.pts_home ?? m.pts_home), Math.round(m.final?.pts_away ?? m.pts_away)], projLabel: "puntos proyectados",
      raw: g,
    });
  });
  each(S.data.futbol?.matches, (x, i) => {
    const g = x.goals_final || x.goals;
    ev.push({
      id: `fut-${i}`, sport: "futbol", comp: x.league, compSub: x.country, compIco: flag(x.country) || initials(x.league).slice(0, 2), when: x.kickoff,
      home: x.home, away: x.away, homeLogo: x.home_logo, awayLogo: x.away_logo, p: [g["1"], g.X, g["2"]], ph: g["1"], pa: g["2"], pd: g.X,
      proj: (x.xg_market || [x.xg_home, x.xg_away]).map((v) => (v == null ? "—" : v.toFixed(2))), projLabel: "goles esperados",
      lowData: x.low_data, raw: x,
    });
  });
  for (const sp of US_SPORTS) {
    const d = S.data[sp];
    each(d?.games, (g) => {
      const m = g.model, ph = m.final?.p_home ?? m.p_home;
      ev.push({
        id: `${sp}-${g.event_id}`, sport: sp, comp: d.label, compSub: d.country, compIco: ICO[sp] ? ico(sp) : d.label, when: g.date,
        home: g.home_name, away: g.away_name, homeLogo: g.home_logo, awayLogo: g.away_logo,
        p: [ph, 0, 1 - ph], ph, pa: 1 - ph, proj: [m.final?.pts_home ?? m.pts_home, m.final?.pts_away ?? m.pts_away].map((v) => v.toFixed(1)), projLabel: `${esc(d.unit)} proyectados`,
        lowData: g.low_data, raw: g, vkey: `${d.label}|${g.away} @ ${g.home}`, label: `${g.away} @ ${g.home}`,
      });
    });
  }
  const SURF = { hard: "pista dura", clay: "arcilla", grass: "césped" };
  each(S.data.tenis?.matches, (m) => {
    const f = m.final || m.model;
    ev.push({
      id: `ten-${m.id}`, sport: "tenis", comp: m.event, compSub: `${m.tour} · ${SURF[m.surface] || m.surface}`, compIco: ico("tenis"), when: m.date,
      home: m.p1, away: m.p2, homeLogo: m.ph?.[0] || "-", awayLogo: m.ph?.[1] || "-", p: [f.p1, 0, f.p2], ph: f.p1, pa: f.p2, proj: m.elo, projLabel: "rating Elo",
      lowData: m.low_data, raw: m, vkey: `Tenis|${m.p1} vs ${m.p2}`, label: `${m.p1} vs ${m.p2}`,
    });
  });
  for (const e of ev) {
    if (e.sport === "nba") { e.vkey = `NBA|${e.raw.away} @ ${e.raw.home}`; e.label = `${e.raw.away} @ ${e.raw.home}`; }
    if (e.sport === "futbol") { e.vkey = `Fútbol|${e.home} vs ${e.away}`; e.label = `${e.home} vs ${e.away}`; }
  }
  // El value de cada fila es el mismo del listado (mezcla modelo + mercado), no el EV crudo del modelo
  const vals = S.data.picks?.value || [];
  for (const e of ev) { e.values = vals.filter((v) => `${v.sport}|${v.event}` === e.vkey); e.key = evKey(e.vkey, e.when); }
  S.events = ev.filter((e) => e.home && e.away && !isNaN(Date.parse(e.when)) && e.p.every((x) => x >= 0 && x <= 1));
  for (const e of S.events) if (isFav(e)) FAV.m.set(favId(e), e.when); // si cambió la hora, vale la nueva
  for (const [k, w] of FAV.m) if (!(Date.parse(w) > Date.now() - 2 * 864e5)) FAV.m.delete(k);
}

// ---------- lista ----------
const inTab = (e) => (S.sport === "value" ? e.values.length : e.sport === S.sport);
function filtered(day = S.day) {
  return S.events.filter((e) => inTab(e) &&
    (day === "live" ? evNow(e).on : day === "all" || dayOffset(e.when) === +day) &&
    (!S.onlyValue || e.values.length) &&
    (!S.league || `${e.compSub} · ${e.comp}` === S.league));
}

function renderFilter() {
  const box = $("#list-filter");
  if (S.sport !== "futbol") { box.innerHTML = ""; return; }
  const leagues = [...new Set(S.events.filter((e) => e.sport === "futbol").map((e) => `${e.compSub} · ${e.comp}`))].sort();
  box.innerHTML = `<select id="league" aria-label="Competición"><option value="">Todas las competiciones</option>${leagues.map((l) => `<option ${l === S.league ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><button class="btn-sm" id="fold-all"></button>`;
  $("#league").onchange = (e) => { S.league = e.target.value; renderList(); };
}

// ligas plegadas: se recuerdan en este navegador, aparte en cada deporte y en «Value»
const folded = new Set((() => { try { return [].concat(JSON.parse(store.get("lj_fold") || "[]")); } catch { return []; } })());
const saveFolds = () => store.set("lj_fold", JSON.stringify([...folded].slice(-300)));
const isOff = (h) => h.getAttribute("aria-expanded") === "false";
function fold(h, off, keep = true) {
  h.closest(".comp").classList.toggle("off", off);
  h.setAttribute("aria-expanded", !off);
  if (keep) folded[off ? "add" : "delete"](`${S.sport}|${h.dataset.k}`);
}
function foldAll() {
  const b = $("#fold-all"), hs = $$("button.comp-h").filter((h) => h.dataset.k !== FAVS), open = hs.some((h) => !isOff(h));
  if (!b) return;
  b.hidden = hs.length < 2;
  b.textContent = open ? "Plegar todas" : "Abrir todas";
  b.onclick = () => { hs.forEach((h) => fold(h, open)); saveFolds(); foldAll(); };
}

// ---------- favoritos ----------
// La estrella deja un partido o una liga al principio de la lista. Se guardan en este navegador: los partidos { clave: hora } y las ligas [ "deporte|país · liga" ]
const FAVS = "Favoritos";
const FAV = (() => {
  let f; try { f = JSON.parse(store.get("lj_fav") || "{}"); } catch { /* copia dañada: se empieza de cero */ }
  return { m: new Map(f?.m && typeof f.m === "object" ? Object.entries(f.m) : []), l: new Set(Array.isArray(f?.l) ? f.l : []) };
})();
const favId = (e) => (e.sport === "futbol" ? e.vkey : e.id); // en fútbol el número cambia en cada actualización
const isFav = (e) => FAV.m.has(favId(e));
const lgKey = (e) => `${e.sport}|${e.compSub} · ${e.comp}`;
const star = (on, attr, name) => `<button class="star" ${attr} aria-pressed="${on}" aria-label="Favorito: ${esc(name)}" title="Dejar arriba, en favoritos">${ico("star")}</button>`;
const starOf = (e) => star(isFav(e), `data-m="${esc(e.id)}"`, `${e.home} – ${e.away}`);
function toggleFav(b) {
  const lg = b.dataset.l, e = lg ? null : S.events.find((x) => x.id === b.dataset.m), on = b.getAttribute("aria-pressed") !== "true";
  if (!lg && !e) return;
  if (lg) FAV.l[on ? "add" : "delete"](lg); else if (on) FAV.m.set(favId(e), e.when); else FAV.m.delete(favId(e));
  const ok = store.set("lj_fav", JSON.stringify({ m: Object.fromEntries(FAV.m), l: [...FAV.l] }));
  const same = (x) => (lg ? x.dataset.l === lg : x.dataset.m === e.id), mine = () => $$("#list .star").find(same), here = $("#list").contains(b);
  // la lista se reordena sin mover lo que tienes delante: la referencia es la primera fila a la vista después de la tocada
  const from = mine(), own = from?.closest(lg ? ".comp" : ".ev-w"), rows = $$("#list .ev, #list .comp.off .comp-h").filter((x) => x.offsetParent && !own?.contains(x));
  const ref = from && (rows.find((x) => from.compareDocumentPosition(x) & 4) || rows.at(-1)), y = ref?.getBoundingClientRect().top;
  renderList(true);
  const now = ref && $$("#list .ev, #list .comp-h").find((x) => (ref.dataset.id ? x.dataset.id === ref.dataset.id : x.dataset.k === ref.dataset.k));
  if (now) window.scrollBy(0, now.getBoundingClientRect().top - y);
  if (here) mine()?.focus({ preventScroll: true });
  $$("#detail .star, #find .star").filter(same).forEach((x) => x.setAttribute("aria-pressed", on));
  if (on && ok) toast(lg ? "Esta liga sale ahora al principio" : "Arriba, en Favoritos");
}
document.addEventListener("click", (x) => { const b = x.target.closest?.(".star"); if (b) toggleFav(b); });

// Cómo va un partido de la lista: si se está jugando, su marcador [local, visitante], el momento y las dos líneas cortas de la hora
const LASTS = { futbol: 2, nba: 2.7, nfl: 3.4, nhl: 2.8, mlb: 3.3, tenis: 3 }; // horas que suele durar: sin marcador, pasadas esas se da por jugado
const BRIEF = { "por empezar": "en breve", interrumpido: "parado", suspendido: "susp.", aplazado: "aplaz.", cancelado: "canc." };
// «24'», «~24'» o «45+2'», en grande; si no es un minuto, el texto tal cual
const minHtml = (t) => (/^~?\d+(\+\d*)?'$/.test(t) ? `<b class="num"${t[0] === "~" ? ' title="Minuto aproximado: sale de la hora de inicio"' : ""}>${t}</b>` : t);
function evNow(e) {
  const tbd = e.raw?.time_tbd, hour = tbd ? '<span title="Hora por confirmar">a conf.</span>' : hhmm(e.when), fin = [].concat(live.ix?.[e.key] || []);
  const r = LIVE[e.key] || (fin[0] === "fin" && { txt: "final", on: false, pts: [+fin[1], +fin[2]] }), amber = (t) => `<span class="live">${t}</span>`;
  const mid = Date.now() - Date.parse(e.when) < LASTS[e.sport] * 36e5;
  if (r && (r.pts || !r.on)) { // empezado y sin marcador: por la hora
    const t = r.txt.replace(" cuarto", " C").replace(" periodo", " P").replace(" entrada", " ent.").replace("prórroga", "prórr.");
    const two = /^(.+?) ([\d:.]+(?: s)?)$/.exec(t) || /^(fin) del (.+)$/.exec(t), b = BRIEF[t] || t;
    if (r.old) return { on: mid, old: true, txt: "sin señal", score: r.pts, time: `${hour}<br><span title="La fuente dejó de actualizarlo: es el último marcador que dio">sin señal</span>` };
    return { on: r.on, txt: r.txt, score: r.pts || null, time: two ? amber(`${two[1]}<br>${two[1] === "fin" ? two[2] : `<b class="num">${two[2]}</b>`}`) : r.on ? amber(minHtml(b)) : `${hour}<br>${b}` };
  }
  if (tbd || !started(e.when)) return { on: false, time: `${hour}<br>${dayLabel(e.when) === "Hoy" ? "" : esc(dayLabel(e.when).replace(/^(\S+?),? (\d+) .*/, "$1 $2"))}` };
  return { on: mid, time: `${hour}<br>${mid ? amber("en juego") : "jugado"}` };
}
const compN = (list) => { // lo que dice una liga plegada
  const val = S.sport === "value" ? 0 : list.filter((e) => e.values.length).length, on = list.filter((e) => evNow(e).on).length;
  return [val && `<b class="pos">${val} con value</b>`, on && `<b class="live">${on} en juego</b>`, !(val && on) && plural(list.length, "partido", "partidos")].filter(Boolean).join(" · ");
};

// x: su grupo tiene columna de empate; lg: dice de qué liga es (en «Favoritos» van mezcladas)
function evRow(e, x, lg) {
  const [h, d, a] = e.p, top = Math.max(h, d, a);
  const best = e.values.slice().sort((x, y) => y.ev - x.ev)[0];
  const cell = (p, who, c) => `<span class="ev-p num ${c}${p === top ? " fav" : ""}" title="${who}">${pct(p, 0)}</span>`;
  const n = evNow(e), pts = (i) => `<b class="num${n.old ? " old" : n.on ? " live" : ""}">${n.score ? n.score[i] : ""}</b>`;
  return `<div class="ev-w">${starOf(e)}<div class="ev ${S.sel === e.id ? "sel" : ""}" data-id="${esc(e.id)}" role="button" tabindex="0">
    <div class="ev-time num">${n.time}</div>
    <div class="ev-teams">
      <div class="ev-team">${logo(e.homeLogo, e.home)}<span>${esc(e.home)}</span>${pts(0)}</div>
      <div class="ev-team">${logo(e.awayLogo, e.away)}<span>${esc(e.away)}</span>${pts(1)}</div>
      ${best ? `<div class="ev-val"><b class="num">${evTxt(best.ev)}</b> ${esc(best.pick)}</div>` : e.lowData ? `<div class="ev-low">pocos datos</div>` : ""}${lg ? `<div class="ev-lg">${e.compIco.startsWith("<") ? e.compIco : ""}${esc(e.comp)}</div>` : ""}
    </div>
    ${cell(h, "Gana " + esc(e.home), "h")}${d ? cell(d, "Empate", "d") : x ? "<span></span>" : ""}${cell(a, "Gana " + esc(e.away), "a")}</div></div>`;
}

const put = (el, html) => { if (el && el.innerHTML !== String(html)) el.innerHTML = html; };
const paintCount = () => put($("#live-n"), filtered("live").length || "");
// keep: redibujada sola porque empezó o acabó un partido; lo que se está leyendo no se toca
function renderList(keep) {
  const evs = filtered().sort((a, b) => Date.parse(a.when) - Date.parse(b.when));
  const box = $("#list");
  paintCount();
  if (!evs.length && S.day === "live") {
    const next = S.events.filter((e) => inTab(e) && !started(e.when) && !e.raw?.time_tbd).sort((a, b) => Date.parse(a.when) - Date.parse(b.when))[0];
    box.innerHTML = `<div class="empty">Ahora no hay ninguno en juego.${next ? ` El próximo: <b>${esc(next.home)}</b> contra <b>${esc(next.away)}</b>, ${dayTag(next.when) || "hoy"} a las ${hhmm(next.when)}.` : ""}</div>`;
    foldAll();
    return;
  }
  if (!evs.length) {
    const none = S.sport !== "value" && !S.events.some((e) => e.sport === S.sport);
    box.innerHTML = `<div class="empty">${!S.data[S.sport === "value" ? "picks" : S.sport] ? NO_DATA
      : S.sport === "value" ? "Ningún partido supera el umbral de value ahora mismo. La próxima actualización puede cambiarlo."
      : none ? `No hay partidos de ${SPORT_NAME[S.sport] || S.sport} en los próximos 2 días (fuera de temporada o sin torneo grande en juego). Aparecerán solos cuando haya.`
      : "No hay partidos con estos filtros."}</div>`;
    S.sel = null;
    $("#detail").innerHTML = `<div class="empty">Elige un partido de la lista para ver sus mercados.</div>`;
    document.body.classList.remove("show-detail");
    return;
  }
  const groups = new Map();
  for (const e of evs) { const k = isFav(e) ? FAVS : `${e.compSub} · ${e.comp}`; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e); }
  const solo = groups.size < 2 || S.day === "live"; // con una sola liga no hay nada que plegar; lo que está en juego se ve siempre
  const many = ["value", "futbol", "tenis"].includes(S.sport), rank = ([k, list]) => (k === FAVS ? 2 : +FAV.l.has(lgKey(list[0]))); // NBA, NFL, MLB y NHL son una sola liga: no hay qué ordenar
  box.innerHTML = [...groups].sort((a, b) => rank(b) - rank(a)).map(([k, list]) => {
    const f = k === FAVS, x = list.some((e) => e.p[1]), off = !solo && folded.has(`${S.sport}|${k}`), ic = f ? ico("star") : list[0].compIco, tag = solo ? "div" : "button";
    return `<div class="comp${x ? "" : " no-x"}${off ? " off" : ""}${f ? " favs" : ""}">
      <div class="comp-top">${many && !f ? star(FAV.l.has(lgKey(list[0])), `data-l="${esc(lgKey(list[0]))}"`, list[0].comp) : ""}<${tag} class="comp-h"${solo ? "" : ` data-k="${esc(k)}" aria-expanded="${!off}" title="Plegar o abrir"`}><span class="comp-ico">${solo ? "" : `<i class="chev">${ico("down")}</i>`}${ic.startsWith("<") ? ic : esc(ic)}</span><span class="comp-t"><span class="comp-name">${f ? FAVS : esc(list[0].comp)}</span><span class="comp-sub">${f ? "" : esc(list[0].compSub)}</span></span>${
        (x ? ["1", "X", "2"] : ["1", "2"]).map((t) => `<span class="ev-c" aria-hidden="true">${t}</span>`).join("")}<span class="comp-n">${compN(list)}</span></${tag}></div>
      ${list.map((e) => evRow(e, x, f && many)).join("")}</div>`;
  }).join("");
  $$("button.comp-h", box).forEach((h) => (h.onclick = () => {
    const off = !isOff(h);
    fold(h, off); saveFolds(); foldAll();
    // la cabecera va pegada arriba: al plegar una liga larga desde la mitad, que no se pierda de vista
    const up = h.closest(".comp").getBoundingClientRect().top - 56;
    if (off && up < 0) window.scrollBy(0, up);
  }));
  foldAll();
  $$(".ev", box).forEach((el) => {
    const go = () => select(el.dataset.id);
    el.onclick = go;
    el.onkeydown = (k) => { if (k.key === "Enter" || k.key === " ") { k.preventDefault(); go(); } };
  });
  if (!keep && (!S.sel || !evs.find((e) => e.id === S.sel))) { if (window.innerWidth > 820) select($(".comp:not(.off) .ev", box)?.dataset.id || evs[0].id, false); }
}
// Pone al día la hora y el marcador de una fila
function paintRow(row, e) {
  const n = evNow(e);
  put($(".ev-time", row), n.time);
  $$(".ev-team b", row).forEach((b, i) => {
    const v = String(n.score?.[i] ?? "");
    b.classList.toggle("old", !!n.old); b.classList.toggle("live", n.on && !n.old);
    if (b.textContent === v) return;
    if (b.textContent && n.on && e.sport !== "nba") { b.classList.add("new"); setTimeout(() => b.classList.remove("new"), 15000); } // acaba de marcar
    b.textContent = v;
  });
}
// Cada minuto: hora, marcador y cuántos se están jugando, sin rehacer la lista
function paintList() {
  const rows = $$("#list .ev"), byId = new Map(S.events.map((e) => [e.id, e]));
  if (S.day === "live" && filtered().map((e) => e.id).sort().join() !== rows.map((r) => r.dataset.id).sort().join()) renderList(true);
  else for (const c of $$("#list .comp")) {
    const list = $$(".ev", c).map((row) => { const e = byId.get(row.dataset.id); paintRow(row, e); return e; });
    put($(".comp-n", c), compN(list));
  }
  $$("#find .ev[data-id]").forEach((row) => paintRow(row, byId.get(row.dataset.id)));
  paintCount();
  if (byId.has(S.sel)) paintHead(byId.get(S.sel));
}

function select(id, scroll = true) {
  S.sel = id;
  $$(".ev").forEach((el) => el.classList.toggle("sel", el.dataset.id === id));
  // si lo abriste desde otra parte y su liga está plegada, se abre para que lo veas en la lista (sin cambiar lo guardado)
  const shut = scroll && $(".comp.off .ev.sel")?.closest(".comp");
  if (shut) { fold($(".comp-h", shut), false, false); foldAll(); }
  const e = S.events.find((x) => x.id === id);
  if (!e) return;
  renderDetail(e);
  document.body.classList.add("show-detail");
  if (scroll) $("#detail").scrollTop = 0;
}

// ---------- detalle ----------
function viewsOf(e) {
  const last = ["Últimos 5", formTab], table = ["Posiciones", tableTab], value = ["Value", valueTab], players = ["Jugadores", nbaPlayers];
  const VIEWS = { nba: [["Mercados", nbaMarkets], last, table, players, value],
    futbol: [["Mercados", futMarkets], last, table, ["Bet Builder", futBuilder], ["Estadísticas", futStats], ["Jugadores", futPlayers], value],
    tenis: [["Mercados", tenMarkets], last, value] };
  return VIEWS[e.sport] || [["Mercados", usMarkets], last, table, ...(e.raw.players ? [players] : []), value];
}
function renderDetail(e) {
  const [h, d, a] = e.p;
  const conf = viewsOf(e);
  const tabs = conf.map((x) => x[0]);
  const isT = e.sport === "tenis";
  $("#detail").innerHTML = `
    <button class="ghost back" id="back">${ico("back")} Volver</button>
    <div class="d-head">
      <div class="d-comp"><span>${esc(e.compSub)} · ${esc(e.comp)}${isT && e.raw.round ? ` · ${esc(e.raw.round)}` : ""}${e.raw.referee ? ` · Árbitro ${esc(e.raw.referee)}` : ""}${e.raw.lineups ? ' · <span class="pos">alineaciones confirmadas</span>' : ""}</span>
        <span class="d-when num">${esc(dayLabel(e.when))} · ${e.raw?.time_tbd ? "hora por confirmar" : hhmm(e.when)}</span>${starOf(e)}</div>
      <div class="d-match"><div class="d-team">${logo(e.homeLogo, e.home)}<span>${esc(e.home)}</span></div><b class="d-proj num">${e.proj[0]}</b>
        <div class="d-team">${logo(e.awayLogo, e.away)}<span>${esc(e.away)}</span></div><b class="d-proj num">${e.proj[1]}</b><small class="d-exp"></small><small class="d-lab">${e.projLabel}</small></div>
      <div class="d-line">${[[h, "h", isT ? e.home : "Local"], ...(d ? [[d, "d", "Empate"]] : []), [a, "a", isT ? e.away : "Visitante"]].map(([p, k, t]) => `<div class="${k}" style="flex-grow:${Math.round(p * 1000)}"><b class="num">${pct(p, 0)}</b><span>${esc(t)}</span></div>`).join("")}</div>
      <p class="d-note live" hidden>Probabilidades de antes de empezar: no las compares con cuotas en vivo.</p>
    </div>
    <div class="tabs" role="tablist">${tabs.map((t, i) => `<button data-t="${i}" class="${i ? "" : "on"}">${t}</button>`).join("")}</div>
    <div class="d-body" id="d-body"></div>`;
  paintHead(e);
  $("#back").onclick = () => document.body.classList.remove("show-detail");
  const bar = $(".tabs"), more = () => bar.classList.toggle("more", bar.scrollWidth - bar.clientWidth - bar.scrollLeft > 14);
  bar.onscroll = more; new ResizeObserver(more).observe(bar); document.fonts?.ready.then(more);
  const body = $("#d-body"), show = (i) => attempt(() => { S.view = `${e.sport}|${tabs[i]}`; S.drawn = conf[i][1](body, e); houseBar(body, e); secAll(); }, body); // drawn: las que piden sus datos aparte, cuando acaban
  $$(".tabs button").forEach((b) => (b.onclick = () => {
    $$(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
    const l = b.offsetLeft - bar.offsetLeft, r = l + b.offsetWidth + 52; // entera, sin que la tape el desvanecido
    if (l < bar.scrollLeft) bar.scrollLeft = l - 24; else if (r > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = r - bar.clientWidth;
    show(+b.dataset.t);
  }));
  show(0);
}

// Ya empezado, el número grande es el marcador y lo que se esperaba baja a una línea
function paintHead(e) {
  const n = evNow(e), s = n.score;
  $$(".d-proj").forEach((b, i) => { put(b, s ? s[i] : e.proj[i]); b.classList.toggle("live", !!s && n.on && !n.old); });
  put($(".d-lab"), s ? `<span class="${n.on && !n.old ? "live" : ""}">${minHtml(n.txt)}</span>` : e.projLabel);
  $(".d-note").hidden = !n.on;
  put($(".d-exp"), s ? `Antes de empezar: ${e.proj.join(" – ")} ${e.projLabel}` : "");
}

// ---------- cuota de tu casa en cada mercado (se guarda solo en este navegador) ----------
const HOUSES = ["Ecuabet", "Betano", "Doradobet", "Bet593", "1xBet", "Stake", "Forbet", "Astrobet", "Databet"];
const MAX_SANE_EV = 0.15; // por encima casi siempre es otro mercado, otra línea o una baja que el modelo no ve
const loadHouse = () => store.get("lj_house") ?? HOUSES[0]; // "" = oculto
const loadHouseOdds = () => { try { return cleanOdds(JSON.parse(store.get("lj_odds") || "{}")); } catch { return {}; } };
// { evKey: { when, o: { "mercado|pick": { casa: [cuota, momento] } } } }; se descartan los partidos de hace más de 2 días
function saveHouseOdd(e, cell, mine) {
  const k = evKey(e.vkey, e.when);
  const all = Object.fromEntries(Object.entries(loadHouseOdds()).filter(([, x]) => Date.parse(x.when) > Date.now() - 2 * 864e5));
  all[k] = { when: e.when, o: { ...all[k]?.o, [cell]: mine } };
  store.set("lj_odds", JSON.stringify(all));
}
// acepta coma o punto; null si no es una cuota decimal válida
const parseOdd = (t) => { const o = /^\d+([.,]\d*)?$/.test(t.trim()) ? parseFloat(t.trim().replace(",", ".")) : NaN; return o > 1 && o <= 1000 ? o : null; };
function houseVerdict(p, push, o, soft) {
  const ev = p * o + push - 1;
  if (ev > MAX_SANE_EV) return { ev, cls: "warn", txt: "muy alta: revisa mercado y línea" };
  if (o >= parseFloat(minOdd(p, push))) return { ev, cls: "pos", txt: soft ? "conviene según el modelo" : "conviene" };
  return ev > 0 ? { ev, cls: "warn", txt: "muy justa" } : { ev, cls: "neg", txt: "no conviene" };
}
// casillas de mercado de una vista ya dibujada: clave estable, probabilidad y si es solo del modelo
function marketCells(body) {
  const softAll = /solo modelo|modelo calibrado/.test($(".legend", body)?.textContent || "");
  return $$(".odd.pb[data-p]", body).filter((c) => +c.dataset.p > 0 && +c.dataset.p < 1).map((el) => {
    const label = $(".k", el).textContent;
    const title = ($(".mkt-h span", el.closest(".mkt"))?.textContent || "").split(" · ")[0].replace(/^[^\p{L}]+/u, "").trim();
    return { el, label, title, key: `${title}|${label}`, p: +el.dataset.p, push: +el.dataset.push || 0, leg: el.dataset.leg || "",
      soft: softAll || /modelo|mitad|reglamentario/i.test(title) };
  });
}
function houseBar(body, e) {
  const cells = marketCells(body), house = loadHouse();
  body.classList.toggle("has-house", !!house && !!cells.length);
  if (!cells.length) return;
  $$(".odds-h .hh", body).forEach((x) => (x.textContent = house));
  const legend = $(".legend", body), saved = loadHouseOdds()[evKey(e.vkey, e.when)]?.o || {};
  const bar = document.createElement("div");
  bar.className = "hb-bar";
  bar.innerHTML = `<label>Comparar con <select aria-label="Casa de apuestas">${HOUSES.map((h) => `<option${h === house ? " selected" : ""}>${h}</option>`).join("")}<option value=""${house ? "" : " selected"}>No comparar</option></select></label>
    <button class="btn-sm" id="sec-all"></button>
    ${house ? `<span class="note">Escribe la cuota de ${esc(house)} en cada mercado y te digo si conviene.</span>` : ""}`;
  $("select", bar).onchange = (x) => { store.set("lj_house", x.target.value); $(".tabs button.on").click(); };
  if (legend) legend.after(bar); else body.prepend(bar);
  if (!house) return;
  cells.forEach(({ el: c, p, push, label, title, key, soft, leg }) => {
    const row = document.createElement("div");
    row.className = "hb";
    row.innerHTML = `<input type="text" inputmode="decimal" autocomplete="off" maxlength="7" placeholder="cuota" aria-label="Cuota de ${esc(house)}: ${esc(title)}, ${esc(label)}"><span class="hb-r"></span>`;
    const inp = $("input", row), out = $(".hb-r", row);
    let mine = { ...saved[key] };
    if (mine[house]) inp.value = mine[house][0];
    const show = () => {
      const o = parseOdd(inp.value);
      if (!o) { out.innerHTML = inp.value.trim() ? `<span class="note">ej. 1.85</span>` : ""; return; }
      const v = houseVerdict(p, push, o, soft), h = Math.floor((Date.now() - (mine[house]?.[1] || Date.now())) / 36e5);
      const best = Object.entries(mine).filter(([k, x]) => k !== house && x[0] > o).sort((a, b) => b[1][0] - a[1][0])[0];
      out.innerHTML = `<b class="${v.cls}">${evTxt(v.ev)}</b> <span class="${v.cls}">${v.txt}</span>${h >= 3 ? ` <span class="note">puesta hace ${h} h</span>` : ""}${best ? ` <span class="note">${esc(best[0])} paga más: ${best[1][0]}</span>` : ""} <a class="hb-bet" title="Guardar en Mis apuestas">La aposté</a>`;
      $(".hb-bet", out).onclick = () => betDialog([{ evKey: evKey(e.vkey, e.when), event: e.label, label: `${label} (${title})`, spec: leg ? specFor(leg, label, e) : null, when: e.when }], p, o, house);
    };
    inp.oninput = () => {
      const o = parseOdd(inp.value);
      const others = Object.fromEntries(Object.entries(mine).filter(([k]) => k !== house));
      mine = o ? { ...others, [house]: [o, Date.now()] } : others;
      saveHouseOdd(e, key, mine);
      show();
    };
    show();
    c.append(row);
  });
}

// color de la barra según a quién favorece la selección: local, visitante o ninguno
const sideOf = (leg) => (/^(g:(1|1X|hs|h2)|n:(mlh|sph)|s:.*:home:.*)$/.test(leg) ? "s-h " : /^(g:(2|X2|as|a2)|n:(mla|spa)|s:.*:away:.*)$/.test(leg) ? "s-a " : leg === "g:X" ? "s-d " : "");
const odd = (k, p, extra = "", attrs = "", leg = "", push = 0) => `<div data-p="${p ?? ""}" data-push="${push || 0}" style="--p:${Math.max(0, Math.min(1, p || 0)) * 100}%" class="odd pb ${sideOf(leg)}${attrs}${leg && p > 0 && p < 1 ? " addable" : ""}" title="Cuota justa ${fair(p, push)} · mínima para value ${minOdd(p, push)}${leg ? " · toca para agregar a tu combinada" : ""}"${leg ? ` data-leg="${esc(leg)}" data-lp="${p}" data-lk="${esc(k)}"` : ""}><span class="k">${esc(k)}</span><span class="v num"><b>${pct(p)}</b><small class="min">${minOdd(p, push)}</small>${extra}</span></div>`;
// barra comparativa a dos lados (jugador/equipo A vs B); el mejor valor se resalta
function cmpRow(lab, a, b, isPct, lowGood, d = 1, txt = null) {
  const f = (v, i) => (v == null ? "—" : txt ? txt[i] : isPct ? pct(v, 0) : v.toFixed(d));
  const tot = (a || 0) + (b || 0), wa = tot ? ((a || 0) / tot) * 100 : 0;
  const better = a == null || b == null || a === b ? 0 : (a > b) !== !!lowGood ? 1 : 2;
  return `<div class="cmp"><span class="num ${better === 1 ? "pos" : ""}">${f(a, 0)}</span><div class="cmp-mid"><small>${esc(lab)}</small>
    <div class="cmp-bar"><i class="h" style="width:${wa}%"></i><i class="a" style="width:${tot ? 100 - wa : 0}%"></i></div></div><span class="num ${better === 2 ? "pos" : ""}">${f(b, 1)}</span></div>`;
}
// cabecera de columnas del tablero; la de la casa la rellena houseBar
const ODDS_H = `<div class="odds-h" aria-hidden="true"><span></span><span>Prob.</span><span>Mín.</span><span class="hh"></span></div>`;
const block = (title, inner, action = "") => sect(title, `<div class="odds">${inner.includes('class="odd pb') ? ODDS_H : ""}${inner}</div>`, action);

// Sección de un partido: tocar su título la pliega. Se recuerda en este navegador, aparte en cada deporte y pestaña, por el nombre de la sección.
// «Estadísticas» llega plegada, menos el resumen: cada título ya dice cuántos se esperan
const secs = new Map((() => { try { return Object.entries(JSON.parse(store.get("lj_secs") || "{}")); } catch { return []; } })());
const isShut = (k) => !!(secs.get(`${S.view}|${k}`) ?? (/Estadísticas$/.test(S.view) && k !== "Resumen"));
function sect(title, inner, action = "", key = title.split(/ [·(]/)[0]) {
  const off = isShut(key);
  return `<div class="mkt${off ? " off" : ""}"><div class="mkt-h"><button class="mkt-t" data-sec="${esc(key)}" aria-expanded="${!off}"><i class="chev">${ico("down")}</i><span>${title}</span></button>${action}</div><div class="mkt-b">${inner}</div></div>`;
}
function shutSecs(list, off) {
  for (const t of list) { t.closest(".mkt").classList.toggle("off", off); t.setAttribute("aria-expanded", !off); secs.set(`${S.view}|${t.dataset.sec}`, +off); }
  store.set("lj_secs", JSON.stringify(Object.fromEntries(secs)));
  secAll();
}
function secAll() {
  const b = $("#sec-all"), ts = $$("#d-body .mkt-t").filter((t) => t.dataset.sec !== "Resumen"), open = ts.some((t) => !isOff(t));
  if (!b) return;
  b.textContent = open ? "Plegar todas" : "Abrir todas";
  b.onclick = () => shutSecs(ts, open);
}
$("#detail").addEventListener("click", (x) => { const t = x.target.closest(".mkt-t"); if (t) shutSecs([t], !isOff(t)); });

function valueTab(body, e) {
  const picks = (e.raw.model?.picks || e.raw.picks || []);
  if (!picks.length) { body.innerHTML = `<div class="empty">Todavía no hay cuotas de referencia para este partido.</div>`; return; }
  body.innerHTML = `<div class="scroll"><table><tr><th>Mercado</th><th>Pick</th><th class="r">Modelo</th><th class="r">Mercado</th><th class="r">Cuota ref.</th><th class="r">EV</th></tr>
    ${picks.map((p) => `<tr><td>${esc(p.market)}</td><td>${esc(p.pick)}</td><td class="r">${pct(p.prob)}</td><td class="r">${pct(p.mkt_prob)}</td><td class="r">${dec(p.odds)}${p.book ? `<span class="note"> ${esc(p.book)}</span>` : ""}</td><td class="r ${evCls(p.evf ?? p.ev)}">${evTxt(p.evf ?? p.ev)}</td></tr>`).join("")}</table></div>
    <p class="note">«EV» es lo que se ganaría de media con la cuota de referencia, con la misma mezcla de modelo y mercado del listado de Value. Lo normal es que sea negativo: es el margen de la casa. Para tu casa, mira la cuota «mín» en Mercados.</p>`;
}

// Desplaza una distribución para que en la línea del mercado dé la misma probabilidad que se muestra (escala probit)
const anchor = (over, line, p) => {
  const q = line == null ? null : over(line);
  if (p == null || !(q > 0 && q < 1)) return over;
  const d = ninv(p) - ninv(q);
  return (L) => { const x = over(L); return x > 0 && x < 1 ? ncdf(ninv(x) + d) : x; };
};
// --- NBA
function nbaMarkets(body, e) {
  const g = e.raw, m = g.model, mk = g.mkt || {}, f = m.final || {}, h1 = f.h1 || m.h1, tot = f.total ?? m.total, mar = f.margin ?? m.margin;
  const H = g.home, A = g.away, lead = (d) => (d > 0 ? `${esc(H)} +${d}` : `${esc(A)} +${-d}`);
  const ph = f.p_home ?? m.p_home, pc = f.p_home_cover ?? m.p_home_cover, po = f.p_over_mkt ?? m.p_over_mkt;
  const wn = Math.round((S.data.picks?.params?.sport_weights?.NBA ?? 0.2) * 100);
  let html = minNote(f.p_home != null ? `${wn}% modelo + ${100 - wn}% mercado sin margen` : "solo modelo");
  html += block("Ganador", odd(`Gana ${H}`, ph, "", "", "n:mlh") + odd(`Gana ${A}`, 1 - ph, "", "", "n:mla"));
  if (mk.home_line != null) html += block("Hándicap", odd(`${H} ${mk.home_line > 0 ? "+" : ""}${mk.home_line}`, pc, "", "", "n:sph") + odd(`${A} ${-mk.home_line > 0 ? "+" : ""}${-mk.home_line}`, 1 - pc, "", "", "n:spa"),
    `<a data-calc="margin">Otra línea</a>`);
  if (mk.total) html += block(`Total de puntos · proyección ${tot}`, odd(`Más de ${mk.total}`, po, "", "", "n:ov") + odd(`Menos de ${mk.total}`, 1 - po, "", "", "n:un"), `<a data-calc="total">Otra línea</a>`);
  else html += block(`Total de puntos · proyección ${tot}`, `<div class="odd clickable" data-calc="total"><span class="k">Calcular una línea</span><span class="v">›</span></div>`);
  if (h1) html += block(`Primera mitad${f.h1 ? "" : " (solo modelo)"} · ${esc(H)} ${h1.pts_home} – ${h1.pts_away} ${esc(A)}`,
    odd(`Gana ${H}`, h1.p_home) + odd("Empate", h1.p_tie) + odd(`Gana ${A}`, h1.p_away), `<a data-calc="h1">Total 1ª mitad</a>`);
  const info = [];
  if (m.injuries) ["home", "away"].forEach((k) => m.injuries[k].forEach((x) => info.push(`${k === "home" ? H : A}: ${x.player} (${/doubt/i.test(x.status) ? "muy en duda" : "baja"}) −${x.pts} pts`)));
  if (m.b2b_home) info.push(`${H} juega back-to-back`);
  if (m.b2b_away) info.push(`${A} juega back-to-back`);
  html += sect("Contexto", `<div class="kv"><span>Diferencia proyectada</span><span class="num">${lead(mar)}</span></div>
    ${f.margin != null ? `<div class="kv"><span>Lo que diría solo el modelo</span><span class="num">${lead(m.margin)} · total ${m.total}</span></div>` : ""}
    <div class="kv"><span>Desviación típica (diferencia / total)</span><span class="num">±${m.sd_margin} / ±${m.sd_total}</span></div>
    ${info.map((x) => `<div class="kv"><span>${x.includes("back-to-back") ? "Cansancio" : "Baja"}</span><span class="warn">${esc(x)}</span></div>`).join("")}
    ${mk.book ? `<div class="kv"><span>Cuota de referencia</span><span>${esc(mk.book)}</span></div>` : ""}`);
  body.innerHTML = html;
  $$("[data-calc]", body).forEach((c) => (c.onclick = () => {
    const t = c.dataset.calc;
    if (t === "margin") lineCalc({ title: `Hándicap ${H}`, sub: "Línea del local, por ejemplo −4.5. «Más de» significa que el local cubre.", line: mk.home_line ?? 0, over: anchor((L) => 1 - normCdf(-L, mar, m.sd_margin), mk.home_line, pc) });
    if (t === "total") lineCalc({ title: "Total de puntos", line: mk.total ?? Math.round(tot) + 0.5, over: anchor((L) => 1 - normCdf(L, tot, m.sd_total), mk.total, po) });
    if (t === "h1") lineCalc({ title: "Total de la primera mitad", line: Math.round(h1.total) + 0.5, over: (L) => 1 - normCdf(L, h1.total, h1.sd_total) });
  }));
}

// --- NFL, NHL, MLB
function usMarkets(body, e) {
  const g = e.raw, m = g.model, mk = g.mkt || {}, f = m.final || {}, d = S.data[e.sport];
  const H = g.home, A = g.away, u = esc(d.unit);
  const ph = f.p_home ?? m.p_home, pc = f.p_home_cover ?? m.p_home_cover, po = f.p_over_mkt ?? m.p_over_mkt;
  const w = Math.round((S.data.picks?.params?.sport_weights?.[d.label] ?? 0.2) * 100);
  const sg = (x) => (x > 0 ? "+" : "") + x, lead = (x) => (x > 0 ? `${esc(H)} +${x}` : `${esc(A)} +${-x}`);
  const disc = m.kind !== "normal";
  const sum = (obj, pred) => Object.entries(obj).reduce((a, [k, v]) => a + (pred(+k) ? v : 0), 0);
  const coverF = anchor(disc ? (L) => sum(m.dist.margin, (k) => k + L > 0) : (L) => 1 - normCdf(-L, m.margin, m.sd_margin), mk.home_line, pc);
  const overF = anchor(disc ? (L) => sum(m.dist.total, (k) => k > L) : (L) => 1 - normCdf(L, m.total, m.sd_total), mk.total, po);
  let html = minNote(f.p_home != null ? `${w}% modelo + ${100 - w}% mercado sin margen` : "solo modelo");
  html += block(`Ganador${{ nhl: " (incluye prórroga)", mlb: " (incluye entradas extra)" }[e.sport] || ""}`, odd(`Gana ${H}`, ph, "", "", "n:mlh") + odd(`Gana ${A}`, 1 - ph, "", "", "n:mla"));
  const hl = e.sport === "nhl" ? "Puck line" : e.sport === "mlb" ? "Run line" : "Hándicap";
  if (mk.home_line != null) html += block(hl, odd(`${H} ${sg(mk.home_line)}`, pc, "", "", "n:sph") + odd(`${A} ${sg(-mk.home_line)}`, 1 - pc, "", "", "n:spa"), `<a data-calc="margin">Otra línea</a>`);
  const tl = `Total de ${u} · proyección ${f.total ?? m.total}`;
  if (mk.total) html += block(tl, odd(`Más de ${mk.total}`, po, "", "", "n:ov") + odd(`Menos de ${mk.total}`, 1 - po, "", "", "n:un"), `<a data-calc="total">Otra línea</a>`);
  else html += block(tl, `<div class="odd clickable" data-calc="total"><span class="k">Calcular una línea</span><span class="v">›</span></div>`);
  if (m.reg) {
    const r = m.reg;
    html += block("Tiempo reglamentario (60 min, sin prórroga) · solo modelo", odd(`1 · ${H}`, r["1"]) + odd("X · Empate", r.X) + odd(`2 · ${A}`, r["2"]) +
      Object.entries(r.over).map(([L, p]) => odd(`Más de ${L}`, p) + odd(`Menos de ${L}`, 1 - p)).join(""));
  }
  if (disc) {
    const lines = e.sport === "nhl" ? [4.5, 5.5, 6.5, 7.5] : [6.5, 7.5, 8.5, 9.5, 10.5];
    html += block(`Totales alternativos (forma del modelo${mk.total ? ", centrada en la línea del mercado" : ""})`, lines.filter((L) => L !== mk.total).map((L) => odd(`Más de ${L}`, overF(L)) + odd(`Menos de ${L}`, 1 - overF(L))).join(""));
  }
  html += sect("Contexto", `<div class="kv"><span>Marcador proyectado</span><span class="num">${esc(H)} ${f.pts_home ?? m.pts_home} – ${f.pts_away ?? m.pts_away} ${esc(A)}</span></div>
    <div class="kv"><span>Diferencia proyectada</span><span class="num">${lead(f.margin ?? m.margin)}</span></div>
    ${f.margin != null ? `<div class="kv"><span>Lo que diría solo el modelo</span><span class="num">${lead(m.margin)} · total ${m.total}</span></div>` : ""}
    ${starterRows(m, H, A)}
    ${m.context?.park ? `<div class="kv"><span>Estadio de ${esc(H)}</span><span class="num">${m.context.park > 1 ? "+" : ""}${Math.round((m.context.park - 1) * 100)}% carreras vs liga (se aplica la mitad)</span></div>` : ""}
    ${m.context?.b2b ? `<div class="kv"><span>Jugó anoche</span><span class="warn">${[m.context.b2b[0] ? H : "", m.context.b2b[1] ? A : ""].filter(Boolean).map(esc).join(" y ")} (−4.5% goles a favor, +4.5% en contra)</span></div>` : ""}
    ${m.p_tie_reg != null ? `<div class="kv"><span>Empate al final del tiempo regular</span><span class="num">${pct(m.p_tie_reg)}</span></div>` : ""}
    ${mk.book ? `<div class="kv"><span>Cuota de referencia</span><span>${esc(mk.book)}</span></div>` : ""}`);
  if (e.sport === "nhl") html += `<p class="note"><b>Ojo:</b> muchas casas (las europeas y varias de Ecuador) liquidan el hockey en tiempo reglamentario: ahí existe el empate y el total no cuenta la prórroga. Revisa las reglas del mercado en tu casa y compara con el bloque «Tiempo reglamentario».</p>`;
  if (e.sport === "mlb") html += `<p class="note">El lanzador abridor es lo que más mueve estas líneas. El modelo lo tiene en cuenta cuando está anunciado; si cambia, la probabilidad deja de valer. La cifra final se apoya casi toda en el mercado.</p>`;
  if (e.sport === "nfl") html += `<p class="note">NFL: pocos partidos por equipo, así que el modelo es ruidoso y, de las lesiones, solo tiene en cuenta al quarterback titular. Si el mercado se aleja mucho, confía en el mercado.</p>`;
  body.innerHTML = html;
  $$("[data-calc]", body).forEach((c) => (c.onclick = () => {
    if (c.dataset.calc === "margin") lineCalc({ title: `${hl} ${H}`, sub: "Línea del local, por ejemplo −1.5. «Más de» significa que el local cubre.", line: mk.home_line ?? -1.5, over: coverF });
    else lineCalc({ title: `Total de ${u}`, line: mk.total ?? Math.round(m.total) + 0.5, over: overF });
  }));
}

function starterRows(m, H, A) {
  const st = m.starters;
  if (!st) return "";
  const lab = st.qb ? "QB" : S.sel?.startsWith("mlb") ? "Abridor" : "Portero", sport = { QB: "nfl", Abridor: "mlb", Portero: "nhl" }[lab];
  const row = (k, x, cls, txt) => `<div class="kv st"><span>${lab} ${esc(k === "home" ? H : A)}</span><span class="${cls}">${face(headshot(sport, x.id), x.name)}<span>${esc(x.name)}${txt}</span></span></div>`;
  if (st.qb) return ["home", "away"].map((k) => {
    const x = st.qb[k];
    return x ? row(k, x, x.pts <= -0.5 ? "warn" : "", `${x.status ? " (en duda)" : ""}${x.instead ? `, en vez de ${esc(x.instead)}` : ""}${x.pts < 0 ? ` · −${-x.pts} pts` : ""}`) : "";
  }).join("");
  return ["home", "away"].map((k) => {
    const x = st[k];
    if (!x) return "";
    return row(k, x, "", x.new ? " · sin historial" : ` · nivel ${x.rating < 1 ? "mejor" : "peor"} que la media (${x.rating}) · ajuste ×${x.factor}`);
  }).join("");
}

// --- Tenis
// Condición de cada pata sobre el resultado en sets (a sets del jugador 1, b del jugador 2)
function tenPred(key) {
  const k = key.slice(2);
  if (k === "w1") return (a, b) => a > b;
  if (k === "w2") return (a, b) => b > a;
  if (k.startsWith("cs:")) { const [x, y] = k.slice(3).split("-").map(Number); return (a, b) => a === x && b === y; }
  if (k[0] === "o") { const L = +k.slice(1); return (a, b) => a + b > L; }
  if (k[0] === "u") { const L = +k.slice(1); return (a, b) => a + b < L; }
  if (k.startsWith("h1:")) { const L = +k.slice(3); return (a, b) => a - b + L > 0; }
  if (k.startsWith("h2:")) { const L = +k.slice(3); return (a, b) => b - a + L > 0; }
  return null;
}
function tenJoint(scores, keys) {
  const preds = keys.map(tenPred);
  if (preds.some((p) => !p)) return null;
  return Object.entries(scores).reduce((acc, [s, v]) => { const [a, b] = s.split("-").map(Number); return acc + (preds.every((p) => p(a, b)) ? v : 0); }, 0);
}
function tenMarkets(body, e) {
  const m = e.raw, f = m.final || m.model, P1 = m.p1, P2 = m.p2, sc = f.scores;
  const bo = m.best_of, half = bo === 5 ? [3.5, 4.5] : [2.5];
  const pr = (keys) => tenJoint(sc, keys);
  let html = minNote(f.src || "modelo");
  html += block(`Ganador · al mejor de ${bo} sets`, odd(P1, f.p1, "", "", "t:w1") + odd(P2, f.p2, "", "", "t:w2"));
  html += block("Resultado exacto en sets", Object.keys(sc).map((s) => odd(`${s.split("-")[0] > s.split("-")[1] ? P1 : P2} ${s}`, sc[s], "", "", "t:cs:" + s)).join(""));
  html += block("Total de sets", half.map((L) => odd(`Más de ${L}`, pr(["t:o" + L]), "", "", "t:o" + L) + odd(`Menos de ${L}`, pr(["t:u" + L]), "", "", "t:u" + L)).join(""));
  const hs = bo === 5 ? [-1.5, 1.5, -2.5, 2.5] : [-1.5, 1.5];
  html += block("Hándicap de sets", hs.map((L) => odd(`${P1} ${L > 0 ? "+" : ""}${L}`, pr(["t:h1:" + L]), "", "", "t:h1:" + L)).join("") +
    hs.map((L) => odd(`${P2} ${L > 0 ? "+" : ""}${L}`, pr(["t:h2:" + L]), "", "", "t:h2:" + L)).join(""));
  const mk = m.mkt || {};
  html += sect("Contexto", `<div class="kv"><span>Ronda</span><span>${esc(m.round || "—")}</span></div>
    <div class="kv"><span>Rating Elo (general)</span><span class="num">${m.elo[0]} – ${m.elo[1]}</span></div>
    <div class="kv"><span>Partidos en la base</span><span class="num">${m.matches[0]} – ${m.matches[1]}</span></div>
    ${m.fatigue_sets ? `<div class="kv"><span>Sets jugados en las últimas 72 h</span><span class="num">${m.fatigue_sets[0]} – ${m.fatigue_sets[1]}</span></div>` : ""}
    <div class="kv"><span>Probabilidad de ganar cada set (${esc(P1)})</span><span class="num">${pct(f.p_set)}</span></div>
    ${mk.best ? `<div class="kv"><span>Mejor cuota entre casas</span><span class="num">${mk.best[0]} ${esc(mk.books[0])} / ${mk.best[1]} ${esc(mk.books[1])}</span></div>` : ""}
    ${m.low_data ? `<div class="kv"><span>Aviso</span><span class="warn">Pocos partidos de uno de los jugadores: Elo poco fiable</span></div>` : ""}
    <p class="note">Sets: se supone la misma probabilidad de ganar cada set, sacada de la probabilidad del partido.</p>`);
  if (m.serve) {
    const [a, b] = m.serve, SN = { hard: "pista dura", clay: "arcilla", grass: "césped", all: "todas las superficies" };
    const rows = [["Primer saque adentro", "first_in", 1], ["Puntos ganados con el 1.er saque", "first_won", 1], ["Puntos ganados con el 2.º saque", "second_won", 1],
      ["Puntos ganados con el saque", "serve_won", 1], ["Aces por partido", "aces_pm", 0], ["Dobles faltas por partido", "df_pm", 0, true],
      ["Break points salvados", "bp_saved", 1], ["Break points convertidos (resto)", "bp_conv", 1]];
    html += sect(`Saque y resto 2026${a?.surface ? " · " + SN[a.surface] : ""}`, `<div class="cmp-head"><span>${esc(P1)}</span><span>${esc(P2)}</span></div>
      ${rows.map(([lab, k, isPct, lowGood]) => cmpRow(lab, a?.[k], b?.[k], isPct, lowGood)).join("")}
      <p class="note">Datos de la temporada 2026 (DataSportsAPI, solo los 45 mejores de cada circuito). Es contexto: no cambia la probabilidad, porque con una sola temporada agregada no se puede validar con backtest.</p>`);
  }
  body.innerHTML = html;
}

const PROPS_NOTE = {
  nfl: " Salen los que estuvieron en el último partido de su equipo y no están de baja; de los quarterbacks, solo el que va a jugar. «Anota TD»: mira la columna «Proy.» (TD esperados) y toca el jugador; la línea 0.5 es «anota en cualquier momento». Revisa el parte de lesiones antes del partido. «—» en L85 o L75: ni la línea más baja llega, porque ese jugador se queda en blanco demasiadas veces.",
  nhl: " De los porteros sale el que ESPN espera de titular; se confirma poco antes del partido. Revisa las líneas de tu casa: muchos props de hockey se liquidan incluyendo la prórroga.",
};
const doubt = (s) => (s ? ` <span class="badge warn"${s === "si es titular" ? ">" + s : ` title="Parte de lesiones: ${esc(s)}">en duda`}</span>` : "");
const LINE = { G: "Por", P: "Por", D: "Def", M: "Med", F: "Del" };
const who = (p, name, u, pos) => `<span class="who" title="${esc(p.side)}">${face(u, name, { crest: logo(p.lg, p.side) })}<span>${esc(name)}${pos ? ` <span class="note">${esc(LINE[pos] || pos)}</span>` : ""}</span></span>`;
// lo elegido en «Jugadores» (estadística, equipo y orden) se mantiene mientras miras el mismo partido
function plPick(e, stats) {
  if (S.pl?.id !== e.id) S.pl = { id: e.id, side: "", by: "mean", up: false };
  if (!stats.includes(S.pl.stat)) S.pl.stat = stats[0];
  return S.pl;
}
const plTabs = (e, stats, labels) => `<div class="seg pl-seg" role="group" aria-label="Equipo">${[["", "Ambos"], ["home", e.home, e.homeLogo], ["away", e.away, e.awayLogo]].map(([k, n, u]) => `<button data-side="${k}" class="${k === S.pl.side ? "on" : ""}" aria-pressed="${k === S.pl.side}" title="${esc(k ? `Solo ${n}` : "Los dos equipos")}">${k ? logo(u, n) : ""}<span>${esc(n)}</span></button>`).join("")}</div>
    <div class="chips">${stats.map((s) => `<button data-s="${s}" class="${s === S.pl.stat ? "on" : ""}" aria-pressed="${s === S.pl.stat}">${esc(labels[s])}</button>`).join("")}</div>`;
// Como en Excel: tocar el título de una columna [clave, título, valor] ordena por ella, primero de mayor a menor (los nombres, de la A a la Z);
// otro toque la invierte. Los que no tienen dato van siempre al final, y los empates, por la proyección
const PL_TOP = 10, PL_HOW = "Toca el título de una columna para ordenar por ella; otro toque la invierte.";
const avg = (l) => (l?.length ? l.reduce((a, b) => a + b, 0) / l.length : null);
function plSort(rows, cols, { by, up } = S.pl) {
  const of = (cols.find((c) => c[0] === by) || cols[2])[2], no = (v) => v == null || v !== v;
  return rows.map((r) => [of(r), r]).sort(([x], [y]) => no(x) - no(y) || (no(x) ? 0 : (typeof x === "string" ? x.localeCompare(y, "es") : x - y) * (up ? 1 : -1))).map((r) => r[1]);
}
const plHead = (cols) => `<tr>${cols.map(([k, t], i) => { const on = k === S.pl.by;
  return `<th${i && i < cols.length - 1 ? ' class="r"' : ""}${on ? ` aria-sort="${S.pl.up ? "ascending" : "descending"}"` : ""}><button data-by="${k}" title="Ordenar por esta columna">${ico(on && S.pl.up ? "rise" : "drop")}${t}</button></th>`; }).join("")}</tr>`;
const plLong = (rows) => rows.length > PL_TOP + 2; // con uno o dos de más no compensa esconderlos
const plCut = (rows) => (plLong(rows) && !S.plAll ? rows.slice(0, PL_TOP) : rows);
const plMore = (rows) => (plLong(rows) ? `<button class="btn-sm pl-more">${S.plAll ? `Ver solo los ${PL_TOP} primeros` : `Ver los otros ${rows.length - PL_TOP}`}</button>` : "");
function bindPl(body, draw) {
  const again = (sel) => { // la tabla se rehace sin moverse de lado
    const x = $(".pl", body)?.scrollLeft; draw(); if (x) $(".pl", body)?.scrollTo(x, 0);
    $(sel, body)?.focus({ preventScroll: true });
  };
  const set = (k, v, sel) => { S.pl[k] = v; again(sel); };
  $$(".pl th button", body).forEach((b) => (b.onclick = () => { const k = b.dataset.by; S.pl.up = k === S.pl.by ? !S.pl.up : k === "name"; set("by", k, `.pl [data-by="${k}"]`); }));
  const more = $(".pl-more", body);
  if (more) more.onclick = () => { S.plAll = !S.plAll; again(".pl-more"); $(".pl-more", body)?.scrollIntoView({ block: "nearest" }); };
  $$(".pl-seg button", body).forEach((b) => (b.onclick = () => set("side", b.dataset.side, `.pl-seg [data-side="${b.dataset.side}"]`)));
  $$(".chips button", body).forEach((b) => (b.onclick = () => set("stat", b.dataset.s, `.chips [data-s="${b.dataset.s}"]`)));
}
const NBA_STATS = ["pts", "reb", "ast", "fg3m", "pra", "pr", "pa", "ra", "stl", "blk"];
function nbaPlayers(body, e) {
  const g = e.raw, labels = S.data[e.sport].stat_labels;
  const all = [...g.players.home.map((p) => ({ ...p, k: "home", side: g.home, lg: e.homeLogo })), ...g.players.away.map((p) => ({ ...p, k: "away", side: g.away, lg: e.awayLogo }))];
  const list = e.sport === "nba" ? NBA_STATS : Object.keys(labels).filter((s) => all.some((p) => p.stats[s]));
  if (!list.length) { body.innerHTML = `<div class="empty">Sin jugadores proyectados para este partido.</div>`; return; }
  const { stat, side } = plPick(e, list), both = all.filter((p) => p.stats[stat]).sort((a, b) => b.stats[stat].mean - a.stats[stat].mean);
  const nfl = e.sport === "nfl", of = (k) => (p) => p.stats[stat][k], cols = [["name", "Jugador", (p) => p.player], ["min", nfl ? "PJ" : "Min", (p) => (nfl ? p.games : p.min)], ["mean", "Proy.", of("mean")],
    ["l85", "L85", of("l85")], ["l75", "L75", of("l75")], ["l50", "Mediana", of("l50")], ["last", "Últimos 10", (p) => avg(p.stats[stat].l10)]];
  const rows = plSort(both.filter((p) => !side || p.k === side), cols), dp = both[0]?.stats[stat].mean >= 10 ? 1 : 2, tabs = plTabs(e, list, labels), draw = () => nbaPlayers(body, e);
  if (!rows.length) { body.innerHTML = `${tabs}<div class="empty">Sin proyección de «${esc(labels[stat])}» para ${esc(side ? e[side] : "este partido")}.</div>`; bindPl(body, draw); return; }
  body.innerHTML = `${tabs}
    <div class="scroll pl"><table>${plHead(cols)}
    ${plCut(rows).map((p, i) => { const st = p.stats[stat], ref = st.l75 ?? st.l50 ?? 0.5;
      return `<tr class="click${p.player === S.pl.who ? " sel" : ""}" data-i="${i}"><td>${who(p, p.player, headshot(e.sport, p.player_id))}${p.starter ? ' <span class="note">titular previsto</span>' : ""}${doubt(p.status)}</td>
      <td class="r">${nfl ? p.games : p.min == null ? "—" : Math.round(p.min)}</td><td class="r"><b>${st.mean.toFixed(dp)}</b></td><td class="r">${st.l85 ?? "—"}</td><td class="r">${st.l75 ?? "—"}</td><td class="r">${st.l50 ?? "—"}</td>
      <td class="l10">${st.l10.map((v) => `<span class="${v > ref ? "hit" : ""}">${v}</span>`).join("")}</td></tr>`; }).join("")}</table></div>${plMore(rows)}
    <p class="note">${PL_HOW} «Últimos 10» se ordena por su promedio.</p><p class="note">L85 y L75 son las líneas más altas que supera con 85% y 75% de probabilidad. En verde, los partidos en que superó L75. Toca un jugador para probar la línea y la cuota de tu casa.${e.sport === "nba" ? "" : PROPS_NOTE[e.sport]}</p>`;
  bindPl(body, draw);
  $$("tr.click", body).forEach((tr) => (tr.onclick = () => {
    const p = rows[+tr.dataset.i], st = p.stats[stat];
    lineCalc({ title: `${p.player} · ${labels[stat]}`, pic: face(headshot(e.sport, p.player_id), p.player, { big: true, crest: logo(p.lg, p.side) }), sub: `Contra ${p.opp} · ${p.min != null && e.sport !== "nfl" ? p.min + " min · " : ""}media ${st.mean}`, line: st.l50 ?? 0.5, l10: st.l10,
      over: (L) => nbOver(st.mean, st.disp, L, st.z, st.half) });
  }));
}

// --- Fútbol
function futMarkets(body, e) {
  const x = e.raw, g = x.goals_final || x.goals, H = x.home, A = x.away;
  let html = minNote(x.goals_final ? `${x.fair_src} (goles que implica el mercado: ${x.xg_market.join(" – ")})` : (x.goals?.calibrated ? "solo modelo, sin cuotas de referencia; goles acercados a la media de la competencia según el backtest, y también el resultado si un equipo tiene menos de 8 partidos" : "solo modelo, porque este partido no trae cuotas del mercado con que compararla"));
  html += block("Resultado final", odd("1 · " + H, g["1"], "", "", "g:1") + odd("X · Empate", g.X, "", "", "g:X") + odd("2 · " + A, g["2"], "", "", "g:2"));
  html += block("Doble oportunidad", odd("1X", g["1X"], "", "", "g:1X") + odd("X2", g.X2, "", "", "g:X2") + odd("12", g["12"], "", "", "g:12"));
  html += block("Marca", odd(`Marca ${H}`, g.home_scores, "", "", "g:hs") + odd(`Marca ${A} (fuera)`, g.away_scores, "", "", "g:as") + odd("Ambos marcan", g.btts, "", "", "g:btts") + odd("No marcan ambos", 1 - g.btts, "", "", "g:nbtts") + odd(`${H} 2+ goles`, g.home_o15, "", "", "g:h2") + odd(`${A} 2+ goles`, g.away_o15, "", "", "g:a2"));
  html += block("Goles totales", ["0.5", "1.5", "2.5", "3.5", "4.5"].map((l) => odd(`Más de ${l}`, g["o" + l], "", "", "g:o" + l) + odd(`Menos de ${l}`, 1 - g["o" + l], "", "", "g:u" + l)).join(""));
  html += block(`Hándicap asiático · ${esc(H)}`, Object.entries(g.ah_home).map(([k, v]) => odd(`${H} ${k}`, v.win, v.push ? `<small>dev. ${pct(v.push, 0)}</small>` : "", "", "", v.push)).join(""));
  html += block("Marcadores más probables", g.top_scores.map((s) => odd(s.s, s.p, "", "", "g:cs:" + s.s)).join(""));
  if (x.mkt?.p) html += `<p class="note">Mercado sin margen (${esc(x.mkt.ref)}): ${x.mkt.p.map((p) => pct(p, 0)).join(" / ")}</p>`;
  body.innerHTML = html;
}

function futStats(body, e) {
  const x = e.raw, H = x.home, A = x.away;
  const keys = Object.keys(x.stats);
  if (!keys.length) { body.innerHTML = `<div class="empty">Esta liga no publica córners, tarjetas ni tiros en la fuente gratuita. Los mercados de goles sí están en la pestaña Mercados.</div>`; return; }
  const summary = sect("Lo que se espera del partido", `<div class="cmp-head"><span>${esc(H)}</span><span>${esc(A)}</span></div>
    ${x.xg_home != null ? cmpRow("Goles esperados", ...e.proj.map(Number), false, false, 2) : ""}
    ${keys.map((k) => cmpRow(x.stats[k].label, x.stats[k].home_mean, x.stats[k].away_mean, false, /tarjeta|falta/i.test(x.stats[k].label))).join("")}`, "", "Resumen");
  body.innerHTML = minNote("modelo calibrado con backtest (no hay mercado de referencia)") + summary + keys.map((k) => {
    const s = x.stats[k];
    const u = s.label.toLowerCase(), name = (who, t) => (who === "Total" ? `${t} ${u}` : `${who}: ${t.toLowerCase()} ${u}`);
    const rows = (obj, who) => Object.entries(obj).map(([l, p]) => odd(name(who, `Más de ${l}`), p, "", "", `s:${k}:${who}:o${l}`) + odd(name(who, `Menos de ${l}`), 1 - p, "", "", `s:${k}:${who}:u${l}`)).join("");
    return sect(`${esc(s.label)} · se esperan ${s.total_mean.toFixed(1)}`, `${s.verif === false || s.ref_factor ? `<p class="note mkt-n">${[s.ref_factor && `Árbitro ×${s.ref_factor}.`, s.verif === false && "En esta liga no siempre se publica el dato final: puede que no se liquide sola."].filter(Boolean).join(" ")}</p>` : ""}
      <div class="odds">${ODDS_H}${rows(s.total, "Total")}${rows(s.home, H)}${rows(s.away, A)}</div>`, `<a data-k="${k}">Otra línea</a>`);
  }).join("");
  $$("[data-k]", body).forEach((c) => (c.onclick = () => {
    const s = x.stats[c.dataset.k];
    openModal(`<h3>${esc(s.label)}</h3><div class="chips" style="margin-top:12px"><button data-w="total" class="on">Total</button><button data-w="home">${esc(H)}</button><button data-w="away">${esc(A)}</button></div><div id="mm"></div>`, (el) => {
      const go = (w) => lineForm($("#mm", el), { line: Math.floor(s[w + "_mean"]) + 0.5, sub: `Media esperada ${s[w + "_mean"]}`, over: (L) => nbOver(s[w + "_mean"], s[w + "_disp"], L) });
      $$("[data-w]", el).forEach((b) => (b.onclick = () => { $$("[data-w]", el).forEach((y) => y.classList.toggle("on", y === b)); go(b.dataset.w); }));
      go("total");
    });
  }));
}

// ---------- últimos partidos y enfrentamientos ----------
// form.json se pide al abrir la pestaña: t son los equipos [nombre, escudo], c las competiciones y m los partidos, con los últimos
// de cada uno (h y a), los que jugaron entre ellos (v) y desde cuándo hay datos (s). Las filas las explica src/form.py
const formTab = (body, e) => lazyTab(body, e, "form", "Cargando resultados…", paintForm);
// pestaña con datos propios: se piden la primera vez que se abre
async function lazyTab(body, e, name, wait, paint) {
  const box = document.createElement("div");
  box.innerHTML = `<div class="empty">${wait}</div>`;
  body.replaceChildren(box);
  const f = await (LAZY[name] ??= load(name));
  if (!f) delete LAZY[name]; // se vuelve a intentar la próxima vez que se abra
  if (box.isConnected) attempt(() => paint(box, e, f), box);
}
const LAZY = {};
// en form.json y tables.json, de los escudos de ESPN solo va el número
const crestUrl = (id) => (/^\d+$/.test(id) ? `https://a.espncdn.com/i/teamlogos/soccer/500/${id}.png` : /^https:/.test(id) ? id : "");
function paintForm(box, e, f) {
  const m = f?.m?.[e.key], ten = e.sport === "tenis", num = Number.isFinite, at = (d) => Date.parse(`${d}T12:00:00Z`);
  const rows = (l) => (Array.isArray(l) ? l : []).filter((r) => Array.isArray(r) && at(r[0]) && (ten ? typeof r[4] === "string" : num(r[4]) && num(r[5])));
  const H = rows(m?.h), A = rows(m?.a), V = rows(m?.v), n = Math.max(H.length, A.length);
  if (!n && !V.length) {
    box.innerHTML = `<div class="empty">${!f ? "No se pudieron cargar los resultados. Toca otra vez «Últimos 5» para volver a intentarlo." : `Todavía no hay resultados guardados de estos ${ten ? "jugadores" : "equipos"}.`}</div>`;
    return;
  }
  const date = (d, o) => fmt(at(d), { day: "numeric", month: "short", ...o }), sub = (t, tip = "") => (t ? `<small${tip && ` title="${tip}"`}>${esc(t)}</small>` : "");
  const word = (x) => (typeof x === "string" ? x : ""), comp = (r) => { const c = word(f.c?.[r[1]]); return c === e.comp ? "" : c; };
  const extra = (r) => (r[6] === 1 ? sub("prórr.", "Hubo prórroga") : r[6] === 2 ? sub("pen.", "Se decidió en los penales") : "");
  const letter = (k) => `<td class="l10"><span class="${{ G: "hit", E: "eq" }[k] || ""}">${k}</span></td>`;
  const game = (r) => {
    const t = f.t?.[r[3]], name = word(t?.[0]) || "?", url = crestUrl(word(t?.[1]));
    const day = `<td class="fd">${date(r[0])}${sub(Date.parse(e.when) - at(r[0]) > 300 * 864e5 ? r[0].slice(0, 4) : "")}</td>`;
    const who = `<td><div>${ten ? "" : logo(url, name)}<span title="${esc(name)}">${esc(name)}${sub(comp(r))}</span></div></td>`;
    return ten ? `<tr>${day}${who}<td class="fs">${esc(r[4])}</td>${letter(r[2] ? "G" : "P")}</tr>`
      : `<tr>${day}<td class="fl ${r[2] ? "h" : "a"}">${r[2] ? "L" : "V"}</td>${who}<td class="fs num">${r[4]}–${r[5]}${extra(r)}</td>${letter(r[4] > r[5] ? "G" : r[4] < r[5] ? "P" : "E")}</tr>`;
  };
  const team = (name, url, l, key) => sect(`<span class="who">${logo(url, name)}${esc(name)}</span>`, l.length ? `<table class="f5${ten ? " ten" : e.sport === "nba" ? " big" : ""}"><tbody>${l.map(game).join("")}</tbody></table>` : `<p class="note">Sin partidos guardados.</p>`, "", key);

  const rate = (lab, ok) => { const k = [H, A].map((l) => l.filter(ok).length); return cmpRow(lab, H.length ? k[0] / H.length : null, A.length ? k[1] / A.length : null, false, false, 1, [`${k[0]} de ${H.length}`, `${k[1]} de ${A.length}`]); };
  const mean = (lab, of, low) => {   // sin dato en al menos tres partidos no se enseña
    const v = [H, A].map((l) => { const x = l.map(of).filter(num); return x.length >= Math.min(3, l.length || 1) ? x.reduce((p, q) => p + q, 0) / x.length : null; });
    return v[0] == null && v[1] == null ? "" : cmpRow(lab, v[0], v[1], false, low);
  };
  const both = (i) => (r) => (num(r[i]) && num(r[i + 1]) ? r[i] + r[i + 1] : NaN), all = both(4);
  const unit = S.data[e.sport]?.unit || "puntos", Unit = unit[0].toUpperCase() + unit.slice(1), line = e.raw.mkt?.total;
  const sum = e.sport === "futbol" ? [rate("Ganó", (r) => r[4] > r[5]), rate("Marcó", (r) => r[4] > 0), rate("Más de 1.5 goles", (r) => all(r) > 1.5), rate("Más de 2.5 goles", (r) => all(r) > 2.5),
    rate("Ambos marcan", (r) => r[4] > 0 && r[5] > 0), mean("Goles a favor", (r) => r[4]), mean("Goles en contra", (r) => r[5], true), mean("Córners en el partido", both(7)), mean("Tarjetas en el partido", both(9))]
    : ten ? [rate("Ganó", (r) => r[2]), rate("Ganó sin perder un set", (r) => r[2] && !r[4].split(" ").some((s) => { const [x, y] = s.split("-").map(Number); return x < y; }))]
    : [rate("Ganó", (r) => r[4] > r[5]), mean(`${Unit} a favor`, (r) => r[4]), mean(`${Unit} en contra`, (r) => r[5], true), mean(`Total de ${unit}`, all), num(line) ? rate(`Más de ${line} (la línea de hoy)`, (r) => all(r) > line) : ""];

  const won = V.filter((r) => (ten ? r[2] : r[4] > r[5])).length, eq = ten ? 0 : V.filter((r) => r[4] === r[5]).length, lost = V.length - won - eq;
  const ties = e.sport === "futbol" || (!ten && [...H, ...A, ...V].some((r) => r[4] === r[5])); // en los demás deportes casi no hay empates
  const met = (r) => {
    const day = `<td class="fd">${date(r[0], { year: "numeric" })}${ten ? "" : sub(comp(r))}</td>`;
    if (ten) return `<tr>${day}<td><div><span>Ganó ${esc(r[2] ? e.home : e.away)}${sub(comp(r))}</span></div></td><td class="fs">${esc(r[2] ? r[4] : r[4].replace(/(\d+)-(\d+)/g, "$2-$1"))}</td></tr>`;
    const t = [[e.home, e.homeLogo, r[4]], [e.away, e.awayLogo, r[5]]], [x, y] = r[2] ? t : t.reverse();
    return `<tr>${day}<td class="vh${x[2] > y[2] ? " w" : ""}"><div><span>${esc(x[0])}</span>${logo(x[1], x[0])}</div></td><td class="fs num">${x[2]}–${y[2]}${extra(r)}</td>
      <td class="${y[2] > x[2] ? "w" : ""}"><div>${logo(y[1], y[0])}<span>${esc(y[0])}</span></div></td></tr>`;
  };
  const since = at(`${m.s}-15`) ? `en los datos, que empiezan en ${fmt(at(`${m.s}-15`), { month: "long", year: "numeric" })}` : "guardados";
  box.innerHTML = `${n ? `<div class="f5s">${team(e.home, e.homeLogo, H, "Local")}${team(e.away, e.awayLogo, A, "Visitante")}</div>
    <p class="note f5-n">${ten ? "" : "L: en casa, V: fuera. "}G: ganó, ${ties ? "E: empató, " : ""}P: perdió. ${ten ? "Los sets empiezan por los suyos." : `El marcador empieza por ${unit === "goles" || e.sport === "futbol" ? "los goles" : unit === "carreras" ? "las carreras" : "los puntos"} del equipo.`}</p>
    ${sect(`En esos ${n === 1 ? "partidos" : `${n} partidos`}`, `<div class="cmp-head"><span>${esc(e.home)}</span><span>${esc(e.away)}</span></div>${sum.join("")}
      <p class="note">Cinco partidos son pocos: sirven de contexto. Los porcentajes de Mercados ya cuentan toda la temporada.</p>`, "", "Resumen")}` : ""}
    ${sect("Entre ellos", V.length ? `<div class="cmp-head vs-h"><span>${esc(e.home)} ganó ${won}</span>${ties ? `<span>${plural(eq, "empate", "empates")}</span>` : ""}<span>${esc(e.away)} ganó ${lost}</span></div>
      <div class="cmp-bar">${[[won, "h"], [eq, "d"], [lost, "a"]].map(([k, c]) => (k ? `<i class="${c}" style="width:${(k / V.length) * 100}%"></i>` : "")).join("")}</div>
      <table class="f5 vs5${ten ? " ten" : ""}"><tbody>${V.map(met).join("")}</tbody></table>` : `<p class="note">Sin enfrentamientos ${since}.</p>`)}`;
}

// ---------- tabla de posiciones ----------
// tables.json: las filas las explica src/standings.py. Cada columna: título, qué es, cómo se enseña y, si no es ese número, por qué se ordena
const signed = (v, d = 0) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(d)}`;
const TB_COL = {
  pj: ["PJ", "Partidos jugados"], g: ["G", "Ganados"], e: ["E", "Empatados"], p: ["P", "Perdidos"], pp: ["PP", "Perdidos en la prórroga o en los penales: dan 1 punto"],
  gf: ["Goles", "Goles a favor y en contra", (x) => `${x.gf}:${x.gc}`], dg: ["DG", "Diferencia de goles", (x) => signed(x.dg)], pts: ["Pts", "Puntos", (x) => `<b>${x.pts}</b>`],
  pct: ["%", "Porcentaje de partidos ganados", (x) => `<b>${pct(x.pct, 0)}</b>`], gb: ["Dist.", "Partidos de distancia con el mejor de la tabla", (x) => x.gb || "—"],
  run: ["Racha", "Partidos seguidos ganados (G) o perdidos (P)", (x) => esc(x.run || "—"), (x) => (+/\d+/.exec(x.run)?.[0] || 0) * (/^G/.test(x.run) ? 1 : /^P/.test(x.run) ? -1 : 0)],
  l10: ["Últ. 10", "Ganados y perdidos de los 10 últimos", (x) => esc(x.l10 || "—"), (x) => { const [g, p] = String(x.l10 || "").split("-"); return p == null ? null : g - p; }],
  dif: ["Dif.", "", (x) => signed(x.dif, x.avg ? 1 : 0)] };
const TB_COLS = { futbol: ["pj", "g", "e", "p", "gf", "dg", "pts"], nba: ["g", "p", "pct", "gb", "run", "l10", "dif"], nfl: ["g", "p", "e", "pct", "run", "dif"],
  nhl: ["pj", "g", "p", "pp", "pts", "run", "l10", "dif"], mlb: ["g", "p", "pct", "gb", "run", "l10", "dif"] };
const TB_WIDE = ["gf", "l10", "dif"], TB_MIN = 5; // columnas que no caben en el celular, y desde cuántos equipos escondidos compensa recortar la tabla
const TB_HOW = { nba: "«Dist.»: partidos de distancia con el mejor de la tabla. «Racha»: G3, tres ganados seguidos; P3, tres perdidos.", nfl: "«Racha»: G3, tres ganados seguidos; P3, tres perdidos.",
  nhl: "«PP»: perdidos en la prórroga o en los penales, que dan 1 punto. «Racha»: G3, tres ganados seguidos; P3, tres perdidos." };
TB_HOW.mlb = TB_HOW.nba;
const tableTab = (body, e) => lazyTab(body, e, "tables", "Cargando la tabla…", paintTables);
// los números de un equipo: en todos los partidos, solo en casa («h») o solo fuera («a»)
function tbNums(r, at, sport) {
  if (sport === "futbol") {
    const all = r.slice(4, 10), h = r.slice(10, 16), [pj, g, e, p, gf, gc] = !at ? all : at === "h" ? h : r.length > 16 ? r.slice(16) : all.map((n, i) => n - h[i]);
    return { pj, g, e, p, gf, gc, dg: gf - gc, pts: at ? 3 * g + e : r[3] };
  }
  const [g, p, e = 0] = at ? r[at === "h" ? 12 : 13] : r.slice(4, 7), pj = g + p + (e || 0), nhl = sport === "nhl";
  return { pj, g, p, e, pp: e, pct: pj ? (g + (e || 0) / 2) / pj : null, pts: nhl ? (at ? 2 * g + e : r[7]) : null, gb: r[8], run: r[9], l10: r[10], dif: r[11], avg: sport === "nba" };
}
function paintTables(box, e, f) {
  const fut = e.sport === "futbol", m = f?.m?.[e.key], mine = ["h", "a"].filter((s) => Array.isArray(f?.g?.[m?.[s]?.[0]]?.r?.[m[s][1]]));
  if (!mine.length) {
    box.innerHTML = `<div class="empty">${f ? "No hay tabla de posiciones para este partido." : "No se pudo cargar la tabla. Toca otra vez «Posiciones» para volver a intentarlo."}</div>`;
    return;
  }
  if (S.tb?.id !== e.id) S.tb = { id: e.id, by: "pos", up: true, at: "" };
  const list = [...new Set(mine.map((s) => m[s][0]))], split = list.every((i) => !fut || f.g[i].r.every((r) => r.length > 10));
  if (!split) S.tb.at = "";
  const { at, by, up } = S.tb, unit = S.data[e.sport]?.unit || "puntos";
  const table = (i, n) => {
    const t = f.g[i], who = Object.fromEntries(mine.filter((s) => m[s][0] === i).map((s) => [m[s][1], s]));
    const rows = t.r.map((r, j) => ({ i: j, name: String((fut && who[j] && (who[j] === "h" ? e.home : e.away)) || r[0]), logo: crestUrl(r[1]), z: at ? null : t.z[r[2]], st: fut ? 0 : r[3], who: who[j] || "", pos: j + 1, ...tbNums(r, at, e.sport) }));
    if (at) rows.sort((x, y) => (fut || e.sport === "nhl" ? y.pts - x.pts : y.pct - x.pct) || (y.dg || 0) - (x.dg || 0) || (y.gf ?? y.g) - (x.gf ?? x.g)).forEach((x, j) => (x.pos = j + 1));
    const keys = TB_COLS[e.sport].filter((k) => (k !== "e" || fut || rows.some((x) => x.e)) && !(at && (["gb", "run", "l10"].includes(k) || (k === "dif" && !fut))));
    const cols = [["pos", "#", (x) => x.pos, "Puesto en la tabla"], ["name", "Equipo", (x) => x.name, "Nombre del equipo"],
      ...keys.map((k) => [k, TB_COL[k][0], TB_COL[k][3] || ((x) => x[k]), TB_COL[k][1] || `${unit[0].toUpperCase()}${unit.slice(1)} a favor menos en contra${e.sport === "nba" ? ", por partido" : ""}`])];
    const on = cols.some((c) => c[0] === by) ? by : "pos", asc = on === by ? up : true, sorted = plSort(rows, cols, { by: on, up: asc });
    // recortada: el primero y los dos equipos con sus vecinos. Un hueco de un solo equipo ocuparía lo mismo que el equipo
    const near = sorted.map((x, j) => !j || sorted.slice(j - 1, j + 2).some((y) => y.who)), show = near.map((x, j) => x || (near[j - 1] && near[j + 1] !== false));
    const over = show.filter((x) => !x).length >= TB_MIN, cut = over && !S.tbAll, wide = keys.filter((k) => TB_WIDE.includes(k)).length, run = keys.includes("run"), cls = (k) => `c-${k}${TB_WIDE.includes(k) ? " w" : ""}`;
    const line = (x) => `<tr class="${x.who}" data-i="${x.i}"><td class="c-pos"><span${x.z ? ` class="z-${esc(x.z[1])}" title="${esc(x.z[0])}"` : ""}>${x.pos}</span></td>
      <td class="c-name"><div>${logo(x.logo, x.name)}<span${x.st === 2 ? ' class="out" title="Ya no puede entrar en los playoffs"' : ""}>${esc(x.name)}</span>${x.st === 1 ? ico("ok", "Ya está en los playoffs") : ""}</div></td>
      ${keys.map((k) => `<td class="${cls(k)}">${TB_COL[k][2] ? TB_COL[k][2](x) : x[k]}</td>`).join("")}</tr>`;
    let gap = 0;
    const body = sorted.map((x, j) => {
      if (!cut || show[j]) return line(x);
      gap++;
      if (show[j + 1] === false) return "";
      const g = gap; gap = 0;
      // las columnas que se esconden en pantallas pequeñas van en celdas aparte: si no, el hueco le quita sitio al nombre
      return `<tr class="gap"><td colspan="${cols.length - wide - (run ? 1 : 0)}"><button data-all>${ico("down")}${plural(g, "equipo", "equipos")} más</button></td>${run ? `<td class="c-run"></td>` : ""}${wide ? `<td class="w" colspan="${wide}"></td>` : ""}</tr>`;
    }).join("");
    // debajo, solo lo que explica las filas que se ven
    const seen = cut ? sorted.filter((_, j) => show[j]) : sorted, used = t.z.filter((z) => seen.some((x) => x.z === z)), plus = (x) => (fut && !at ? x.pts - 3 * x.g - x.e : 0);
    const pens = (ok, txt) => { const l = seen.filter((x) => ok(plus(x))); return l.length ? `<p class="note">${txt}: ${l.map((x) => `${esc(x.name)} (${signed(plus(x))})`).join(", ")}.</p>` : ""; };
    return sect(esc(t.n), `<div class="tb"><table aria-label="Posiciones: ${esc(t.n)}"><thead><tr>${cols.map(([k, title, , tip]) => `<th class="${cls(k)}"${k === on ? ` aria-sort="${asc ? "ascending" : "descending"}"` : ""}><button data-by="${k}" title="${tip}. Toca para ordenar por esta columna">${k === on && !(k === "pos" && asc) ? ico(asc ? "rise" : "drop") : ""}${title}</button></th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>
      ${over && !cut ? `<button class="btn-sm pl-more" data-all>Acortar la tabla</button>` : ""}
      ${used.length || seen.some((x) => x.st) ? `<p class="tb-z">${used.map((z) => `<span><i class="z-${esc(z[1])}"></i>${esc(z[0])}</span>`).join("")}${seen.some((x) => x.st === 1) ? `<span>${ico("ok")}Ya clasificado</span>` : ""}${seen.some((x) => x.st === 2) ? `<span class="out">En gris, ya eliminado</span>` : ""}</p>` : ""}
      ${rows.every(plus) ? `<p class="note">Aquí los puntos no salen solo de G y E: la competición suma o recorta puntos aparte.</p>`
        : pens((v) => v < 0, "Con puntos de menos, normalmente por una sanción") + pens((v) => v > 0, "Con puntos extra, normalmente por ganar en los penales")}`, "", n ? "Tabla del visitante" : "Tabla");
  };
  const none = mine.length < 2 ? `De ${esc(mine[0] === "h" ? e.away : e.home)} no hay tabla.` : "";
  const made = list.map((i) => f.g[i]), day = (d) => fmt(d, { day: "numeric", month: "short" });
  const from = [...new Set(made.map((t) => (t.at ? `Tabla oficial, puesta al día el ${day(t.at)} a las ${hhmm(t.at)}.`
    : `Calculada con los resultados guardados${t.to ? ` hasta el ${day(`${t.to}T12:00:00-05:00`)}` : ""}: no cuenta sanciones ni los desempates propios de la liga.`)))].join(" ");
  box.innerHTML = `${split ? `<div class="seg pl-seg tb-seg" role="group" aria-label="Partidos que cuentan">${[["", "Todos"], ["h", "En casa"], ["a", "Fuera"]].map(([k, t]) => `<button data-at="${k}" class="${k === at ? "on" : ""}" aria-pressed="${k === at}">${t}</button>`).join("")}</div>` : ""}
    ${m.o || none ? `<p class="note tb-n">${m.o ? "Esta copa no tiene tabla: así van en su liga. " : ""}${none}</p>` : ""}${list.map(table).join("")}${TB_HOW[e.sport] ? `<p class="note">${TB_HOW[e.sport]}</p>` : ""}<p class="note">${from} ${PL_HOW}</p>`;
  // se rehace todo y el foco vuelve al mismo botón de la misma tabla
  const again = (b, sel) => { const n = $$(".mkt", box).indexOf(b.closest(".mkt")); paintTables(box, e, f); const sec = $$(".mkt", box)[n] || box; $(sel, sec)?.focus({ preventScroll: true }); return sec; };
  $$("[data-at]", box).forEach((b) => (b.onclick = () => { S.tb.at = b.dataset.at; again(b, `[data-at="${b.dataset.at}"]`); }));
  $$("[data-by]", box).forEach((b) => (b.onclick = () => { const k = b.dataset.by; Object.assign(S.tb, { by: k, up: k === by ? !up : k === "pos" || k === "name" }); again(b, `[data-by="${k}"]`); }));
  $$("[data-all]", box).forEach((b) => (b.onclick = () => {
    const prev = b.closest("tr")?.previousElementSibling, y = prev?.getBoundingClientRect().top;
    S.tbAll = !S.tbAll;
    const sec = again(b, "[data-all]");
    // al abrirla, lo que ya se veía no se mueve; al acortarla, que los equipos del partido queden a la vista
    if (prev) $("#detail").scrollTop += $(`tr[data-i="${prev.dataset.i}"]`, sec).getBoundingClientRect().top - y;
    else $("tr:is(.h, .a)", sec)?.scrollIntoView({ block: "nearest" });
  }));
}

function lineupsBlock(e, more = "") {
  const L = e.raw.lineups;
  if (!L) return `<p class="note">La alineación sale aquí cuando se confirma, más o menos una hora antes del partido.${more}</p>`;
  // «Dominic Calvert-Lewin» no cabe en la columna del celular: ahí sale «D. Calvert-Lewin»
  const cut = (n) => { const j = n.length > 17 ? n.indexOf(" ") : -1; return j < 2 ? esc(n) : `<i>${esc(n.slice(0, j))}</i><i>${esc(n[0])}.</i>${esc(n.slice(j))}`; };
  const mine = S.pl?.id === e.id && S.pl.who; // al que se buscó
  const man = ([n, k, pos, u], i, all) => `<li class="${i && pos !== all[i - 1][2] ? "ln" : ""}${n === mine ? " sel" : ""}">${face(u, n)}<b class="num">${k ?? ""}</b><span title="${esc(n)}">${cut(n)}</span><small>${LINE[pos] || ""}</small></li>`;
  const col = (side, name, url) => `<div><div class="xi-h">${logo(url, name)}<b>${esc(name)}</b><span class="note num">${esc(L[side].formation || "")}</span></div><ul class="xi">${(L[side].who || L[side].xi.map((n) => [n])).map(man).join("")}</ul></div>`;
  return sect("Alineaciones confirmadas", `<div class="xi-grid">${col("home", e.home, e.homeLogo)}${col("away", e.away, e.awayLogo)}</div>`);
}
// players.json se pide al abrir la pestaña. d es la dispersión de cada estadística y m los partidos, con los dos equipos: xi, si ya hay
// alineación; o, las bajas [nombre, motivo], y p, los jugadores: x es lo que se espera de él si sale de titular; l, lo que hizo en sus últimos
// partidos, una cifra por partido; t, los minutos que jugó, negativos si entró de suplente, y s, la probabilidad de que sea titular
const futPlayers = (body, e) => lazyTab(body, e, "players", "Cargando jugadores…", paintPlayers);
const FUT_PL = { sh: ["Tiros", 0.5, 1.5, 2.5], sot: ["Tiros al arco", 0.5, 1.5, 2.5], g: ["Goles", 0.5, 1.5], a: ["Asistencias", 0.5, 1.5], fc: ["Faltas", 0.5, 1.5, 2.5],
  fs: ["Faltas recibidas", 0.5, 1.5, 2.5], y: ["Tarjetas", 0.5], sv: ["Atajadas", 1.5, 2.5, 3.5, 4.5] };
const FUT_COL = { g: ["Marca", "Marca 2+"], a: ["Asiste", "Asiste 2+"], y: ["Ve tarjeta"] }; // más claro que «Más de 0.5»
function paintPlayers(box, e, f) {
  const m = f?.m?.[e.key], both = ["home", "away"], arr = (x) => (Array.isArray(x) ? x : []);
  const all = both.flatMap((k) => arr(m?.[k]?.p).filter((p) => p?.n && p.x && p.l).map((p) => ({ ...p, s: m[k].xi ? 1 : p.s, k, side: e[k], lg: e[`${k}Logo`] })));
  const out = both.map((k) => [k, arr(m?.[k]?.o).filter((o) => o?.[0])]).filter(([, o]) => o.length);
  const outs = out.length ? sect("Bajas", out.map(([k, o]) => `<div class="pl-out">${logo(e[`${k}Logo`], e[k])}<p><b>${esc(e[k])}</b> ${o.map(([n, w]) => `${esc(n)} <small>${esc(w)}</small>`).join(", ")}</p></div>`).join("")) : "";
  const list = Object.keys(FUT_PL).filter((s) => all.some((p) => p.x[s] != null)), lab = Object.fromEntries(list.map((s) => [s, FUT_PL[s][0]]));
  if (!list.length) {
    box.innerHTML = `${e.raw.espn_id ? lineupsBlock(e) : ""}<div class="empty">${!f ? "No se pudieron cargar los jugadores. Toca otra vez «Jugadores» para volver a intentarlo." : e.raw.espn_id ? "Sin datos de los jugadores de este partido: ESPN no los publica en esta competición, o todavía hay pocos partidos de estos equipos." : "Ninguna fuente gratuita trae las alineaciones ni los datos de los jugadores de esta competición."}</div>${outs}`;
    return;
  }
  const { stat, side } = plPick(e, list), lines = FUT_PL[stat].slice(1), some = all.filter((p) => p.x[stat] != null && (!side || p.k === side)).sort((a, b) => b.x[stat] - a.x[stat]);
  const over = (p, L) => nbOver(p.x[stat], f.d?.[stat] || 1, L), last = (p) => [...(p.l[stat] || "")].map((c) => parseInt(c, 36)), known = !all.some((p) => p.s < 1);
  const cols = [["name", "Jugador", (p) => p.n], ["mean", "Proy.", (p) => p.x[stat]], ...lines.map((L, i) => [`o${L}`, FUT_COL[stat]?.[i] || `+${L}`, (p) => over(p, L)]), ["last", "Últimos 5", (p) => avg(last(p))]];
  const bench = (p) => p.s < 0.5, rows = [some.filter((p) => !bench(p)), some.filter(bench)].flatMap((l) => plSort(l, cols)); // detrás, quien seguramente no sale de titular
  const top = lineupsBlock(e, known ? "" : " Mientras tanto salen los que pueden ser titulares, con su probabilidad de serlo: los demás números valen <b>si sale de titular</b>."), tabs = plTabs(e, list, lab), draw = () => paintPlayers(box, e, f);
  if (!rows.length) { box.innerHTML = `${top}${tabs}<div class="empty">Sin proyección de «${esc(lab[stat])}» para ${esc(e[side])}.</div>${outs}`; bindPl(box, draw); return; }
  const did = { g: "marcó", a: "asistió", y: "vio tarjeta" }[stat], refOf = (p) => (did ? lines[0] : lines.filter((L) => over(p, L) >= 0.5).pop() ?? lines[0]); // la línea más alta que pasa más veces de las que falla
  box.innerHTML = `${top}${tabs}
    <div class="scroll pl"><table>${plHead(cols)}
    ${plCut(rows).map((p, i) => { const ref = refOf(p);
      return `<tr class="click${bench(p) ? " bench" : ""}${p.n === S.pl.who ? " sel" : ""}" data-i="${i}"><td><span class="who" title="${esc(p.side)}">${face(p.ph, p.n, { crest: logo(p.lg, p.side) })}<span>${esc(p.n)}${doubt(p.d)}<small>${p.s < 1 ? `titular ${pct(p.s, 0)} · ` : ""}${p.m} min</small></span></span></td><td class="r"><b>${p.x[stat].toFixed(2)}</b></td>
      ${lines.map((L) => { const v = over(p, L), t = pct(v, 0); return `<td class="r">${L === ref && !did && v >= 0.5 ? `<b>${t}</b>` : t}</td>`; }).join("")}
      <td class="l10">${last(p).map((v, j) => `<span class="${v > ref ? "hit" : ""}${p.t?.[j] < 0 ? " sub" : ""}">${v}</span>`).join("")}</td></tr>`; }).join("")}</table></div>${plMore(rows)}
    <p class="note">${did ? `En verde, los partidos en que ${did}` : `«+${lines[1]}» es más de ${lines[1]}. En negrita, la línea más alta que pasa al menos la mitad de las veces; en verde, los partidos en que la pasó (sin negrita, la +${lines[0]})`}; más apagados, los que entró de suplente. Toca un jugador para probar la línea y la cuota de tu casa.</p>
    ${outs}<p class="note">${PL_HOW} «Últimos 5» se ordena por su promedio.${out.length ? " Las bajas son de API-Football." : ""}</p>`;
  bindPl(box, draw);
  $$("tr.click", box).forEach((tr) => (tr.onclick = () => {
    const p = rows[+tr.dataset.i];
    lineCalc({ title: `${p.n} · ${lab[stat]}`, pic: face(p.ph, p.n, { big: true, crest: logo(p.lg, p.side) }), sub: `${p.side} · si sale de titular, unos ${p.m} min y ${p.x[stat].toFixed(2)} de media`, line: refOf(p), l10: last(p), over: (L) => over(p, L) });
  }));
}

// ---------- Bet Builder y combinadas ----------
// Condición de cada pata de goles sobre el marcador (i goles local, j visitante)
function goalPred(key) {
  const k = key.slice(2);
  if (k.startsWith("cs:")) { const [a, b] = k.slice(3).split("-").map(Number); return (i, j) => i === a && j === b; }
  if (k[0] === "o") { const L = +k.slice(1); return (i, j) => i + j > L; }
  if (k[0] === "u") { const L = +k.slice(1); return (i, j) => i + j < L; }
  return ({ 1: (i, j) => i > j, X: (i, j) => i === j, 2: (i, j) => i < j, "1X": (i, j) => i >= j, X2: (i, j) => i <= j, 12: (i, j) => i !== j,
    hs: (i) => i > 0, as: (i, j) => j > 0, btts: (i, j) => i > 0 && j > 0, nbtts: (i, j) => !(i > 0 && j > 0), h2: (i) => i >= 2, a2: (i, j) => j >= 2 })[k];
}
function jointGoals(M, keys) {
  const preds = keys.map(goalPred);
  if (!M || preds.some((p) => !p)) return null;
  let s = 0;
  M.forEach((row, i) => row.forEach((v, j) => { if (preds.every((p) => p(i, j))) s += v; }));
  return s;
}
// ---- correlación entre patas del mismo partido (fútbol): cópula gaussiana con la covarianza de los residuos
// medida en ~20.7k partidos (goles, córners, tarjetas, tiros al arco, tiros, faltas; local y visitante).
// Validado: «más de 2.5 goles y más de 8.5 tiros al arco» real 35.5%, independientes 24.9%, cópula 33.2%.
fetch("data/stat_cov.json").then((r) => r.json()).then((j) => (S.cov = j.cov)).catch(() => {});
const STAT_IX = { corners: 2, cards: 4, sot: 6, shots: 8, fouls: 10 };
const ncdf = (x) => { const t = 1 / (1 + 0.2316419 * Math.abs(x)), d = 0.3989423 * Math.exp(-x * x / 2);
  const q = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return x > 0 ? 1 - q : q; };
function ninv(p) { // Acklam
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239],
    b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572],
    c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783],
    d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  p = Math.min(Math.max(p, 1e-9), 1 - 1e-9);
  if (p < 0.02425) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
  if (p > 1 - 0.02425) return -ninv(1 - p);
  const q = p - 0.5, r = q * q;
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}
// P(X>a, Y>b) normal bivariada estándar con correlación r (fórmula de Plackett integrada, Simpson)
function bvUpper(a, b, r) {
  const base = (1 - ncdf(a)) * (1 - ncdf(b)), n = 40, f = (t) => Math.exp(-(a * a - 2 * t * a * b + b * b) / (2 * (1 - t * t))) / Math.sqrt(1 - t * t);
  let s = f(0) + f(r);
  for (let i = 1; i < n; i++) s += (i % 2 ? 4 : 2) * f((r * i) / n);
  return base + (r / n / 3) * s / (2 * Math.PI);
}
// vector (sobre los 12 residuos) y sentido de cada pata; null = sin correlación conocida
function legVec(key, ev) {
  const v = Array(12).fill(0), side = (who) => (who === "Total" ? [0, 1] : who === ev.home ? [0] : who === ev.away ? [1] : null);
  if (key.startsWith("s:")) {
    const [, k, who, ol] = key.split(":"), ix = STAT_IX[k], sd = side(who);
    if (ix == null || !sd) return null;
    sd.forEach((x) => (v[ix + x] = ol[0] === "o" ? 1 : -1)); return v;
  }
  if (key.startsWith("g:")) {
    const k = key.slice(2);
    const m = { 1: [1, -1], 2: [-1, 1], "1X": [1, -1], X2: [-1, 1], hs: [1, 0], h2: [1, 0], as: [0, 1], a2: [0, 1], btts: [1, 1], nbtts: [-1, -1] }[k];
    if (m) { v[0] = m[0]; v[1] = m[1]; return v; }
    if (k[0] === "o" || k[0] === "u") { v[0] = v[1] = k[0] === "o" ? 1 : -1; return v; }
  }
  return null;
}
function corrOf(u, w) {
  const C = S.cov, q = (x, y) => x.reduce((s, xi, i) => s + xi * y.reduce((t, yj, j) => t + C[i][j] * yj, 0), 0);
  return q(u, w) / Math.sqrt(q(u, u) * q(w, w));
}
// combina eventos {p, v} con la cópula: producto de marginales × factor de cada par (aprox. por pares)
function copulaJoint(items) {
  let p = items.reduce((a, x) => a * x.p, 1);
  for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++) {
    const A = items[i], B = items[j];
    if (!A.v || !B.v || !S.cov) continue;
    const r = Math.max(-0.95, Math.min(0.95, corrOf(A.v, B.v)));
    if (Math.abs(r) < 0.02) continue;
    p *= bvUpper(ninv(1 - A.p), ninv(1 - B.p), r) / (A.p * B.p);
  }
  return Math.max(0, Math.min(p, ...items.map((x) => x.p)));
}
// Probabilidad de un grupo de patas del mismo partido: goles exacto con la matriz; córners/tarjetas/tiros
// correlacionados con la cópula (fútbol); el resto se multiplica (aprox.)
function eventProb(ev, legs) {
  if (ev?.sport === "tenis" && legs.length > 1) {
    const sc = (ev.raw.final || ev.raw.model).scores, p = tenJoint(sc, legs.map((l) => l.key));
    if (p != null) return { p, approx: false, exact: true };
  }
  if (legs.length > 1 && legs.every((l) => /^n:(ml|sp|ov|un)/.test(l.key))) {
    // ganador y hándicap dependen del mismo margen: mismo lado = la más difícil; lados contrarios = lo que se solapa
    const nested = (up, down) => {
      const a = up.length ? Math.min(...up.map((l) => l.p)) : 1, b = down.length ? Math.min(...down.map((l) => l.p)) : 1;
      return Math.max(0, a + b - 1);
    };
    const by = (re) => legs.filter((l) => re.test(l.key));
    const mg = [by(/^n:(mlh|sph)/), by(/^n:(mla|spa)/)], tt = [by(/^n:ov/), by(/^n:un/)];
    return { p: nested(...mg) * nested(...tt), approx: !!(mg.flat().length && tt.flat().length), exact: true };
  }
  const M = ev?.raw?.matrix;
  const g = legs.filter((l) => l.key.startsWith("g:")), o = legs.filter((l) => !l.key.startsWith("g:"));
  let p = 1, approx = false, exact = true;
  if (g.length > 1 && M) p = jointGoals(M, g.map((l) => l.key)) / M.flat().reduce((a, b) => a + b, 0);
  else if (g.length) p = g[0].p;
  if (g.length > 1 && !M) { exact = false; p = g.reduce((a, l) => a * l.p, 1); }
  if (o.length && ev?.sport === "futbol" && S.cov) {
    const items = o.map((l) => ({ p: l.p, v: legVec(l.key, ev) }));
    if (g.length) items.unshift({ p, v: g.map((l) => legVec(l.key, ev)).find(Boolean) || null });
    const unknown = items.some((x) => !x.v);
    return { p: copulaJoint(items), approx: unknown, exact: true, corr: true };
  }
  if (o.length) { p *= o.reduce((a, l) => a * l.p, 1); approx = legs.length > 1; }
  return { p, approx, exact };
}

S.slip = [];
function slipCalc() {
  const groups = {};
  S.slip.forEach((l) => (groups[l.ev] = groups[l.ev] || []).push(l));
  let p = 1, approx = false;
  for (const [id, legs] of Object.entries(groups)) {
    const r = eventProb(S.events.find((e) => e.id === id), legs);
    p *= r.p; approx = approx || r.approx || !r.exact;
  }
  const naive = S.slip.reduce((a, l) => a * l.p, 1);
  return { p, approx, naive, nEv: Object.keys(groups).length };
}
function renderSlip() {
  const fab = $("#slip-fab");
  if (fab) { fab.textContent = `Mi combinada · ${S.slip.length}`; fab.classList.toggle("hidden", !S.slip.length); }
  $$(".slip-box").forEach((box) => slipInto(box));
}
function slipInto(box) {
  if (!S.slip.length) { box.innerHTML = `<div class="empty">Toca cualquier mercado (o «Agregar» en Bet Builder) para armar una combinada. Calculo la probabilidad conjunta y la cuota mínima.</div>`; return; }
  const r = slipCalc();
  box.innerHTML = S.slip.map((l, i) => `<div class="vrow"><div class="t"><span>${crests(S.events.find((e) => e.id === l.ev)?.vkey)}${esc(l.evLabel)}</span><a data-rm="${i}" class="rm" title="Quitar" aria-label="Quitar">${ico("x")}</a></div>
      <div class="m"><span><b>${esc(l.label)}</b></span><span class="num">${pct(l.p)}</span></div></div>`).join("") +
    `<div class="slip-sum">
      <div class="kv"><span>Probabilidad conjunta</span><span class="num"><b>${pct(r.p)}</b></span></div>
      ${Math.abs(r.naive - r.p) > 0.005 ? `<div class="kv"><span>Si fueran independientes</span><span class="num">${pct(r.naive)}</span></div>` : ""}
      <div class="kv"><span>Cuota justa</span><span class="num">${fair(r.p)}</span></div>
      <div class="kv"><span>Cuota mínima para value</span><span class="num"><b class="pos">${minOdd(r.p)}</b></span></div>
      <label class="kv"><span>Cuota de tu casa</span><input class="slip-odds" type="text" autocomplete="off" placeholder="ej. 3.40" inputmode="decimal"></label>
      ${r.p > 0 ? "" : `<div class="note warn-note">Esas selecciones no pueden cumplirse a la vez: quita una.</div>`}
      <div class="slip-ev note"></div>
      ${r.approx ? `<p class="note">Algunas patas del mismo partido se combinan como independientes (props de jugadores, NBA, NFL, NHL, MLB): es una aproximación. En fútbol, goles, córners, tarjetas, tiros y faltas sí se combinan con su correlación medida.</p>` : ""}
      <div class="row-btns"><button class="btn-sm btn-bet slip-bet">La aposté</button><button class="btn-sm slip-clear">Vaciar</button></div></div>`;
  $$("[data-rm]", box).forEach((a) => (a.onclick = (ev) => { ev.stopPropagation(); S.slip.splice(+a.dataset.rm, 1); renderSlip(); }));
  $(".slip-clear", box).onclick = () => { S.slip = []; renderSlip(); };
  $(".slip-bet", box).onclick = () => betDialog(S.slip.map((l) => ({ evKey: l.evKey, event: l.evLabel, label: l.label, spec: l.spec, p: l.p, when: S.events.find((e) => e.id === l.ev)?.when })),
    r.p, parseOdd($(".slip-odds", box).value));
  $(".slip-odds", box).oninput = (ev) => {
    const o = parseOdd(ev.target.value), e = r.p * o - 1;
    $(".slip-ev", box).innerHTML = o > 1 ? `EV <b class="${evCls(e)}">${evTxt(e)}</b> · ${e > MIN_EV ? "tiene value" : e > 0 ? "value muy justo" : "no tiene value"}` : "";
  };
}
function addLeg(ev, key, label, p, spec) {
  if (S.slip.some((l) => l.ev === ev.id && l.key === key)) return;
  if (S.slip.length >= 8) return;
  S.slip.push({ ev: ev.id, evLabel: ev.label, key, label, p: +p, evKey: evKey(ev.vkey, ev.when), spec: spec || specFor(key, label, ev) });
  renderSlip();
  const fl = [$("#side-slip").closest(".panel"), $("#slip-fab")];
  fl.forEach((x) => x?.classList.add("flash"));
  setTimeout(() => fl.forEach((x) => x?.classList.remove("flash")), 400);
}
document.addEventListener("click", (ev) => {
  const o = ev.target.closest(".odd[data-leg]");
  if (!o || !o.closest("#detail") || ev.target.closest(".hb")) return; // escribir la cuota no agrega a la combinada
  const e = S.events.find((x) => x.id === S.sel);
  if (e) addLeg(e, o.dataset.leg, o.dataset.lk, o.dataset.lp);
});

// Combos típicos de Bet Builder (goles), con probabilidad exacta desde la matriz de marcadores
function futBuilder(body, e) {
  const x = e.raw, g = x.goals_final || x.goals, H = x.home, A = x.away, M = x.matrix;
  if (!M) { body.innerHTML = `<div class="empty">Sin matriz de marcadores para este partido.</div>`; return; }
  const tot = M.flat().reduce((a, b) => a + b, 0);
  const L = { "g:1": `Gana ${H}`, "g:2": `Gana ${A}`, "g:X": "Empate", "g:1X": `${H} o empate`, "g:X2": `${A} o empate`, "g:12": "No empate",
    "g:btts": "Ambos marcan", "g:nbtts": "No marcan ambos", "g:hs": `Marca ${H}`, "g:as": `Marca ${A}`, "g:h2": `${H} 2+ goles`, "g:a2": `${A} 2+ goles` };
  const lab = (k) => L[k] || (k.startsWith("g:o") ? `Más de ${k.slice(3)}` : k.startsWith("g:u") ? `Menos de ${k.slice(3)}` : k);
  const sides = ["g:1", "g:2", "g:X", "g:1X", "g:X2"];
  const extras = ["g:o1.5", "g:o2.5", "g:u2.5", "g:u3.5", "g:btts", "g:nbtts", "g:h2", "g:a2", "g:hs", "g:as"];
  const combos = [];
  for (const a of sides) for (const b of extras) combos.push([a, b]);
  for (const a of ["g:btts", "g:nbtts"]) for (const b of ["g:o2.5", "g:u2.5", "g:o3.5", "g:u3.5"]) combos.push([a, b]);
  for (const a of ["g:1", "g:2", "g:1X", "g:X2"]) combos.push([a, "g:btts", "g:o2.5"], [a, "g:o1.5", "g:u4.5"]);
  const rows = combos.map((c) => {
    const p = jointGoals(M, c) / tot;
    const naive = c.reduce((acc, k) => acc * (jointGoals(M, [k]) / tot), 1);
    return { c, p, naive };
  }).filter((r) => r.p >= 0.2 && r.p <= 0.85 && !(r.c.includes("g:1") && r.c.includes("g:hs")) && !(r.c.includes("g:2") && r.c.includes("g:as")))
    .sort((a, b) => b.p - a.p);
  body.innerHTML = `<p class="note legend">Probabilidad <b>exacta</b> de que se cumplan juntas (no se multiplican: «gana ${esc(H)}» y «más de 1.5» van de la mano). La «mín» es la cuota de Bet Builder desde la que hay value. Fuente: ${esc(x.fair_src || "modelo")}.</p>
    <div class="scroll"><table><tr><th>Combinación</th><th class="r">Prob.</th><th class="r">Si fueran indep.</th><th class="r">Mín.</th><th></th></tr>
    ${rows.map((r, i) => `<tr><td class="wrap">${r.c.map(lab).map(esc).join(" + ")}</td><td class="r"><b>${pct(r.p)}</b></td><td class="r">${pct(r.naive)}</td><td class="r"><b>${minOdd(r.p)}</b></td><td class="r"><a class="add" data-i="${i}">Agregar</a></td></tr>`).join("")}</table></div>
    <p class="note">Para combinar con córners, tarjetas o tiros, toca esos mercados en Estadísticas: se suman al boleto de la derecha y se combinan con su correlación real (por ejemplo, más goles suele venir con más tiros al arco).</p>`;
  $$("a.add", body).forEach((a) => (a.onclick = () => {
    const r = rows[+a.dataset.i];
    r.c.forEach((k) => addLeg(e, k, lab(k), jointGoals(M, [k]) / tot));
  }));
}

$("#slip-fab").onclick = () => openModal(`<h3>Mi combinada</h3><div class="slip-box" style="margin-top:10px"></div>`, () => renderSlip());

// ---------- modal / calculadoras ----------
// El título de la ventana pasa a su cabecera, que no se mueve al bajar: la X queda siempre a mano
function openModal(html, ready, wide = false) {
  const box = $("#modal"), body = $("#modal-body"), head = $("#modal-t"), was = box.classList.contains("hidden") ? null : head.textContent, y = body.scrollTop;
  body.innerHTML = html;
  const h = $("h3", body);
  head.textContent = h?.textContent || "";
  h?.remove();
  S.watch = S.onLive = null; // qué partidos mirar en vivo y qué redibujar mientras está abierta
  box.classList.toggle("wide", wide);
  box.classList.remove("hidden");
  body.scrollTop = was === head.textContent ? y : 0; // si es la misma ventana redibujada, no salta arriba
  ready && ready(body);
}
// si un dato roto impide abrir una ventana, se dice; antes el botón no hacía nada
const opens = (fn) => async () => { try { await fn(); } catch (x) { console.error(x); openModal(`<h3>No se pudo abrir</h3><p>Algún dato llegó incompleto. Recarga la página; si sigue igual, se corrige con la siguiente actualización.</p>`); } };
function closeModal() { $("#modal").classList.add("hidden"); S.watch = S.onLive = null; }
function toast(msg) { const t = document.createElement("div"); t.className = "toast"; t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 2200); }
$("#modal-x").onclick = closeModal;
$("#modal").onclick = (e) => { if (e.target.id === "modal") closeModal(); };
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest?.("input, select, textarea") && $("#modal").classList.contains("hidden")) { e.preventDefault(); openFind(); }
});

function lineForm(el, { line, sub, over, l10 }) {
  el.innerHTML = `${sub ? `<p class="note">${esc(sub)}</p>` : ""}<div class="form">
    <label>Línea <input id="f-l" type="number" step="0.5" value="${line}"></label>
    <label>Cuota «Más de» <input id="f-o" type="number" step="0.01" placeholder="1.85"></label>
    <label>Cuota «Menos de» <input id="f-u" type="number" step="0.01" placeholder="1.95"></label></div><div class="result" id="f-r"></div>`;
  const upd = () => {
    const L = parseFloat($("#f-l", el).value), pO = over(L), pU = 1 - pO;
    const oo = parseFloat($("#f-o", el).value), ou = parseFloat($("#f-u", el).value);
    const e = (p, o) => (o > 1 ? ` · EV <b class="${evCls(p * o - 1)}">${evTxt(p * o - 1)}</b>` : "");
    let h = `<div class="kv"><span>Más de ${L}</span><span class="num">${pct(pO)} · cuota justa ${fair(pO)} · <b>mín ${minOdd(pO)}</b>${e(pO, oo)}</span></div>
             <div class="kv"><span>Menos de ${L}</span><span class="num">${pct(pU)} · cuota justa ${fair(pU)} · <b>mín ${minOdd(pU)}</b>${e(pU, ou)}</span></div>`;
    if (l10) h += `<div class="kv"><span>Últimos ${l10.length} (${l10.filter((v) => v > L).length}/${l10.length})</span><span class="l10">${l10.map((v) => `<span class="${v > L ? "hit" : ""}">${v}</span>`).join("")}</span></div>`;
    $("#f-r", el).innerHTML = h;
  };
  $$("input", el).forEach((i) => i.addEventListener("input", upd));
  upd();
}
function lineCalc({ title, pic, sub, line, over, l10 }) {
  openModal(`<h3>${esc(title)}</h3>${pic ? `<div class="lc-p">${pic}<p class="note">${esc(sub)}</p></div>` : ""}<div id="lc"></div>`, (el) => lineForm($("#lc", el), { line, sub: pic ? "" : sub, over, l10 }));
}

$("#open-calc").onclick = () => openModal(`<h3>Calculadoras</h3>
  <h4>¿La cuota de mi casa tiene value?</h4>
  <div class="form"><label>Probabilidad (%) <input id="v-p" type="number" step="0.1" value="55"></label><label>Cuota de tu casa <input id="v-o" type="number" step="0.01" value="1.95"></label></div>
  <div class="result" id="v-r"></div>
  <h4 style="margin-top:22px">Arbitraje entre casas</h4>
  <p class="note">Pon la mejor cuota de cada resultado, cada una de una casa distinta. Deja C vacía si el mercado tiene solo 2 resultados.</p>
  <div class="form"><label>Cuota A <input id="a1" type="number" step="0.01" value="2.10"></label><label>Cuota B <input id="a2" type="number" step="0.01" value="2.05"></label>
  <label>Cuota C <input id="a3" type="number" step="0.01"></label><label>Total a repartir <input id="at" type="number" value="100"></label></div>
  <div class="result" id="a-r"></div>`, (el) => {
  const val = () => {
    const p = parseFloat($("#v-p", el).value) / 100, o = parseFloat($("#v-o", el).value);
    const e = p * o - 1;
    $("#v-r", el).innerHTML = p > 0 && o > 1 ? `Cuota justa <b>${fair(p)}</b> · EV <b class="${evCls(e)}">${evTxt(e)}</b> · ${e > 0 ? "tiene value" : "no tiene value"}` : "";
  };
  const arb = () => {
    const odds = ["#a1", "#a2", "#a3"].map((s) => parseFloat($(s, el).value)).filter((x) => x > 1);
    const T = parseFloat($("#at", el).value) || 100;
    if (odds.length < 2) { $("#a-r", el).textContent = ""; return; }
    const s = odds.reduce((a, o) => a + 1 / o, 0);
    $("#a-r", el).innerHTML = s < 1
      ? `<b class="pos">Hay arbitraje: +${((1 / s - 1) * 100).toFixed(2)}%</b><br>Apuesta ${odds.map((o, i) => `${"ABC"[i]} ${(T / o / s).toFixed(2)}`).join(" · ")}. Cobras ${(T / s).toFixed(2)} gane quien gane.`
      : `No hay arbitraje: el margen combinado es ${((s - 1) * 100).toFixed(2)}%.`;
  };
  $$("input", el).forEach((i) => i.addEventListener("input", () => { val(); arb(); }));
  val(); arb();
});

$("#open-info").onclick = () => openModal(`<div class="prose"><h3>Cómo funciona</h3>
  <h4>Ordenar la página</h4><p>La estrella deja un partido o una liga al principio de la lista; los partidos se quitan solos a los dos días. Dentro de un partido, toca el título de una sección para plegarla o abrirla. En «Jugadores», toca el título de una columna para ordenar por ella, y otra vez para invertir el orden. Las estrellas y lo plegado se recuerdan en este navegador.</p>
  <h4>Buscar</h4><p>La lupa busca a la vez en todos los deportes: equipos, jugadores y ligas. Vale con el principio del nombre, sin tildes, en español o con el apodo. Si un equipo no juega estos días, tócalo y verás sus próximos partidos. En la computadora se abre también con la tecla «/».</p>
  <h4>Fotos</h4><p>Las de NBA, NFL, NHL y MLB son de ESPN; las de fútbol, de API-Football, y las de tenis, de ESPN y TheSportsDB. Si no hay foto, o no está claro de quién es, salen las iniciales. Las del fútbol van llegando equipo por equipo.</p>
  <h4>Fútbol: goles</h4><p>Cada equipo tiene una fuerza de ataque y de defensa, calculada con más peso en los partidos recientes y mezclando goles con xG cuando existe. Un modelo Poisson con corrección Dixon-Coles da la probabilidad de cada marcador, y de ahí salen todos los mercados de goles.</p>
  <h4>Fútbol: córners, tarjetas y tiros</h4><p>Lo que genera cada equipo de local o de visitante, multiplicado por lo que concede el rival en su condición, acercado al promedio de la liga en la medida que indicó el backtest. Las tarjetas bajan en partidos muy desparejos (unas 9% menos en el cuarto más desigual, según el backtest). En las ligas británicas, donde hay dato, también cuenta el árbitro, a media fuerza (entero no mejoraba la predicción).</p>
  <h4>Jugadores de fútbol</h4><p>Lo que hace cada uno por minuto, acercado a lo normal en su puesto y en su liga, por los minutos que suele jugar cuando es titular. Después se corrige por el rival, por jugar en casa y por los goles que se esperan de cada equipo, que ya cuentan lo que dicen las casas. Todo vale si sale de titular: hasta que se confirma la alineación, la página dice con qué probabilidad lo será (de los que dice 75%, lo son 75 de cada 100). Comprobado en más de 11.000 partidos de 2026: lo que dice entre 75% y 85% pasa entre el 79% y el 84% de las veces, y lo que dice 85% o más, entre el 85% y el 91%. ESPN no lleva esta cuenta en todas las competiciones. Las bajas son de API-Football: solo las de hoy y mañana, y no en todas las ligas. Estos mercados no entran en la combinada del día; en el Historial se ve, partido por partido, si lo que decían se cumple.</p>
  <h4>Baloncesto</h4><p>Regresión de ataque, defensa, localía y back-to-back para el partido y la primera mitad. Cuando hay cuotas, la primera mitad sale de la línea del partido completo, porque en 1.442 partidos acertó más que el modelo.</p>
  <h4>Props de NBA</h4><p>Los minutos que se esperan de cada jugador (pesan mucho sus tres últimos partidos) por lo que saca en cada minuto, con parte de lo que concede el rival. También cuenta los partidos que se le acaban pronto por lesión, faltas o paliza. Comprobado en ocho temporadas: una L85 pasa entre el 86% y el 90% de las veces, y una L75, entre el 77% y el 84%.</p>
  <h4>NFL, NHL y MLB</h4><p>Regresión de ataque, defensa y localía con más peso en lo reciente (parámetros elegidos por backtest). NFL usa distribución normal; NHL goles Poisson y MLB carreras binomial negativa, con prórroga o entradas extra si empatan. En la probabilidad final el mercado pesa entre 85% y 100%.</p>
  <h4>Props de NFL</h4><p>Las veces que va a participar cada jugador (pesan mucho sus últimos partidos) por lo que saca de cada una, con parte de lo que concede el rival y acercado al promedio de la liga. También cuenta los partidos en que se queda en blanco y los que el quarterback deja a medias. De los quarterbacks solo sale el que va a jugar, medido por los partidos en que fue titular. Comprobado en 14 temporadas: una L85 pasa entre el 84% y el 90% de las veces, y una L75, entre el 75% y el 83%. Si un jugador sale al campo y no toca el balón, su apuesta se cierra como 0; si no juega, se anula.</p>
  <h4>Props de NHL</h4><p>Los minutos que está jugando cada uno por lo que saca en cada minuto, acercado a lo normal en un delantero o en un defensa, con parte de lo que concede el rival. También cuentan la casa y las eliminatorias y, en golpes, bloqueos y atajadas, el estadio, porque en cada uno los apunta gente distinta. De los porteros sale el que ESPN espera de titular. Comprobado en 15 temporadas: una L85 pasa entre el 87% y el 90% de las veces, y una L75, entre el 78% y el 84%.</p>
  <h4>Combinada del día</h4><p>«Con cuotas reales»: dos selecciones de cuota 1.13–1.25 en las que modelo y mercado coinciden (ambos ≥ 76%), sin avisos; si no hay dos, no se arma. «Todos los mercados»: dos selecciones de 78–89% de cualquier mercado del modelo (goles, doble oportunidad, córners, tarjetas, tiros, ganador, props de NFL/NHL), una por partido, cuota justa combinada de 1.45 a 1.62. Si 1xBet tiene precio para esos partidos, sale el par que mejor paga y la página dice si llega a la mínima. En las demás casas, juégala solo si pagan la «mín». Solo usa partidos de hoy (hora Ecuador). «Varios días»: la misma idea pero mezclando partidos de hoy, mañana y pasado mañana. Cada selección lleva su etiqueta: ${TAGS[1]} si la probabilidad mezcla las cuotas del mercado, ${TAGS[2]} si no hay cuotas con que compararla.</p>
  <h4>Resultados</h4><p>Mientras se juega, la página pide el marcador cada minuto (a ESPN y, en las ligas que ESPN no lleva, a TheSportsDB) y cierra cada selección con ✓ o ✗ en cuanto queda decidida, aunque el partido siga. Si anulan un gol, se corrige sola. Al terminar, la siguiente actualización (cada hora) lo confirma y lo suma al Historial, que también sigue sin dinero las líneas de los jugadores de fútbol, NBA, NFL y NHL: lo que decían antes de empezar y lo que hizo cada uno. En fútbol cuentan los 90 minutos con su descuento, sin prórroga ni penales. Solo esperan a esa actualización el tenis y algunas copas nacionales.</p>
  <p>El marcador y el minuto salen también en la lista de partidos, en amarillo mientras se juega, y «En juego» deja solo esos. Donde ESPN no llega, la fuente no da el minuto: se calcula con la hora de inicio, lleva «~» delante y puede fallar 2 o 3 minutos, algo más en la segunda parte. «Sin señal» quiere decir que la fuente dejó de actualizar ese partido: el marcador en gris es el último que dio. Los porcentajes son siempre los de antes de empezar.</p>
  <h4>Últimos 5</h4><p>Los cinco partidos anteriores de cada equipo, en cualquier competición, y sus enfrentamientos de los últimos cinco años. En fútbol, si hubo prórroga o penales lo dice debajo del marcador. Es información para leer el partido: no cambia ningún porcentaje.</p>
  <h4>Posiciones</h4><p>La tabla de la liga, con los dos equipos del partido marcados. La oficial la da ESPN, con sus zonas (Champions, descenso, playoffs), y se pone al día cada hora. En las ligas que ESPN no tiene se calcula con los resultados guardados, y lo dice debajo. «En casa» y «Fuera» salen de esos resultados y solo aparecen si cuadran con la oficial. En las copas sin tabla se ve cómo va cada equipo en su liga. Tampoco cambia ningún porcentaje.</p>
  <h4>Calendario y banca</h4><p>Cada apuesta cuenta en el día en que se jugó el partido que la decidió, hora de Ecuador. La banca empieza con $100 y sigue la combinada del día de «Todos los mercados», pagada a su cuota mínima; cada vez que llega a la meta, la meta y el monto se multiplican por diez. En «Mis apuestas» cuenta lo que jugaste de verdad, con la cuota que te dieron.</p>
  <h4>Titulares y lesiones</h4><p>MLB: el lanzador abridor probable ajusta las carreras del rival según su nivel frente a los abridores habituales de su equipo. NHL: igual con el portero titular. NFL: sale el primer quarterback sano de la lista de titulares de ESPN, que acierta el 96% de las veces. Si no es el que más ha jugado esta temporada, su equipo pierde hasta unos 5 puntos (más si ataca bien), el rival gana hasta 1.5 y sus receptores bajan en recepciones, yardas y touchdowns. Uno en duda juega seis de cada diez veces, así que cuenta a medias. NBA: cada jugador de rotación fuera resta puntos según su producción. El peso del modelo en cada deporte sale del backtest contra la cuota de cierre (ver Rendimiento).</p>
  <h4>Tenis</h4><p>Elo general y por superficie con todos los partidos ATP y WTA desde 2023 (acierta mejor que el azar: log-loss 0.63 contra 0.69). Solo se muestran Grand Slams, Masters / WTA 1000 y Finales. De la probabilidad del partido salen el resultado en sets, el total de sets y el hándicap de sets.</p>
  <h4>De dónde salen los datos</h4><p>Todo viene de fuentes gratuitas, y cualquiera puede fallar un rato. Cada dato se guarda al llegar, así que si una fuente no responde se usa lo último guardado, y a las 2 horas aparece un aviso arriba. Además hay respaldos: si ESPN falla, los partidos y resultados se completan con API-Football (fútbol), las páginas oficiales de NHL y MLB, nflverse (NFL) y The Odds API (NBA). El tenis solo tiene ESPN: si falla, sus resultados esperan. Las cuotas de fútbol salen de The Odds API y football-data y, donde esas no llegan, de DraftKings a través de ESPN. Una selección solo se anula si el partido no se jugó: si la fuente está caída, el Historial la espera hasta 21 días.</p>
  <h4>Value</h4><p>La probabilidad final mezcla modelo y mercado sin margen (Pinnacle si está; si no, el promedio de casas o DraftKings). En fútbol el peso del modelo sale del backtest de cada liga, y hoy es casi 0 porque el mercado predice mejor el 1X2 y los goles; en la NBA también es 0 (backtest de dos temporadas: el mercado gana con claridad). En la práctica el value aparece cuando una casa paga más que la cuota justa del mercado. Un pick aparece si su valor esperado supera el 3%. Si modelo y mercado discrepan mucho, verás un aviso.</p>
  <p class="note">Herramienta estadística personal. Ningún modelo garantiza resultados, y combinar muchas selecciones multiplica el riesgo.</p></div>`);

$("#open-bt").onclick = opens(async () => {
  const [b, usBt, clv] = await Promise.all(["backtest", "backtest_us", "clv"].map(load));
  if (!b) return openModal(`<h3>Rendimiento (backtest)</h3><p>${NO_DATA}</p>`);
  const f3 = (x) => (x == null ? "—" : x.toFixed(3));
  const roi = (x) => (x?.roi == null ? "—" : `${evTxt(x.roi)} (${x.bets.toLocaleString("es")} apuestas)`);
  const lab = { corners: "Córners", cards: "Tarjetas", sot: "Tiros al arco" };
  openModal(`<div class="prose"><h3>Rendimiento (backtest)</h3>
  <p class="note">Cada partido pasado se predijo solo con datos anteriores a él. ${b.n.toLocaleString("es")} partidos de 1X2. Menor log-loss = mejor predicción.</p>
  <h4>1X2: modelo vs mercado</h4>
  <div class="kv"><span>Modelo</span><span>${f3(b.total.ll_model)}</span></div>
  <div class="kv"><span>Mercado (apertura, sin margen)</span><span>${f3(b.total.ll_open)}</span></div>
  <div class="kv"><span>Mercado (cierre)</span><span>${f3(b.total.ll_close)}</span></div>
  <h4>Apostando value 1X2 (ROI)</h4>
  <div class="kv"><span>Modelo 35% + mercado, cuota promedio</span><span>${roi(b.strategy.modelo_35_prom)}</span></div>
  <div class="kv"><span>Solo mercado, cuota promedio</span><span>${roi(b.strategy.mercado_prom)}</span></div>
  <div class="kv"><span>Solo mercado, mejor cuota entre casas</span><span>${roi(b.strategy.mercado_mejor)}</span></div>
  <h4>Estadísticas (vs promedio de la liga)</h4>
  ${Object.entries(b.stats).map(([k, v]) => `<div class="kv"><span>${lab[k] || k} más de ${v.line}</span><span>modelo ${f3(v.ll_best)} · liga ${f3(v.ll_base)}</span></div>`).join("")}
  <h4>Por liga (1X2)</h4>
  <div class="scroll"><table><tr><th>Liga</th><th class="r">Partidos</th><th class="r">Modelo</th><th class="r">Mercado</th><th class="r">Peso</th></tr>
  ${b.leagues.map((l) => `<tr><td>${esc(l.name)}</td><td class="r">${l.n}</td><td class="r">${f3(l.ll_model)}</td><td class="r">${f3(l.ll_market)}</td><td class="r">${Math.round(l.weight * 100)}%</td></tr>`).join("")}</table></div>
  ${usBt ? `<h4>NBA, NFL, NHL y MLB contra la cuota de cierre</h4>
  <div class="scroll"><table><tr><th>Deporte</th><th class="r">Partidos</th><th class="r">Modelo</th><th class="r">Mercado</th><th class="r">Peso óptimo</th><th class="r">Totales mod./merc.</th></tr>
  ${Object.entries(usBt.sports).filter(([, v]) => v.n).map(([k, v]) => `<tr><td>${k.toUpperCase()}${v.ll_model_base != null && Math.abs(v.ll_model_base - v.ll_model) > 1e-4 ? `<br><span class="note">sin titular ${f3(v.ll_model_base)}</span>` : ""}</td><td class="r">${v.n}</td><td class="r">${f3(v.ll_model)}</td><td class="r">${f3(v.ll_market)}</td><td class="r">${Math.round(v.weight_ml * 100)}%</td><td class="r">${f3(v.ll_tot_model)} / ${f3(v.ll_tot_market)}</td></tr>`).join("")}</table></div>` : ""}
  ${usBt ? `<p class="note">El peso óptimo se aplica solo con 150 partidos o más (la NBA usa dos temporadas). Menor log-loss = mejor; el mercado (DraftKings al cierre) sigue ganando en todos.</p>` : ""}
  ${clv ? `<h4>Valor de cierre (CLV) de los picks publicados</h4>
  <div class="kv"><span>Picks ya cerrados</span><span>${clv.n}${clv.pending ? ` · ${clv.pending} pendientes` : ""}</span></div>
  ${clv.n ? `<div class="kv"><span>CLV medio</span><span class="${evCls(clv.mean)}">${evTxt(clv.mean)}</span></div><div class="kv"><span>Le ganan a la cuota de cierre</span><span>${pct(clv.pos, 0)}</span></div>` : ""}
  <p class="note">CLV = cuota publicada × probabilidad del mercado al cierre − 1. Positivo y sostenido = value real. De cada partido y equipo cuenta solo el primer pick. Con pocas decenas de picks todavía es ruido.</p>` : ""}
  <p class="note">Actualizado ${esc(b.updated.slice(0, 16).replace("T", " "))}</p></div>`);
});

// ---------- mis apuestas («La aposté»): solo en este navegador ----------
const evKey = (vkey, when) => `${vkey}|${String(when).slice(0, 16)}`;
const legFromServer = (l) => ({ evKey: evKey(`${l.sport}|${l.event}`, l.when), logos: l.logos, event: l.event, label: `${l.pick} (${l.market})`, spec: l.spec, p: l.prob, when: l.when, tier: tierOf(l) });
const lineOf = (label) => parseFloat(String(label).match(/[-+]?\d+(\.\d+)?(?!.*\d)/)?.[0]);
function specFor(key, label, ev) {
  const [kind, ...rest] = key.split(":"), k = rest.join(":");
  if (kind === "g") {
    if (["1", "X", "2", "1X", "X2", "12"].includes(k)) return { t: "res", k };
    if (k === "hs") return { t: "score", k: "home_scores" };
    if (k === "as") return { t: "score", k: "away_scores" };
    if (k === "btts" || k === "nbtts") return { t: "score", k };
    if (k === "h2" || k === "a2") return { t: "ou", stat: "goals", side: k === "h2" ? "home" : "away", line: 1.5, over: true };
    if (k.startsWith("cs:")) { const [h, a] = k.slice(3).split("-").map(Number); return { t: "cs", h, a }; }
    if (k[0] === "o" || k[0] === "u") return { t: "ou", stat: "goals", side: "total", line: +k.slice(1), over: k[0] === "o" };
  }
  if (kind === "s") {
    const [st, who, ol] = rest;
    return { t: "ou", stat: st, side: who === "Total" ? "total" : who === ev.home ? "home" : "away", line: +ol.slice(1), over: ol[0] === "o" };
  }
  if (kind === "n") {
    if (k === "mlh" || k === "mla") return { t: "ml", side: k === "mlh" ? "home" : "away" };
    if (k === "sph" || k === "spa") return { t: "spread", side: k === "sph" ? "home" : "away", line: lineOf(label) };
    if (k === "ov" || k === "un") return { t: "ou", stat: "points", side: "total", line: lineOf(label), over: k === "ov" };
  }
  if (kind === "t" && (k === "w1" || k === "w2")) return { t: "tml", p: k === "w1" ? 0 : 1 };
  return null; // se liquida a mano
}
function evalSpec(sp, r) {
  if (!sp || !r) return null;
  const cmp = (v, line, over) => (v == null ? "void" : v === line ? "void" : (v > line) === over ? "won" : "lost");
  if (sp.t === "prop") return r.props?.[`${sp.pid}|${sp.stat}|${sp.line}|${sp.over ? "mas" : "menos"}`] || (r.box?.[sp.pid] ? cmp(r.box[sp.pid][sp.stat] || 0, sp.line, sp.over) : null);
  if (sp.t === "tml") return r.ret ? "void" : r.winner === sp.p ? "won" : "lost";
  const hs = r.hs, as = r.as;
  if (hs == null) return null;
  switch (sp.t) {
    case "res": return ({ 1: hs > as, X: hs === as, 2: hs < as, "1X": hs >= as, X2: hs <= as, 12: hs !== as })[sp.k] ? "won" : "lost";
    case "score": return ({ home_scores: hs > 0, away_scores: as > 0, btts: hs > 0 && as > 0, nbtts: !(hs > 0 && as > 0) })[sp.k] ? "won" : "lost";
    case "cs": return hs === sp.h && as === sp.a ? "won" : "lost";
    case "ml": return hs === as ? "void" : (hs > as) === (sp.side === "home") ? "won" : "lost";
    case "spread": { const d = (sp.side === "home" ? hs - as : as - hs) + sp.line; return d === 0 ? "void" : d > 0 ? "won" : "lost"; }
    case "ou": {
      if (sp.stat === "goals" || sp.stat === "points") return cmp({ total: hs + as, home: hs, away: as }[sp.side], sp.line, sp.over);
      const st = r.stats?.[sp.stat]; if (!st || st[0] == null || st[1] == null) return null;
      return cmp({ total: st[0] + st[1], home: st[0], away: st[1] }[sp.side], sp.line, sp.over);
    }
  }
  return null;
}
// ---------- marcadores en vivo ----------
// Mientras se juega, la página pregunta ella misma (data/live.json dice dónde está cada partido), sin esperar a la siguiente
// actualización: a ESPN y, en las ligas que ESPN no tiene, a TheSportsDB. Mismas reglas que el servidor (src/history.py).
const LIVE = {}; // clave del partido -> lo último que dijo su fuente
const ORD = ["", "1.er", "2.º", "3.er", "4.º"];
function liveTxt(path, { type: t, period: p, displayClock: k = "" }) {
  const n = t.name || "", sp = path.split("/")[0], clk = /^[\d.]+$/.test(k) ? `${k} s` : esc(k);
  if (/POSTPONED/.test(n)) return "aplazado";
  if (/CANCELED|FORFEIT/.test(n)) return "cancelado";
  if (/SUSPENDED|ABANDONED/.test(n)) return "suspendido";
  if (t.state === "pre") return "por empezar";
  if (t.completed) return "final";
  if (/DELAY/.test(n)) return "interrumpido";
  if (/HALFTIME/.test(n)) return "descanso";
  if (sp === "soccer") return /SHOOTOUT/.test(n) ? "penales" : esc(k.replace(/^0'?$/, "").replace(/'\+(?=\d)/, "+")) || "en juego"; // sin reloj en alguna liga pequeña
  if (sp === "baseball") return `${p}.ª entrada`;
  const ice = sp === "hockey", u = ice ? "periodo" : "cuarto";
  if (/shootout|\bSO\b/i.test(t.detail)) return "penales";
  if (p > (ice ? 3 : 4)) return `prórroga ${clk}`;
  return /END_PERIOD/.test(n) || /^0?0:00$|^0\.0$/.test(k) ? `fin del ${ORD[p]} ${u}` : `${ORD[p]} ${u} ${clk}`;
}
const COUNTS = { corners: "wonCorners", shots: "totalShots", sot: "shotsOnTarget", fouls: "foulsCommitted" };
// { txt, on: en juego, end: terminado, over: ya vale para liquidar, et: hubo prórroga, pts: marcador, hs, as: el de los 90 minutos, stats }
function readLive(path, j) {
  const c = j?.competitions?.[0], s = c?.status || j?.status, t = s?.type;
  const T = ["home", "away"].map((h) => c?.competitors?.find((x) => x.homeAway === h));
  if (!t?.state || !T[0] || !T[1]) return null;
  const soccer = path.startsWith("soccer/"), et = soccer && (s.period > 2 || /_(AET|PEN)$/.test(t.name));
  const end = !!t.completed && !/CANCEL|POSTPON|ABANDON|SUSPEND|FORFEIT/.test(t.name); // cancelado o suspendido no es terminado
  const r = { txt: liveTxt(path, s), on: t.state === "in", end, over: end || et, et, hs: null, as: null, stats: {} };
  if (path.startsWith("basketball/") && t.name === "STATUS_IN_PROGRESS") { // a veces ESPN deja el reloj parado y el marcador sigue: se dice solo el cuarto
    const p = Math.max(s.period, ...T.map((x) => x.linescores?.length || 0)), q = T.reduce((a, x) => a + (x.linescores?.[p - 1]?.value || 0), 0);
    if (p > s.period || q > 8 + ((p > 4 ? 300 : 720) - s.clock) / 4) r.txt = p > 4 ? "prórroga" : `${ORD[p]} cuarto`;
  }
  const pts = T.map((x) => parseInt(x.score, 10)), det = c.details || [], who = (d) => T.findIndex((x) => x.team?.id === d.team?.id);
  if ((!r.on && !r.end) || pts.some(isNaN)) return r;
  r.pts = pts;
  if (et) { // las casas liquidan a los 90 minutos: se quitan los goles del 91 en adelante; si el detalle no cuadra, no se sabe
    const all = [0, 0], late = [0, 0];
    for (const d of det.filter((x) => x.scoringPlay && !x.shootout)) {
      const i = who(d), m = parseInt(d.clock?.displayValue, 10);
      if (i < 0 || isNaN(m)) return r;
      all[i]++; if (m > 90) late[i]++;
    }
    if (all[0] === pts[0] && all[1] === pts[1]) [r.hs, r.as] = [pts[0] - late[0], pts[1] - late[1]];
    return r;
  }
  [r.hs, r.as] = pts;
  if (soccer) {
    const count = (k) => T.map((x) => parseFloat(x.statistics?.find((y) => y.name === COUNTS[k])?.displayValue));
    const seen = count("shots").reduce((a, b) => a + b, 0) > 0; // sin tiros contados, ESPN no lleva las estadísticas de este partido
    for (const k in COUNTS) { const v = count(k); if (seen && v[0] + v[1] > 0) r.stats[k] = v; }
    const cards = [0, 1].map((i) => det.filter((d) => who(d) === i && /^(Yellow|Red|Yellow Red) Card$/.test(d.type?.text)).length);
    if (cards[0] + cards[1]) r.stats.cards = cards;
  }
  return r;
}
// TheSportsDB solo da el marcador y la parte del partido. En la prórroga ya no dice cómo iba a los 90 minutos.
// El minuto se saca de la hora prevista y por eso lleva «~»: en 38 partidos de los que se sabe la hora de verdad, el primer
// tiempo empezó 1 minuto después (9 de cada 10, menos de 3) y el segundo, a los 64 (8 de cada 10, entre 62 y 68)
const HALF = { "1H": [0.7, 0], "2H": [64.4, 45] };
const minute = (m, base) => (m > 45 ? `${base + 45}+'` : `~${base + Math.max(1, Math.ceil(m))}'`);
const SDB = { NS: "por empezar", "NOT STARTED": "por empezar", TBD: "por empezar", HT: "descanso", LIVE: "en juego", INT: "interrumpido",
  SUSP: "suspendido", ABD: "suspendido", ABANDONED: "suspendido", PST: "aplazado", POSTPONED: "aplazado", CANC: "cancelado", CANCELLED: "cancelado",
  ET: "prórroga", BT: "prórroga", P: "penales", FT: "final", "MATCH FINISHED": "final", AET: "final", PEN: "final", AP: "final" };
function readSdb(j) {
  const e = j?.events?.[0], st = String(e?.strStatus ?? "").trim().toUpperCase(), min = (Date.now() - Date.parse(`${e?.strTimestamp}Z`)) / 6e4;
  // a veces se queda parado: sigue «por empezar» o en una parte que ya tuvo que acabar. El marcador es el último que dio
  const old = min > { NS: 15, "NOT STARTED": 15, TBD: 15, "1H": 65, HT: 80, "2H": 130 }[st], half = HALF[st], txt = old ? "en juego" : half ? minute(min - half[0], half[1]) : SDB[st];
  if (!txt) return null;
  const et = /^(ET|BT|P|AET|PEN|AP)$/.test(st), end = txt === "final", on = old || /^([12]H|HT|LIVE|INT|ET|BT|P)$/.test(st);
  const pts = [e.intHomeScore, e.intAwayScore].map((v) => (/^\d{1,2}$/.test(v) ? +v : null)), ok = (on || end) && !et && !pts.includes(null);
  return { txt, on, old, end, over: end || et, et, pts: (on || end) && !pts.includes(null) ? pts : null, hs: ok ? pts[0] : null, as: ok ? pts[1] : null, stats: {} };
}
// Lo que lleva cada jugador en el informe de ESPN, con las mismas cuentas que src/props.py
function readBox(path, j) {
  if (!Array.isArray(j?.boxscore?.players)) return null;
  const out = {}, nfl = path === "football/nfl", n = (v) => parseFloat(String(v).split("-")[0]) || 0;
  for (const t of j.boxscore.players) for (const g of t.statistics || []) for (const a of g.athletes || []) {
    if (!a.stats?.length || !a.athlete?.id) continue;
    const v = Object.fromEntries((g.keys || []).map((k, i) => [k, a.stats[i]])), s = (out[a.athlete.id] ??= {});
    if (!nfl) Object.assign(s, g.name === "goalies" ? { saves: n(v.saves), on: v.timeOnIce } : { goals: n(v.goals), ast: n(v.assists), pts: n(v.goals) + n(v.assists), sog: n(v.shotsTotal), blk: n(v.blockedShots), hits: n(v.hits), on: v.timeOnIce });
    else if (g.name === "passing") { const [c, att] = String(v["completions/passingAttempts"] || "0/0").split("/"); Object.assign(s, { pass_yds: n(v.passingYards), pass_td: n(v.passingTouchdowns), cmp: n(c), pass_att: n(att) }); }
    else if (g.name === "rushing") Object.assign(s, { rush_yds: n(v.rushingYards), rush_att: n(v.rushingAttempts), rush_td: n(v.rushingTouchdowns) });
    else if (g.name === "receiving") Object.assign(s, { rec: n(v.receptions), rec_yds: n(v.receivingYards), rec_td: n(v.receivingTouchdowns), tgt: n(v.receivingTargets) });
  }
  for (const [id, s] of Object.entries(out)) {
    if (nfl ? !(s.pass_att || s.rush_att || s.tgt || s.rec) : !/[1-9]/.test(s.on)) delete out[id]; // no jugó: lo decide el servidor
    else if (nfl) Object.assign(s, { rr_yds: (s.rush_yds || 0) + (s.rec_yds || 0), td: (s.rush_td || 0) + (s.rec_td || 0) });
  }
  return out;
}
// Resultado de una selección con lo que se sabe: al terminar, o antes si ya no puede cambiar (línea superada, gol marcado…)
function decided(sp, r) {
  if (!sp || !r) return null;
  const x = evalSpec(sp, r);
  if (r.over) return x;
  if (r.hs == null) return null;
  if (sp.t === "cs") return r.hs > sp.h || r.as > sp.a ? "lost" : null;
  if (sp.t === "score") return x === (sp.k === "nbtts" ? "lost" : "won") ? x : null;
  if (sp.t === "ou" || sp.t === "prop") return x === (sp.over ? "won" : "lost") ? x : null;
  return null;
}
// Busca un partido por su clave; si le cambiaron la hora, vale el mismo partido más cercano
function byKey(o, key) {
  if (!o || o[key]) return o?.[key];
  const cut = key.lastIndexOf("|") + 1, pre = key.slice(0, cut), far = (k) => Math.abs(Date.parse(k.slice(cut)) - Date.parse(key.slice(cut)));
  const k = Object.keys(o).filter((x) => x.startsWith(pre) && far(x) <= (pre.includes(" @ ") ? 12 : 36) * 36e5).sort((a, b) => far(a) - far(b))[0];
  return k && o[k];
}
const legKey = (l) => l.evKey || evKey(`${l.sport}|${l.event}`, l.when);
const pair = (l, r) => (r?.hs == null ? null : String(l.event).includes(" @ ") ? [r.as, r.hs] : [r.hs, r.as]); // en el orden del nombre del partido
const UNIT = { corners: ["córner", "córners"], cards: ["tarjeta", "tarjetas"], sot: ["tiro al arco", "tiros al arco"], shots: ["tiro", "tiros"], fouls: ["falta", "faltas"] };
// Cómo va una pata ahora mismo: resultado (guardado o en directo), marcador, dato de la selección y momento del partido
function legNow(l) {
  const r = LIVE[legKey(l)], sp = l.spec, res = l.result || decided(sp, r), on = started(l.when), h = (Date.now() - Date.parse(l.when)) / 36e5;
  const st = r?.stats[sp?.stat], v = l.val ?? (sp?.t === "prop" ? r?.box?.[sp.pid]?.[sp.stat] : st && sp.t === "ou" ? { total: st[0] + st[1], home: st[0], away: st[1] }[sp.side] : null);
  const val = v == null ? "" : sp?.t === "prop" ? `${r?.on && !l.result ? "lleva" : "hizo"} ${v}` : UNIT[sp?.stat] ? `${v} ${UNIT[sp.stat][v === 1 ? 0 : 1]}` : "";
  const end = l.et || r?.et ? "final (90')" : "final";
  const txt = l.result ? (l.result === "void" ? "nula" : end) : !on ? `${dayTag(l.when)} ${hhmm(l.when)}` : !sp ? "márcala tú" : r ? (r.over ? (res ? end : "falta el dato") : r.txt) : h < 2.5 ? "en juego" : "esperando resultado";
  // decidida con el partido en juego: se cierra ya, aunque el marcador siga
  const early = !l.result && res && !r.over ? { won: `<b class="pos">ya ganada</b>`, lost: `<b class="neg">ya perdida</b>` }[res] || "" : "";
  return { res, score: l.score || pair(l, r), val, txt, early, live: !l.result && !!sp && on && (r ? r.on && !r.over : h < 2.5), icon: res ? RES[res] : !on || sp ? RES.pending : RES.manual };
}
// Cómo va una apuesta entera: { st, txt, cls }
function comboNow(legs, status) {
  const rs = legs.map((l) => legNow(l).res), won = rs.filter((x) => x === "won").length;
  const st = status && status !== "pending" ? status : rs.includes("lost") ? "lost" : !rs.every(Boolean) ? "pending" : won ? "won" : "void";
  const txt = { won: "ganada", lost: "perdida", void: "nula" }[st] || (!legs.some((l) => started(l.when)) ? "pendiente" : legs.length > 1 && won ? `${won} de ${legs.length} ${won > 1 ? "acertadas" : "acertada"}` : legs.some((l) => legNow(l).live) ? "en juego" : "pendiente");
  return { st, txt, cls: st === "won" ? "pos" : st === "lost" ? "neg" : "" };
}
// Registro pendiente que los marcadores en directo ya decidieron, con su ganancia (las mismas cuentas que src/history.py)
function liveDone(e) {
  if (e.status !== "pending") return e;
  const { st } = comboNow(e.legs, e.status), won = e.legs.filter((l) => legNow(l).res === "won");
  if (st === "pending") return e;
  const odds = won.length === e.legs.length ? e.odds : won.reduce((a, l) => a * (l.odds || e.odds ** (1 / e.legs.length)), 1);
  return { ...e, status: st, profit: st === "lost" ? -1 : odds - 1 };
}
const vkeyOf = (l) => (l.sport ? `${l.sport}|${l.event}` : l.evKey.slice(0, l.evKey.lastIndexOf("|")));
function legLogos(l) {
  const k = vkeyOf(l), e = !l.logos && S.events.find((x) => x.vkey === k);
  const lg = l.logos || (e && (e.homeLogo || e.awayLogo) ? (l.event.includes(" @ ") ? [e.awayLogo, e.homeLogo] : [e.homeLogo, e.awayLogo]) : null);
  return lg && k.startsWith("Tenis|") ? lg.map((u) => u || "-") : lg;
}
const sides = (l) => String(l.event).split(/ @ | vs /);
const pickTxt = (l) => (l.pick && l.market === "Ganador" && !/^Gana /.test(l.pick) ? `Gana ${l.pick}` : l.pick || l.label);
// De dónde sale la probabilidad: 1 = modelo y cuotas del mercado, 2 = solo el modelo, 0 = no se sabe (apuestas armadas a mano)
const tierOf = (l) => l.tier || (l.mkt_prob != null || /^mercado/.test(l.src) ? 1 : l.src ? 2 : 0);
const TAGS = ["", `<span class="tag mm">mercado + modelo</span>`, `<span class="tag sm">solo modelo</span>`];
const tag = (l) => TAGS[tierOf(l)] || "";
const pickHtml = (l) => `${isProp(l) ? face(headshot(vkeyOf(l).split("|")[0].toLowerCase(), l.spec.pid), pickTxt(l).split(" más de ")[0]) : ""}<b>${esc(pickTxt(l))}</b>`;
// pata grande (combinada del día): selección con sus números y los dos equipos con su marcador
function legCard(l, nums) {
  const n = legNow(l), lg = legLogos(l);
  return `<div class="leg"><span class="leg-i">${n.icon}</span><div class="leg-p">${pickHtml(l)}${tag(l)}</div>${nums}
    <div class="leg-g">${sides(l).map((t, i) => `<div class="ev-team">${logo(lg?.[i], t)}<span title="${esc(t)}">${esc(t)}</span>${n.score ? `<b class="num${n.live ? " live" : ""}">${n.score[i]}</b>` : ""}</div>`).join("")}</div>
    <span class="leg-s${n.live ? " live" : ""}">${[n.early, minHtml(n.txt), n.val].filter(Boolean).join("<br>")}</span></div>`;
}
// pata en una línea (Historial, Mis apuestas, Guía…)
function legLine(l, right = "", market = "") {
  const n = legNow(l), lg = legLogos(l), [a, b] = sides(l), how = [n.early, n.res && n.txt === "final" ? "" : n.txt, n.val].filter(Boolean).join(" · "), img = (i) => (lg ? logo(lg[i], i ? b : a) : "");
  return `<div class="ll"><span class="leg-i">${n.icon}</span><div>${pickHtml(l)}${market && market !== "Ganador" ? ` <span class="note">${esc(market)}</span>` : ""}&ensp;${tag(l)}<div class="ll-g">${img(0)}<span>${esc(a)}</span>${b == null ? "" : `${n.score ? `<b class="num">${n.score.join(" – ")}</b>` : `<i>${l.event.includes(" @ ") ? "@" : "–"}</i>`}<span>${esc(b)}</span>${img(1)}`}${how ? `<span class="${n.live ? "live" : "ll-s"}">${how}</span>` : ""}</div></div><span class="num">${right}</span></div>`;
}
const dailyCombos = () => { const d = S.data.picks?.daily; return [d, d?.all, d?.multi].flatMap((x) => [x?.best, x?.prev]).filter(Boolean); };
const live = { ix: null, at: 0, busy: false, wait: {}, last: {}, sdb: [] };
const getJson = async (url) => { const r = await fetch(url, { signal: AbortSignal.timeout?.(15000) }); return r.ok ? r.json() : null; };
const isProp = (l) => l.spec?.t === "prop";
// TheSportsDB corta al que pregunta más de diez veces por minuto: ocho como mucho, y cada partido una vez
function sdbTurn(k) {
  const t = Date.now();
  live.sdb = live.sdb.filter((x) => x > t - 6e4);
  if (live.sdb.length > 7 || live.last[k] > t - 45e3) return false;
  live.sdb.push(live.last[k] = t);
  return true;
}
const espnTurn = (k) => (live.last[k] > Date.now() - 4e4 ? false : (live.last[k] = Date.now()));
function saveLive(k, x) {
  const old = LIVE[k];
  if (!x.box && old?.box) x.box = old.box;
  // en la prórroga, si la fuente no dice cómo iba a los 90 minutos, sigue valiendo lo que ya se había visto antes
  LIVE[k] = x.et && x.hs == null && old?.hs != null ? { ...x, hs: old.hs, as: old.as, over: false, txt: x.end ? "falta el dato" : x.txt } : x;
}
const ESPN_PATH = /^(soccer|basketball|football|hockey|baseball)\/[\w.]+$/;
const etDay = (w) => new Date(w).toLocaleDateString("en-US", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).replace(/(\d+)\/(\d+)\/(\d+)/, "$3$1$2"); // ESPN reparte los partidos por días de Nueva York
// Una consulta que trae muchos partidos: el día de una liga o de todo un deporte (ESPN) o la jornada de una liga (TheSportsDB).
// ids: { id en la fuente: sus claves }. Devuelve [fuente, ¿contestó?, claves encontradas], o null si no toca todavía
async function askMany(q, ids) {
  const [path, x] = q.split("|"), sdb = path === "sdb", src = sdb ? "sdb" : "espn", [lid, round, season] = x.split("/"), got = [];
  if (Date.now() < live.wait[src] || !(sdb ? sdbTurn(q) : espnTurn(q))) return null;
  try {
    const j = await getJson(sdb ? `https://www.thesportsdb.com/api/v1/json/123/eventsround.php?id=${lid}&r=${round}&s=${season}&t=${Math.floor(Date.now() / 3e4)}`
      : `https://site.api.espn.com/apis/site/v2/sports/${path}/scoreboard?dates=${x}&limit=400`);
    for (const e of j.events) {
      const ks = ids[sdb ? e?.idEvent : e?.id], y = ks && attempt(() => (sdb ? readSdb({ events: [e] }) : readLive(path, e)));
      if (y) for (const k of ks) { saveLive(k, { ...y }); got.push(k); }
    }
    return [src, true, got];
  } catch { return [src, false, got]; }
}
// Pregunta por un partido. Devuelve [fuente, ¿contestó?, claves encontradas], o null si no había a quién preguntar o no toca todavía
async function askLive(k, legs) {
  const [path, id] = [].concat(byKey(live.ix, k) || []), sdb = path === "sdb", src = sdb ? "sdb" : "espn";
  if (!/^\d+$/.test(id) || !(sdb || ESPN_PATH.test(path)) || Date.now() < live.wait[src] || !(sdb ? sdbTurn(k) : espnTurn(k))) return null;
  const espn = `https://site.api.espn.com/apis/site/v2/sports/${path}/`;
  try {
    const box = !sdb && legs.some(isProp) && getJson(`${espn}summary?event=${id}`).then((j) => readBox(path, j)).catch(() => null);
    // sin «t» pueden devolver una copia guardada de hace rato
    const x = sdb ? readSdb(await getJson(`https://www.thesportsdb.com/api/v1/json/123/lookupevent.php?id=${id}&t=${Math.floor(Date.now() / 3e4)}`)) : readLive(path, await getJson(`${espn}scoreboard/${id}`));
    if (!x) return [src, false, []];
    if (box) x.box = await box;
    saveLive(k, x);
    return [src, true, [k]];
  } catch { return [src, false, []]; }
}
// Pregunta solo por los partidos empezados de lo que se está viendo: combinadas del día, la ventana abierta (S.watch) y la lista
async function liveTick() {
  if (document.hidden) return;
  if (live.busy) { live.again = true; return; }
  const want = {}, at = {}; // partido -> sus patas sin resultado (ninguna si solo está en la lista) y su hora
  for (const l of [...dailyCombos().flatMap((c) => c.legs), ...(S.watch?.() || [])]) {
    if (l.when && started(l.when) && !l.result && Date.parse(l.when) > Date.now() - 4 * 864e5) { (want[legKey(l)] ??= []).push(l); at[legKey(l)] = l.when; }
  }
  for (const e of S.events) if ((inTab(e) || find.on?.has(e.id)) && started(e.when) && !e.raw?.time_tbd && Date.parse(e.when) > Date.now() - 12 * 36e5) { want[e.key] ??= []; at[e.key] ??= e.when; }
  const last = (k) => live.last[k] || 0, over = (r) => r?.end || /^(aplazado|cancelado)$/.test(r?.txt);
  const keys = Object.keys(want).filter((k) => (want[k].length ? !LIVE[k]?.end || (!LIVE[k].box && want[k].some(isProp)) : !over(LIVE[k])));
  if (!keys.length) return paintList();
  live.busy = true;
  try {
    if (!live.ix || Date.now() - live.at > 3 * 36e5) {
      const ix = await load("live");
      if (ix) live.at = Date.now(); // si no se pudo leer, se vuelve a intentar a la siguiente
      live.ix = ix || live.ix || {};
    }
    // primero, las consultas que traen muchos partidos de una vez; si hay más de tres ligas de fútbol, una sola con todas
    const src = Object.fromEntries(keys.map((k) => [k, [].concat(byKey(live.ix, k) || [])])), many = {};
    const lone = new Set(keys.map((k) => src[k][0]).filter((p) => /^soccer\//.test(p))).size < 4;
    for (const k of keys) {
      const [path, id, round] = src[k], q = want[k].some(isProp) ? "" : path === "sdb" ? /^\d+\/\d+\/[\d-]+$/.test(round) && `sdb|${round}`
        : ESPN_PATH.test(path) && `${lone || !path.startsWith("soccer/") ? path : "soccer/all"}|${etDay(at[k])}`;
      if (q) ((many[q] ??= {})[id] ??= []).push(k);
    }
    const mine = (q) => Object.values(many[q]).flat().some((k) => want[k].length), qs = Object.keys(many).sort((a, b) => mine(b) - mine(a) || last(a) - last(b));
    const sets = await Promise.all(qs.map((q) => askMany(q, many[q]))), found = new Set(sets.flatMap((r) => r?.[2] || []));
    // y después, uno a uno, solo los que hacen falta para liquidar y no vinieron ahí
    const later = new Set(qs.filter((q, i) => !sets[i]).flatMap((q) => Object.values(many[q]).flat())); // su consulta aún no toca
    const rest = keys.filter((k) => want[k].length && !found.has(k) && !later.has(k)).sort((a, b) => last(a) - last(b));
    const got = [...sets, ...(await Promise.all(rest.map((k) => askLive(k, want[k]))))].filter(Boolean);
    if (got.some(([, , ks]) => ks.some((k) => want[k].length))) paintLive();
    for (const s of ["espn", "sdb"]) if (got.some(([n]) => n === s) && !got.some(([n, ok]) => n === s && ok)) live.wait[s] = Date.now() + 5 * 6e4; // no responde: sin insistir
  } finally {
    live.busy = false;
    attempt(paintList);
    if (live.again) { live.again = false; liveTick(); }
  }
}
function paintLive() {
  const box = $("#side-daily"), open = $$("details", box).map((x) => x.open);
  renderDaily(S.data.picks?.daily);
  $$("details", box).forEach((x, i) => (x.open = !!open[i]));
  S.onLive?.();
}
setInterval(liveTick, 60000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) liveTick(); });

// lo que no se entienda no se borra: queda guardado aparte tal como estaba
const loadBets = () => {
  const t = store.get("lj_bets") || "[]";
  let all;
  try { all = JSON.parse(t); } catch { all = null; }
  const ok = (Array.isArray(all) ? all : []).map(cleanBet).filter(Boolean);
  if (ok.length !== all?.length && store.get("lj_bets_rotas") == null) store.set("lj_bets_rotas", t);
  return ok;
};
const saveBets = (b) => store.set("lj_bets", JSON.stringify(b));
function betDialog(legs, prob, odds, house) {
  openModal(`<h3>La aposté</h3>
    ${legs.map((l) => legLine(l)).join("")}
    <div class="kv"><span>Probabilidad del modelo</span><span class="num">${pct(prob)}</span></div>
    <label class="kv"><span>Cuota que te dio tu casa</span><input id="bet-odds" type="text" autocomplete="off" value="${odds ? dec(odds) : ""}" inputmode="decimal"></label>
    <label class="kv"><span>Casa</span><input id="bet-book" type="text" placeholder="ej. Ecuabet" value="${esc(house || store.get("lj_book") || "")}"></label>
    <label class="kv"><span>Unidades</span><input id="bet-units" type="number" step="0.5" min="0.5" value="1"></label>
    <p class="note">Se guarda solo en este navegador (no se publica). Se liquida sola cuando terminan los partidos; lo que no se pueda (p. ej. sets exactos) lo marcas tú en «Mis apuestas».</p>
    <p><button class="btn-sm btn-bet" id="bet-save">Guardar</button></p>`, (el) => {
    $("#bet-save", el).onclick = () => {
      const o = parseOdd($("#bet-odds", el).value);
      if (!o) { toast("Escribe una cuota válida, por ejemplo 1.85"); $("#bet-odds", el).focus(); return; }
      const book = $("#bet-book", el).value.trim(); store.set("lj_book", book);
      const b = loadBets();
      b.unshift({ id: Date.now().toString(36), created: new Date().toISOString(), odds: o, book, units: parseFloat($("#bet-units", el).value) || 1, prob,
        legs: legs.map((l) => ({ evKey: l.evKey, event: l.event, label: l.label, spec: l.spec || null, when: l.when, logos: legLogos(l), ...(l.tier ? { tier: l.tier } : {}) })), status: "pending" });
      if (saveBets(b)) settleBets().then(() => { closeModal(); toast("Guardada en Mis apuestas"); });
    };
  });
}
const pub = { res: null, at: 0 };
async function settleBets() {
  const b = loadBets();
  if (!b.some((x) => x.status === "pending")) return b;
  if (Date.now() - pub.at > 5 * 6e4) { pub.res = (await load("results"))?.results || pub.res || {}; pub.at = Date.now(); }
  for (const x of b) {
    if (x.status !== "pending") continue;
    for (const l of x.legs) {
      if (l.result) continue;
      const r = byKey(pub.res, l.evKey), v = LIVE[l.evKey];
      let res = evalSpec(l.spec, r), from = r;
      // con el partido terminado basta ESPN; los córners, tarjetas y tiros esperan al dato repasado por el servidor
      if (!res && v?.over && !UNIT[l.spec?.stat]) { res = evalSpec(l.spec, v); from = v; }
      if (!res) continue;
      l.result = res;
      const score = pair(l, from);
      if (score) l.score = score;
    }
    const st = x.legs.map((l) => l.result);
    if (st.includes("lost")) x.status = "lost";
    else if (st.every(Boolean)) x.status = st.every((r) => r === "void") ? "void" : "won";
    if (x.status !== "pending") x.settled = new Date().toISOString();
  }
  saveBets(b);
  return b;
}
function betProfit(x) {
  if (x.status === "lost") return -x.units;
  if (x.status !== "won") return 0;
  const n = x.legs.length, voids = x.legs.filter((l) => l.result === "void").length;
  const o = voids ? Math.pow(x.odds, (n - voids) / n) : x.odds; // patas nulas: cuota aproximada sin ellas
  return x.units * (o - 1);
}
// ---------- copia de seguridad: apuestas y cuotas escritas ----------
const BK = "LJ1:";
const backupText = () => JSON.stringify({ app: "linea-justa", v: 1, saved: new Date().toISOString(), bets: loadBets(), odds: loadHouseOdds(), stake: loadStake(), house: loadHouse() });
const toCode = (t) => BK + btoa(Array.from(new TextEncoder().encode(t), (c) => String.fromCharCode(c)).join(""));
const fromCode = (c) => new TextDecoder().decode(Uint8Array.from(atob(c.slice(BK.length).replace(/\s+/g, "")), (x) => x.charCodeAt(0)));
// Lo que llega de fuera se reconstruye campo a campo: nada pasa sin comprobar su tipo
function cleanBet(x) {
  const num = (v, lo, hi) => (typeof v === "number" && v > lo && v <= hi ? v : null);
  const str = (v, n = 160) => (typeof v === "string" ? v.slice(0, n) : "");
  const date = (v) => (typeof v === "string" && !isNaN(Date.parse(v)) ? v : null);
  if (!x || typeof x !== "object" || !/^[a-z0-9]{1,20}$/i.test(x.id) || !num(x.odds, 1, 1e6) || !date(x.created) || !Array.isArray(x.legs) || !x.legs.length || x.legs.length > 30) return null;
  const legs = x.legs.map((l) => ({ evKey: str(l?.evKey), event: str(l?.event), label: str(l?.label), when: date(l?.when),
    spec: l?.spec && typeof l.spec === "object" && !Array.isArray(l.spec) ? l.spec : null, ...(["won", "lost", "void"].includes(l?.result) ? { result: l.result } : {}), ...([1, 2].includes(l?.tier) ? { tier: l.tier } : {}),
    ...(Array.isArray(l?.score) && l.score.length === 2 && l.score.every(Number.isInteger) ? { score: l.score } : {}),
    ...(Array.isArray(l?.logos) && l.logos.length === 2 && l.logos.every((u) => u == null || /^https:\/\/(a\.espncdn\.com|r2\.thesportsdb\.com|[a-z]+\.wikimedia\.org)\/[\w./%(),~-]+$/.test(u)) ? { logos: l.logos } : {}) }));
  return { id: x.id, created: x.created, odds: x.odds, book: str(x.book, 40), units: num(x.units, 0, 1e6) || 1, prob: num(x.prob, 0, 1), legs,
    status: ["pending", "won", "lost", "void"].includes(x.status) ? x.status : "pending", ...(date(x.settled) ? { settled: x.settled } : {}) };
}
function readBackup(text) {
  let d;
  try { const t = text.trim(); d = JSON.parse(t.startsWith(BK) ? fromCode(t) : t); } catch { return null; }
  if (Array.isArray(d)) d = { bets: d }; // copias descargadas antes: solo la lista de apuestas
  if (!d || typeof d !== "object" || !Array.isArray(d.bets)) return null;
  const bets = d.bets.map(cleanBet);
  return { bets: bets.filter(Boolean), bad: bets.filter((b) => !b).length, odds: cleanOdds(d.odds), stake: d.stake > 0 && typeof d.stake === "number" ? d.stake : null, house: d.house };
}
function cleanOdds(all) {
  const odds = {};
  for (const [k, ev] of Object.entries(all && typeof all === "object" ? all : {})) {
    if (isNaN(Date.parse(ev?.when)) || typeof ev.o !== "object") continue;
    const o = {};
    for (const [cell, h] of Object.entries(ev.o || {})) {
      const ok = Object.entries(h || {}).filter(([n, v]) => HOUSES.includes(n) && Array.isArray(v) && v[0] > 1 && v[0] <= 1000 && typeof v[0] === "number" && typeof v[1] === "number");
      if (ok.length) o[cell] = Object.fromEntries(ok.map(([n, v]) => [n, [v[0], v[1]]]));
    }
    if (Object.keys(o).length) odds[k] = { when: ev.when, o };
  }
  return odds;
}
// Une la copia con lo que ya hay: no borra ni duplica; una apuesta ya liquidada gana a la misma pendiente
function mergeBackup(d) {
  const mine = loadBets(), by = new Map(mine.map((b) => [b.id, b]));
  let added = 0, updated = 0;
  for (const b of d.bets) {
    const cur = by.get(b.id);
    if (!cur) { by.set(b.id, b); added++; } else if (cur.status === "pending" && b.status !== "pending") { by.set(b.id, b); updated++; }
  }
  const odds = loadHouseOdds();
  let nOdds = 0;
  for (const [k, ev] of Object.entries(d.odds)) {
    if (Date.parse(ev.when) < Date.now()) continue;
    const cur = (odds[k] = odds[k] || { when: ev.when, o: {} });
    for (const [cell, h] of Object.entries(ev.o)) for (const [house, v] of Object.entries(h)) {
      const c = (cur.o[cell] = cur.o[cell] || {});
      if (!c[house] || c[house][1] < v[1]) { c[house] = v; nOdds++; }
    }
  }
  saveBets([...by.values()].sort((a, b) => Date.parse(b.created) - Date.parse(a.created)));
  store.set("lj_odds", JSON.stringify(odds));
  if (d.stake && store.get("lj_stake") == null) store.set("lj_stake", d.stake);
  if (HOUSES.includes(d.house) && store.get("lj_house") == null) store.set("lj_house", d.house);
  return { added, updated, same: d.bets.length - added - updated, nOdds };
}
// ---------- traspaso con QR o enlace: la copia viaja en la parte «#copia=» de la dirección, que nunca sale del navegador ----------
const LINK = "#copia=";
const b64u = (u8) => btoa(Array.from(u8, (c) => String.fromCharCode(c)).join("")).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const pipe = async (u8, st) => new Uint8Array(await new Response(new Blob([u8]).stream().pipeThrough(st)).arrayBuffer());
// Forma corta de la copia (listas sin nombres de campo y sin lo que se puede deducir) para que el QR quede poco cargado
const ST_K = ["pending", "won", "lost", "void"];
function packBet(b) {
  const t = parseInt(b.id, 36), c = Date.parse(b.created);
  return [b.id, Math.abs(c - t) < 1e6 ? c - t : b.created, b.odds, b.book || 0, b.units, b.prob == null ? 0 : +b.prob.toFixed(4), ST_K.indexOf(b.status), b.settled || 0,
    b.legs.map((l) => {
      const w = l.when || "", cut = l.evKey.lastIndexOf("|"), pre = l.evKey.slice(0, cut), std = l.evKey.slice(cut + 1) === w.slice(0, 16);
      return [std ? pre : l.evKey, std ? w : [w], l.label, l.spec || 0, l.result ? ST_K.indexOf(l.result) : 0, l.event === pre.slice(pre.indexOf("|") + 1) ? 0 : l.event];
    })];
}
function unpackBet(a) {
  const [id, c, odds, book, units, prob, st, settled, legs] = a;
  return { id, created: typeof c === "number" ? new Date(parseInt(id, 36) + c).toISOString() : c, odds, book: book || "", units, prob: prob || null, status: ST_K[st], ...(settled ? { settled } : {}),
    legs: legs.map(([k, w, label, spec, r, ev]) => {
      const std = !Array.isArray(w), when = std ? w : w[0], pre = std ? k : k.slice(0, k.lastIndexOf("|"));
      return { evKey: std ? `${k}|${when.slice(0, 16)}` : k, event: ev || pre.slice(pre.indexOf("|") + 1), label, when, spec: spec || null, ...(r ? { result: ST_K[r] } : {}) };
    }) };
}
const pack = (d) => JSON.stringify([2, d.bets.map(packBet), d.odds, d.stake, d.house]);
function unpack(t) {
  const d = JSON.parse(t);
  if (!Array.isArray(d) || d[0] !== 2) return t;
  return JSON.stringify({ bets: d[1].map((x) => { try { return unpackBet(x); } catch { return null; } }), odds: d[2], stake: d[3], house: d[4] });
}
async function toLink(data) {
  const raw = new TextEncoder().encode(pack(data));
  let code;
  try { code = "z" + b64u(await pipe(raw, new CompressionStream("deflate-raw"))); } catch { code = "t" + b64u(raw); } // navegador antiguo: sin comprimir
  return location.origin + location.pathname + LINK + code;
}
async function fromLink(link) {
  try {
    const c = link.slice(link.indexOf(LINK) + LINK.length).replace(/\s+/g, ""), u8 = unb64u(c.slice(1));
    return unpack(new TextDecoder().decode(c[0] === "z" ? await pipe(u8, new DecompressionStream("deflate-raw")) : u8));
  } catch { return ""; }
}
// Un QR muy cargado no se lee bien: entran las pendientes y las más recientes; el enlace lleva siempre todo
const QR_MAX = 900;
async function qrLink() {
  const all = JSON.parse(backupText()), hasOdds = Object.keys(all.odds).length > 0;
  const order = [...all.bets].sort((a, b) => (b.status === "pending") - (a.status === "pending") || Date.parse(b.created) - Date.parse(a.created));
  const make = (n) => toLink({ ...all, odds: {}, bets: order.slice(0, n) });
  let lo = 0, hi = order.length;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if ((await make(m)).length <= QR_MAX) lo = m; else hi = m - 1; }
  return { url: await make(lo), n: lo, left: order.length - lo, noOdds: hasOdds };
}
const loadQr = () => (window.qrcode ? Promise.resolve() : new Promise((ok, no) => { const s = document.createElement("script"); s.src = "vendor/qrcode.js?v=2.0.4"; s.onload = ok; s.onerror = no; document.head.append(s); }));
const isPhone = () => matchMedia("(pointer: coarse)").matches;
const nBets = (n) => `${n} ${n === 1 ? "apuesta" : "apuestas"}`;
const moveBlock = () => {
  const btns = [`<button class="btn-sm${isPhone() ? "" : " btn-bet"}" id="mv-qr">Pasar al celular (QR)</button>`, `<button class="btn-sm${isPhone() ? " btn-bet" : ""}" id="mv-link">Enviar enlace</button>`];
  return `<div class="row-btns" style="margin-bottom:8px">${(isPhone() ? btns.reverse() : btns).join("")}</div><div id="mv-out" role="status"></div>`;
};
function bindMove(el) {
  const out = $("#mv-out", el);
  if (!out) return;
  $("#mv-qr", el).onclick = async () => {
    if (out.dataset.open) { out.innerHTML = ""; delete out.dataset.open; return; }
    try {
      const [q] = await Promise.all([qrLink(), loadQr()]);
      if (!q.n) throw 0;
      const c = window.qrcode(0, "L"); c.addData(q.url, "Byte"); c.make();
      out.dataset.open = 1;
      out.innerHTML = `<div class="qr">${c.createSvgTag({ cellSize: 4, margin: 16, scalable: true })}</div>
        <p class="note"><b>Abre la cámara del celular y apunta aquí.</b> Toca el enlace que aparece y luego «Agregar». Lleva ${nBets(q.n)}${q.left ? ` (las pendientes y las más recientes; faltan ${q.left}: para pasarlas todas usa «Enviar enlace»)` : ""}${q.noOdds ? ", sin las cuotas que escribiste" : ""}.</p>`;
    } catch { out.innerHTML = `<p class="note warn-note">No pude crear el QR. Usa «Enviar enlace».</p>`; }
  };
  $("#mv-link", el).onclick = async () => {
    delete out.dataset.open;
    const url = await toLink(JSON.parse(backupText()));
    if (isPhone() && navigator.share) {
      try { await navigator.share({ title: "Mis apuestas", url }); return; } catch (e) { if (e?.name === "AbortError") return; }
    }
    try { await navigator.clipboard.writeText(url); out.innerHTML = `<p class="note pos">Enlace copiado. Envíatelo (por ejemplo por WhatsApp) y ábrelo en el otro equipo. Quien lo tenga puede ver tus apuestas.</p>`; }
    catch { out.innerHTML = `<p class="note">Copia este enlace y ábrelo en el otro equipo:</p><textarea rows="3" readonly class="mv-url">${esc(url)}</textarea>`; const t = $("textarea", out); t.focus(); t.select(); }
  };
}
// Al abrir el QR o el enlace en el otro equipo: se enseña lo que llega y no se guarda nada hasta tocar «Agregar»
async function receiveLink() {
  if (!location.hash.startsWith(LINK)) return;
  const link = location.hash;
  history.replaceState(null, "", location.pathname + location.search);
  const d = readBackup(await fromLink(link));
  if (!d || (!d.bets.length && !Object.keys(d.odds).length)) return openModal(`<div class="prose"><h3>Mis apuestas</h3><p>Ese enlace está incompleto o vacío, así que no cambié nada. Vuelve a escanear el QR o envía el enlace otra vez.</p></div>`);
  const have = new Set(loadBets().map((b) => b.id)), fresh = d.bets.filter((b) => !have.has(b.id)), nOdds = Object.keys(d.odds).length;
  openModal(`<div class="prose"><h3>Apuestas de tu otro equipo</h3>
    <p>${fresh.length ? `${fresh.length === 1 ? "Llegó" : "Llegaron"} <b>${nBets(fresh.length)}</b> que no ${fresh.length === 1 ? "está" : "están"} aquí.` : "Las apuestas ya están todas aquí."}${d.bets.length > fresh.length && fresh.length ? ` Otras ${d.bets.length - fresh.length} ya las tenías.` : ""}${nOdds ? ` También trae cuotas que escribiste en ${nOdds} ${nOdds === 1 ? "partido" : "partidos"}.` : ""}</p>
    <div class="hist-list">${fresh.slice(0, 8).map((x) => `<div class="vrow"><div class="t"><span>Cuota ${x.odds}${x.book ? " · " + esc(x.book) : ""} · ${x.units} u</span></div>${x.legs.map((l) => `<div class="m"><span><b>${esc(l.label)}</b> <span class="note">${esc(l.event)}</span></span></div>`).join("")}</div>`).join("")}</div>
    ${fresh.length > 8 ? `<p class="note">Y ${fresh.length - 8} más.</p>` : ""}
    <p class="note">Agrega solo lo que enviaste tú. No se borra ni se duplica nada de lo que ya tienes.</p>
    <div class="row-btns"><button class="btn-sm btn-bet" id="rx-ok">${fresh.length || nOdds ? "Agregar" : "Aceptar"}</button><button class="btn-sm" id="rx-no">Ahora no</button></div></div>`, (el) => {
    $("#rx-no", el).onclick = closeModal;
    $("#rx-ok", el).onclick = async () => { const r = mergeBackup(d); await openBets(); toast(r.added ? `Listo: ${nBets(r.added)} ${r.added === 1 ? "agregada" : "agregadas"}` : "Listo: todo al día"); };
  });
}
window.addEventListener("hashchange", receiveLink);

const backupBlock = () => `<details class="alt"><summary>Copia de seguridad y traspaso a mano</summary>
  <p class="note">Tus apuestas viven solo en este navegador: descarga una copia de vez en cuando por si borras sus datos. Si el QR y el enlace no te sirven, copia el código y pégalo en el otro equipo. No se borra ni se duplica nada. Quien tenga el código puede ver tus apuestas.</p>
  <div class="row-btns"><button class="btn-sm btn-bet" id="bk-copy">Copiar código</button><button class="btn-sm" id="bk-save">Descargar copia</button><button class="btn-sm" id="bk-file">Cargar archivo</button><input type="file" id="bk-in" accept=".json,.txt,application/json,text/plain" hidden></div>
  <textarea id="bk-text" rows="2" placeholder="Pega aquí el código del otro equipo" aria-label="Código de la copia" autocomplete="off" spellcheck="false"></textarea>
  <div class="row-btns"><button class="btn-sm" id="bk-load">Cargar código</button></div></details><div id="bk-msg" class="note" role="status"></div>`;
function bindBackup(el) {
  const msg = (t, bad) => { const m = $("#bk-msg", el); m.textContent = t; m.className = bad ? "note warn-note" : "note pos"; };
  const load = async (text) => {
    const d = readBackup(text.includes(LINK) ? await fromLink(text) : text);
    if (!d || (!d.bets.length && !Object.keys(d.odds).length)) return msg(d && !d.bad ? "Esa copia está vacía: no tiene apuestas ni cuotas." : "No reconozco esa copia. Comprueba que esté completa; no cambié nada.", true);
    const r = mergeBackup(d), n = (k, a, b) => `${k} ${k === 1 ? a : b}`;
    const t = [n(r.added, "apuesta nueva", "apuestas nuevas"), r.updated && n(r.updated, "actualizada", "actualizadas"), r.same && n(r.same, "ya estaba", "ya estaban"), r.nOdds && n(r.nOdds, "cuota agregada", "cuotas agregadas"), d.bad && n(d.bad, "dañada que no cargué", "dañadas que no cargué")].filter(Boolean).join(" · ");
    if (S.sel) $(".tabs button.on")?.click(); // refresca los campos de cuota del partido abierto
    await openBets();
    const m = $("#bk-msg"); m.textContent = `Copia cargada: ${t}.`; m.className = "note pos"; m.scrollIntoView({ block: "center" });
  };
  $("#bk-copy", el).onclick = async () => {
    const code = toCode(backupText());
    try { await navigator.clipboard.writeText(code); msg("Código copiado. Pégalo en «Mis apuestas» del otro equipo."); }
    catch { const t = $("#bk-text", el); t.value = code; t.focus(); t.select(); if (document.execCommand("copy")) { t.value = ""; return msg("Código copiado. Pégalo en «Mis apuestas» del otro equipo."); } msg("No pude copiarlo solo: ya está seleccionado abajo, cópialo a mano.", true); }
  };
  $("#bk-save", el).onclick = () => {
    const a = document.createElement("a"), url = URL.createObjectURL(new Blob([backupText()], { type: "application/json" }));
    a.href = url; a.download = `xpecta99-copia-${new Date().toLocaleDateString("en-CA", { timeZone: TZ })}.json`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    msg("Copia descargada. Para recuperarla usa «Cargar archivo».");
  };
  $("#bk-file", el).onclick = () => $("#bk-in", el).click();
  $("#bk-in", el).onchange = async (x) => { const f = x.target.files[0]; x.target.value = ""; if (!f) return; if (f.size > 5e6) return msg("Ese archivo es demasiado grande para ser una copia.", true); load(await f.text()); };
  $("#bk-load", el).onclick = () => { const t = $("#bk-text", el).value; if (!t.trim()) return msg("Primero pega el código en el cuadro.", true); load(t); };
}
$("#open-bets").onclick = opens(openBets);
async function openBets() {
  const b = await settleBets();
  openModal(`<div class="prose"><h3>Mis apuestas</h3>
    ${b.length ? moveBlock() + stakeInput("Valor de 1 unidad") : ""}
    <div id="bets"></div>
    ${backupBlock()}</div>`, (el) => {
    if (b.length) bindStake(el);
    bindBackup(el);
    bindMove(el);
    fillBets(b);
    S.watch = () => loadBets().filter((x) => x.status === "pending").flatMap((x) => x.legs);
    S.onLive = async () => fillBets(await settleBets());
    liveTick();
  });
}
// una apuesta guardada: cabecera con el resultado, sus patas y la cuota que te dieron
function betCard(x, title, acts = "") {
  const c = comboNow(x.legs, x.status), one = x.legs.length === 1;
  return `<div class="combo"><div class="combo-h"><span>${title}${x.book ? ` · ${esc(x.book)}` : ""} · ${x.units} u</span><b class="${c.cls}">${x.status === "won" || x.status === "lost" ? money(betProfit(x)) : c.txt}</b></div>
      ${x.legs.map((l) => legLine(l, one ? dec(x.odds) : "")).join("")}
      ${one ? "" : `<div class="ll ll-t"><span></span><span>Cuota de la combinada</span><b class="num">${dec(x.odds)}</b></div>`}${acts}</div>`;
}
function fillBets(b) {
  const el = $("#bets");
  if (!el) return;
  if (!b.length) { el.innerHTML = `<div class="empty">Todavía no guardaste apuestas. Usa «La aposté» en la combinada del día, en un pick o en Mi combinada: se liquidan solas.</div>`; return; }
  const open = $$("details", el).map((x) => x.open);
  const done = b.filter((x) => x.status === "won" || x.status === "lost"), won = done.filter((x) => x.status === "won").length;
  const units = done.reduce((a, x) => a + x.units, 0), pnl = done.reduce((a, x) => a + betProfit(x), 0), exp = done.reduce((a, x) => a + (x.prob || 0), 0);
  const by = {};
  done.forEach((x) => { const k = x.book || "Sin casa", v = (by[k] = by[k] || [0, 0]); v[0]++; v[1] += betProfit(x); });
  const mk = (i, st, t) => `<button class="btn-sm" data-mk="${i}:${st}">${t}</button>`;
  el.innerHTML = `${done.length ? `<div class="kv"><span>Resultado</span><b>${money(pnl)}</b></div>
    <div class="kv"><span>Rendimiento (ROI)</span><span class="num ${evCls(pnl)}">${evTxt(pnl / units)}</span></div>
    <div class="kv"><span>Ganadas</span><span class="num">${won} de ${done.length} (${pct(won / done.length, 0)}; se esperaba ${pct(exp / done.length, 0)})</span></div>` : ""}
    ${Object.keys(by).length > 1 ? `<h4>Por casa</h4>${Object.entries(by).map(([k, v]) => `<div class="kv"><span>${esc(k)} · ${nBets(v[0])}</span>${money(v[1])}</div>`).join("")}` : ""}
    ${[["Pendientes", (x) => x.status === "pending"], ["Terminadas", (x) => x.status !== "pending"]].map(([title, is]) => (b.some(is) ? `<h4>${title} (${b.filter(is).length})</h4>` + b.map((x, i) => {
    if (!is(x)) return "";
    // a mano solo hace falta si alguna pata no se puede comprobar o si pasó mucho tiempo sin resultado
    const hand = x.status === "pending" && (x.legs.some((l) => !l.spec) || x.legs.every((l) => l.when && Date.parse(l.when) < Date.now() - 6 * 36e5));
    const acts = `<div class="row-btns">${x.status === "pending" ? mk(i, "won", "Ganada") + mk(i, "lost", "Perdida") + mk(i, "void", "Nula") : mk(i, "pending", "Reabrir")}<button class="btn-sm" data-del="${i}">Borrar</button></div>`;
    return betCard(x, cap(dayTag(x.created)), hand ? acts : `<details class="alt"><summary>${x.status === "pending" ? "Marcar a mano o borrar" : "Reabrir o borrar"}</summary>${acts}</details>`);
  }).join("") : "")).join("")}
    ${b.some((x) => x.legs.some((l) => !l.spec && !l.result)) ? `<p class="note">${RES.manual} = no se puede comprobar sola: mira el resultado y márcala tú.</p>` : ""}`;
  $$("details", el).forEach((x, i) => (x.open = !!open[i]));
  $$("[data-mk]", el).forEach((btn) => (btn.onclick = () => { const [i, st] = btn.dataset.mk.split(":"), bb = loadBets(); bb[+i].status = st; if (st === "pending") bb[+i].legs.forEach((l) => delete l.result); saveBets(bb); openBets(); }));
  $$("[data-del]", el).forEach((btn) => (btn.onclick = () => { if (!confirm("¿Borrar esta apuesta?")) return; const bb = loadBets(); bb.splice(+btn.dataset.del, 1); saveBets(bb); openBets(); }));
}

// ---------- Mis cuotas: todo lo que escribiste de tus casas, con la probabilidad actual ----------
const agoTxt = (t) => { const m = Math.floor((Date.now() - t) / 6e4); return m < 60 ? `hace ${Math.max(m, 1)} min` : `hace ${ageTxt(m)}`; };
// resultados que cubren todo lo que puede pasar en un mercado (claves de pata)
function coverSets(legs) {
  const sets = [["g:1", "g:X", "g:2"], ["g:1X", "g:2"], ["g:X2", "g:1"], ["g:12", "g:X"], ["g:btts", "g:nbtts"], ["n:mlh", "n:mla"], ["n:sph", "n:spa"], ["n:ov", "n:un"], ["t:w1", "t:w2"]];
  for (const l of legs) {
    const m = l.match(/^(g:|t:|s:.*:)o([\d.]+)$/);
    if (m) sets.push([l, `${m[1]}u${m[2]}`]);
  }
  return sets.filter((s) => s.every((l) => legs.includes(l)));
}
function myOdds() {
  const all = loadHouseOdds(), rows = [], arbs = [], lost = [];
  for (const [k, sv] of Object.entries(all)) {
    const mine = Object.entries(sv.o || {}).filter(([, h]) => Object.keys(h).length);
    if (!mine.length || started(sv.when)) continue;
    const e = S.events.find((x) => evKey(x.vkey, x.when) === k);
    const cells = new Map();
    if (e) for (const [name, view] of viewsOf(e)) {
      if (!["Mercados", "Estadísticas"].includes(name)) continue;
      const tmp = document.createElement("div");
      view(tmp, e);
      marketCells(tmp).forEach((c) => cells.set(c.key, c));
    }
    const byLeg = {};
    for (const [key, h] of mine) {
      const c = cells.get(key), odds = Object.entries(h).map(([house, [o, t]]) => ({ house, o, t })).sort((x, y) => y.o - x.o);
      if (!c) { lost.push({ k, key, when: sv.when, ev: k.split("|")[1], odds }); continue; }
      if (c.leg) byLeg[c.leg] = { ...c, odds };
      rows.push({ e, k, c, key, odds, v: houseVerdict(c.p, c.push, odds[0].o, c.soft) });
    }
    for (const set of coverSets(Object.keys(byLeg))) {
      const best = set.map((l) => ({ label: byLeg[l].label, ...byLeg[l].odds[0] }));
      const s = best.reduce((x, y) => x + 1 / y.o, 0);
      if (s < 1 && new Set(best.map((x) => x.house)).size > 1) arbs.push({ e, best, s, gain: 1 / s - 1 });
    }
  }
  rows.sort((x, y) => y.v.ev - x.v.ev);
  arbs.sort((x, y) => y.gain - x.gain);
  return { rows, arbs, lost };
}
function openMyOdds() {
  const { rows, arbs, lost } = myOdds();
  const old = (t) => (Date.now() - t > 3 * 36e5 ? "warn" : "note");
  const when = (w) => `${dayLabel(w)} ${hhmm(w)}`;
  const row = (r, i) => `<div class="vrow mo"><div class="t"><span>${esc(r.e.label)}</span><span>${when(r.e.when)}</span></div>
    <div class="m"><span><b>${esc(r.c.label)}</b> <span class="note">${esc(r.c.title)}</span></span><span class="num">${r.odds[0].o} <span class="note">${esc(r.odds[0].house)}</span> <b class="${r.v.cls}">${evTxt(r.v.ev)}</b></span></div>
    <div class="m"><span class="note">${r.v.cls === "pos" && r.c.soft ? "Solo según el modelo · " : ""}mín ${minOdd(r.c.p, r.c.push)}${r.odds.slice(1).map((x) => ` · ${esc(x.house)} ${x.o}`).join("")}</span><span class="${old(r.odds[0].t)} num">${agoTxt(r.odds[0].t)}</span></div>
    <div class="row-btns"><button class="btn-sm btn-bet" data-bet="${i}">La aposté</button><button class="btn-sm" data-go="${i}">Ver partido</button><button class="btn-sm" data-rmo="${i}">Quitar</button></div></div>`;
  const idx = rows.map((r, i) => [r, i]);
  const sect = (title, note, list, closed) => !list.length ? "" : closed
    ? `<details class="alt"><summary>${title} (${list.length})</summary>${list.map(([r, i]) => row(r, i)).join("")}</details>`
    : `<h4>${title} (${list.length})</h4>${note ? `<p class="note">${note}</p>` : ""}${list.map(([r, i]) => row(r, i)).join("")}`;
  const high = (r) => r.v.ev > MAX_SANE_EV;
  const arbBlock = arbs.length ? `<h4>Arbitraje entre tus casas (${arbs.length})</h4>
    <p class="note">Apostando a todos los resultados cobras lo mismo gane quien gane. Vuelve a mirar las cuotas justo antes: si una baja, deja de funcionar.</p>
    ${arbs.map((a) => `<div class="vrow mo"><div class="t"><span>${esc(a.e.label)}</span><span class="${a.gain > 0.1 ? "warn" : "pos"}">+${pct(a.gain, 2)}</span></div>
      ${a.best.map((b) => `<div class="m"><span><b>${esc(b.label)}</b> <span class="note">${esc(b.house)} · ${agoTxt(b.t)}</span></span><span class="num">${b.o} <span class="note">pon ${(100 / b.o / a.s).toFixed(1)}%</span></span></div>`).join("")}
      ${a.gain > 0.1 ? `<div class="note warn-note">Demasiado alto: revisa que sea el mismo mercado, la misma línea y que no haya un error al escribir.</div>` : ""}</div>`).join("")}` : "";
  openModal(`<div class="prose"><h3>Mis cuotas</h3>
    <p class="note">Las cuotas que escribiste en los partidos, comparadas con la probabilidad de ahora mismo. Se guardan solo en este navegador y se quitan solas cuando empieza el partido.</p>
    ${rows.length || lost.length ? "" : `<div class="empty">Todavía no escribiste cuotas. Abre un partido, elige tu casa en «Comparar con» y escribe la cuota en el mercado que te interese.</div>`}
    ${arbBlock}
    ${sect("Convienen", "", idx.filter(([r]) => r.v.cls === "pos"))}
    ${sect("Para revisar", "Pagan mucho más de lo esperado. Casi siempre es otro mercado, otra línea o una baja reciente.", idx.filter(([r]) => high(r)))}
    ${sect("Muy justas", "", idx.filter(([r]) => r.v.cls === "warn" && !high(r)), true)}
    ${sect("No convienen", "", idx.filter(([r]) => r.v.cls === "neg"), true)}
    ${lost.length ? `<details class="alt"><summary>La línea o el partido cambió (${lost.length})</summary><p class="note">Ese mercado ya no está en la página, así que no puedo compararlo.</p>${lost.map((l, i) => `<div class="vrow mo"><div class="t"><span>${esc(l.ev)}</span><span>${when(l.when)}</span></div><div class="m"><span><b>${esc(l.key.split("|")[1])}</b> <span class="note">${esc(l.key.split("|")[0])}</span></span><span class="num">${l.odds.map((o) => `${o.o} ${esc(o.house)}`).join(" · ")}</span></div><div class="row-btns"><button class="btn-sm" data-rml="${i}">Quitar</button></div></div>`).join("")}</details>` : ""}
    ${rows.length ? `<p class="note">«Hace X h» en amarillo: la cuota tiene más de 3 horas, compruébala otra vez.</p>` : ""}</div>`, (el) => {
    $$("[data-bet]", el).forEach((x) => (x.onclick = () => { const r = rows[+x.dataset.bet], b = r.odds[0];
      betDialog([{ evKey: r.k, event: r.e.label, label: `${r.c.label} (${r.c.title})`, spec: r.c.leg ? specFor(r.c.leg, r.c.label, r.e) : null, when: r.e.when }], r.c.p, b.o, b.house); }));
    $$("[data-go]", el).forEach((x) => (x.onclick = () => { goEvent(rows[+x.dataset.go].e); }));
    const drop = (k, key) => {
      const all = loadHouseOdds();
      all[k].o = Object.fromEntries(Object.entries(all[k].o).filter(([x]) => x !== key));
      store.set("lj_odds", JSON.stringify(all));
      const cur = S.events.find((e) => e.id === S.sel);
      if (cur) $(".tabs button.on")?.click(); // refresca los campos del partido abierto
      openMyOdds();
    };
    $$("[data-rmo]", el).forEach((x) => (x.onclick = () => { const r = rows[+x.dataset.rmo]; drop(r.k, r.key); }));
    $$("[data-rml]", el).forEach((x) => (x.onclick = () => { const l = lost[+x.dataset.rml]; drop(l.k, l.key); }));
  });
}
$("#open-odds").onclick = opens(openMyOdds);

function goEvent(e) {
  closeModal(); S.day = "all"; S.onlyValue = false; $("#only-value").checked = false;
  $$("#day-seg button").forEach((d) => d.classList.toggle("on", d.dataset.day === "all"));
  setSport(e.sport); select(e.id);
  $("#list .ev.sel")?.scrollIntoView({ block: "center" }); // que se vea también en la lista
}

// ---------- buscador ----------
// Busca en todos los deportes a la vez, sin mirar pestañas, filtros ni ligas plegadas: los partidos, ligas y jugadores de estos días y,
// con data/teams.json (se pide al abrirlo), los equipos que no juegan. Al tocar uno de esos, ESPN dice cuándo vuelve a jugar
const LETTER = { ß: "ss", æ: "ae", œ: "oe", ø: "o", ł: "l", đ: "d", ð: "d", þ: "th", ı: "i" };
const plain = (t) => String(t ?? "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f'’`´.]/g, "").replace(/[ßæœøłđðþı]/g, (c) => LETTER[c]).replace(/[^a-z0-9]+/g, " ").trim();
const SPORT_AKA = { nba: "baloncesto basquet basketball", nfl: "futbol americano", nhl: "hockey", mlb: "beisbol baseball", tenis: "tenis" };
const TEAM_PATH = { futbol: "soccer/all", nba: "basketball/nba", nfl: "football/nfl", nhl: "hockey/nhl", mlb: "baseball/mlb" };
const FIND = [["m", "Partidos", 8], ["l", "Ligas", 5], ["e", "Equipos", 6], ["j", "Jugadores", 6]], FIND_MAX = 60; // cuántos de cada grupo se ven de entrada
const find = { teams: null, men: null, ix: null, got: null, on: null, all: new Set(), next: {} };
const findOpen = () => !$("#find").classList.contains("hidden");

// Todo lo que se puede encontrar. w: palabras de su nombre y de sus otros nombres; x: las de su liga, su país o su equipo
function findIndex() {
  const T = find.teams || {}, aka = {}, busy = new Set(), ix = { m: [], l: new Map(), e: [], j: [] }, words = (t) => [...new Set(plain(t.join(" ")).split(" "))].filter(Boolean);
  const item = (names, about, x) => { const n = names.map(plain).filter(Boolean);
    return { ...x, w: words(names), x: words(about), first: n.map((t) => t.replace(/^(a[cs]|a?fc|c[adf]|s[cds]|u[ds]|rc|the) /, "")), ini: n.map((t) => t.split(" ").map((w) => w[0]).join("")) }; };
  for (const s in TEAM_PATH) each(T[s], (t) => { aka[`${s}|${t[0]}`] = [t[1], t[s === "futbol" ? 3 : 2]]; });
  each(S.events, (e) => {
    const two = ["home", "away"].map((s) => {
      const k = `${e.sport}|${e.sport === "futbol" ? /\/soccer\/500\/(\d+)\.png/.exec(e[`${s}Logo`])?.[1] : e.raw[s]}`;
      busy.add(k);
      return [e[s], e.raw[s], ...(aka[k] || [])];
    });
    ix.m.push(item(two.flat(), [e.comp, e.compSub, SPORT_AKA[e.sport]], { e, two: two.map(words) }));
    const k = lgKey(e), lg = ix.l.get(k);
    if (lg) lg.n++; else ix.l.set(k, item([e.comp, SPORT_AKA[e.sport]], [e.compSub], { sport: e.sport, k: `${e.compSub} · ${e.comp}`, name: e.comp, sub: e.compSub, ico: e.compIco, n: 1 }));
    for (const side of ["home", "away"]) {
      const seen = new Set(), man = (name, pic, stats) => { if (!name || seen.has(name)) return; seen.add(name); ix.j.push(item([name], [e[side], e.raw[side]], { e, side, name, pic, stats })); };
      each(e.raw.players?.[side], (p) => man(p.player, headshot(e.sport, p.player_id), p.stats));
      each(find.men?.[e.key]?.[side]?.p, (p) => man(p.n, p.ph, p.x));
      each(e.raw.lineups?.[side]?.who, (p) => man(p[0], p[3]));
    }
  });
  for (const s in TEAM_PATH) each(T[s], (t) => {
    if (busy.has(`${s}|${t[0]}`)) return;
    const lg = s === "futbol" ? T.l[t[2]].slice(0, 2).filter(Boolean) : [SPORT_NAME[s]], file = String(t[0]).toLowerCase();
    ix.e.push(item(aka[`${s}|${t[0]}`], [...lg, SPORT_AKA[s], /femen/i.test(lg) ? "femenino mujeres" : ""], { s, id: t[0], name: t[1], lg: lg.join(" · "),
      logo: s === "futbol" ? (t[4] ? "" : `https://a.espncdn.com/i/teamlogos/soccer/500/${file}.png`) : s === "nba" ? nbaLogo(file) : `https://a.espncdn.com/i/teamlogos/${s}/500/scoreboard/${file}.png` }));
  });
  const done = (x) => started(x.e.when) && !evNow(x.e).on; // los ya jugados, detrás
  ix.m.sort((a, b) => done(a) - done(b) || Date.parse(a.e.when) - Date.parse(b.e.when));
  ix.l = [...ix.l.values()].sort((a, b) => b.n - a.n);
  return ix;
}

// ¿Es casi la misma palabra, o su principio? Una letra de más, de menos o cambiada, o dos cruzadas
const near = (t, w) => t[0] === w[0] && w.length < t.length + 3 && [-1, 0, 1].some((d) => {
  const v = w.slice(0, t.length + d); let i = 0;
  while (i < t.length && t[i] === v[i]) i++;
  const a = t.slice(i), b = v.slice(i);
  return a.slice(1) === b.slice(1) || a.slice(1) === b || a === b.slice(1) || (a[0] === b[1] && a[1] === b[0] && a.slice(2) === b.slice(2));
});
// Cuánto casa una palabra escrita con algo de la lista. 3: así empieza una de su nombre, o son sus iniciales; 2: va por dentro (desde el
// modo 1) o está casi bien escrita (desde el 3); 1: es de su liga, su país o su equipo
const fits = (t, x, mode) => (mode !== 2 && (x.w.some((w) => w.startsWith(t)) || (t.length > 2 && x.ini.includes(t))) ? 3
  : mode && mode !== 2 && t.length > 2 && x.w.some((w) => w.includes(t) || (mode > 2 && t.length > 4 && near(t, w))) ? 2
  : +x.x.some((w) => (t.length > 1 ? w.startsWith(t) : w === t))); // una letra suelta es una palabra entera: «Serie A»
const SMALL = new Set("de del la el los las y e vs v contra en club fc cf afc ac as rc cd ud sd".split(" ")); // no distinguen a nadie
function search(q) {
  const all = plain(q).split(" ").filter(Boolean), main = all.filter((t) => !SMALL.has(t)), whole = main.length ? main : all, long = whole.filter((t) => t.length > 1);
  // como empieza el nombre; por dentro; los equipos de esa liga; sin la letra suelta que se está escribiendo; con una letra mal; y, si no, lo que tenga más palabras de las escritas
  for (const [ts, mode] of [[whole, 0], [whole, 1], [whole, 2], [long, 0], [whole, 3], [whole, 4]]) {
    const part = mode === 4; let best = 0;
    if (!ts.length) continue;
    const got = FIND.map(([k]) => find.ix[k].map((x) => {
      const p = ts.map((t) => fits(t, x, mode)), n = p.filter((v, i) => v > 1 && ts[i].length > (part ? 2 : 1)).length; // palabras de su nombre
      if (part ? !n : p.includes(0) || !(n || k === "l" || (mode === 2 && k === "e"))) return null;
      // «man utd» es un equipo, no el City contra el Newcastle United; «arsenal palace» sí es un partido
      const one = x.two?.some((w) => ts.every((t) => w.some((v) => v.startsWith(t)))) ? 1 : 0;
      best = Math.max(best, part ? n : k === "m" ? one : 0);
      return [x, p.reduce((a, b) => a + b, 0) + x.first.some((f) => f.startsWith(ts.join(" "))), part ? n : one];
    }).filter(Boolean));
    const out = got.map((l, i) => l.filter((r) => (!part && i) || r[2] === best).sort((a, b) => b[1] - a[1]).map((r) => r[0]));
    if (out.some((l) => l.length)) return { out, mode };
  }
  return { out: FIND.map(() => []), mode: 0 };
}

const findRow = (attr, pic, name, sub, right) => `<button class="find-r" ${attr}><span class="find-i">${pic}</span><span class="find-t"><span>${esc(name)}</span><small>${sub}</small></span><small class="find-n">${right}</small></button>`;
const FIND_ROW = {
  m: (r, i, x) => evRow(r.e, x, true),
  l: (r, i) => findRow(`data-l="${i}"`, r.ico.startsWith("<") ? r.ico : esc(r.ico), r.name, esc(r.sub), plural(r.n, "partido", "partidos")),
  e: (r, i) => `${findRow(`data-e="${i}" aria-expanded="false"`, logo(r.logo, r.name), r.name, esc(r.lg), `Cuándo juega<i class="chev">${ico("down")}</i>`)}<div class="find-next" hidden></div>`,
  j: (r, i) => { const e = r.e, n = evNow(e);
    return findRow(`data-j="${i}"`, face(r.pic, r.name), r.name, `${logo(e[`${r.side}Logo`], e[r.side])}${esc(e[r.side])}`, n.on ? '<span class="live">en juego</span>' : started(e.when) ? "jugado" : `${dayTag(e.when)}${e.raw.time_tbd ? "" : ` ${hhmm(e.when)}`}`); },
};
function paintFind() {
  const box = $("#find-list"), q = $("#find-q").value;
  find.got = find.on = null;
  if (plain(q).length < 2) { box.innerHTML = `<p class="find-tip">Busca en todos los deportes a la vez. Vale con el principio del nombre, sin tildes o con el apodo.</p>`; return; }
  const { out, mode } = search(q);
  find.got = Object.fromEntries(FIND.map(([k], i) => [k, out[i]]));
  find.on = new Set(out[0].map((x) => x.e.id));
  box.innerHTML = (mode > 1 ? `<p class="find-tip">${mode === 2 ? "Esa competición no tiene partidos estos días. Algunos de sus equipos:" : "No hay nada escrito así (los jugadores solo salen si juegan estos días). Lo más parecido:"}</p>` : "") + FIND.map(([k, title, top], i) => {
    const list = out[i], all = Math.min(list.length, FIND_MAX), rows = list.slice(0, find.all.has(k) || all < top + 3 ? all : top);
    if (!rows.length) return "";
    const m = k === "m", x = m && rows.some((r) => r.e.p[1]);
    return `<section class="comp${x ? "" : " no-x"}"><div class="comp-top"><div class="comp-h"><span></span><span class="comp-t"><span class="comp-name">${title}</span></span>${m ? (x ? ["1", "X", "2"] : ["1", "2"]).map((t) => `<span class="ev-c" aria-hidden="true">${t}</span>`).join("") : ""}</div></div>
      ${rows.map((r, n) => FIND_ROW[k](r, n, x)).join("")}${rows.length < all ? `<button class="btn-sm find-more" data-more="${k}">Ver ${all - rows.length} más</button>` : ""}</section>`;
  }).join("") || `<p class="find-tip">No encuentro «${esc(q.trim())}». Prueba con otra parte del nombre. Los jugadores y las ligas solo salen si hay partido estos días.${find.teams ? "" : " La lista de equipos no cargó: solo he buscado en los partidos de estos días."}</p>`;
  if (out[0].some((x) => started(x.e.when) && !inTab(x.e))) { clearTimeout(find.t); find.t = setTimeout(liveTick, 500); } // su marcador aún no se estaba pidiendo
}
const readyFind = () => { if (findOpen()) { find.ix = findIndex(); paintFind(); } };
async function openFind() {
  const q = $("#find-q");
  $("#find").classList.remove("hidden");
  q.focus(); q.select(); // lo último que se buscó sigue ahí; al escribir se reemplaza
  readyFind();
  if (!find.teams) load("teams").then((t) => { if (t) { find.teams = t; readyFind(); } });
  if (!find.men) (LAZY.players ??= load("players")).then((f) => { if (f) { find.men = f.m; readyFind(); } else delete LAZY.players; });
}
function closeFind() { $("#find").classList.add("hidden"); find.on = null; $("#open-find").focus({ preventScroll: true }); }

// Los próximos partidos de un equipo que no está en la página
async function askNext(t) {
  const j = await getJson(`https://site.api.espn.com/apis/site/v2/sports/${TEAM_PATH[t.s]}/teams/${encodeURIComponent(t.id)}/schedule?lang=es${t.s === "futbol" ? "&fixture=true" : ""}`), out = [];
  if (!Array.isArray(j?.events)) throw new Error("sin calendario");
  each(j.events, (x) => {
    const c = x.competitions[0], team = (s) => { const { displayName: name, logos } = c.competitors.find((p) => p.homeAway === s).team; return { name, logo: logos?.[0]?.href || "" }; };
    if (c.status?.type?.state === "post" || !(Date.parse(x.date) > Date.now() - 4 * 36e5)) return;
    out.push({ when: x.date, tbd: x.timeValid === false, teams: [team("home"), team("away")],
      lg: t.s === "futbol" ? find.teams.l.find((l) => l[2] === x.league?.slug)?.[1] || x.league?.name : x.seasonType?.type === 2 ? "" : x.seasonType?.name });
  });
  return out.sort((a, b) => Date.parse(a.when) - Date.parse(b.when)).slice(0, 3);
}
async function showNext(b, t) {
  const box = b.nextElementSibling, k = `${t.s}|${t.id}`, open = b.getAttribute("aria-expanded") !== "true";
  b.setAttribute("aria-expanded", open); box.hidden = !open;
  if (!open) return;
  if (!box.innerHTML) box.innerHTML = `<p class="note">Preguntando a ESPN…</p>`;
  try {
    const list = await (find.next[k] ??= askNext(t));
    box.innerHTML = list.map((g) => `<div class="ev"><div class="ev-time num">${started(g.when) ? '<span class="live">en juego</span>' : g.tbd ? '<span title="Hora por confirmar">a conf.</span>' : hhmm(g.when)}<br>${esc(fmt(g.when, { day: "numeric", month: "short" }))}</div>
      <div class="ev-teams">${g.teams.map((x) => `<div class="ev-team">${logo(x.logo, x.name)}<span>${esc(x.name)}</span></div>`).join("")}${g.lg ? `<div class="ev-lg">${esc(g.lg)}</div>` : ""}</div></div>`).join("") || `<p class="note">ESPN no tiene ningún partido programado de este equipo.</p>`;
  } catch { delete find.next[k]; box.innerHTML = `<p class="note">ESPN no contestó. Tócalo otra vez en un momento.</p>`; }
}

function goLeague(l) {
  S.day = "all"; S.onlyValue = $("#only-value").checked = false;
  $$("#day-seg button").forEach((d) => d.classList.toggle("on", d.dataset.day === "all"));
  S.sel = null; setSport(l.sport);
  if (l.sport === "futbol") { S.league = l.k; renderFilter(); renderList(); }
  const h = $$("#list button.comp-h").find((x) => x.dataset.k === l.k); // en tenis hay varios torneos en la misma lista
  if (h && isOff(h)) { fold(h, false, false); foldAll(); }
  const at = h || $(".list-tools");
  window.scrollTo(0, at.getBoundingClientRect().top + window.scrollY - 56);
}
// Su partido, en «Jugadores», con su fila marcada y una estadística que tenga
async function goPlayer({ e, name, stats }) {
  goEvent(e);
  const tab = $$("#detail .tabs button").find((b) => b.textContent === "Jugadores"), draw = async (all) => { S.plAll = all; tab.click(); await S.drawn; return tab.isConnected && $("#d-body tr.sel"); };
  if (!tab) return;
  S.pl = { id: e.id, side: "", by: "mean", up: false, who: name, stat: stats && (e.sport === "nba" ? NBA_STATS : Object.keys(e.sport === "futbol" ? FUT_PL : S.data[e.sport].stat_labels || {})).find((s) => stats[s]) };
  // si no está entre los primeros de la tabla, se abre entera; un titular sin estadísticas solo sale en la alineación
  const row = (await draw(S.plAll)) || (await draw(true)) || (await draw(false)) || (tab.isConnected && $("#d-body li.sel"));
  if (row) (row.closest(".mkt.off") || row).scrollIntoView({ block: "center" });
}

$("#open-find").onclick = opens(openFind);
$("#find-x").onclick = closeFind;
$("#find").onclick = (e) => { if (e.target.id === "find") closeFind(); };
$("#find-q").oninput = () => { find.all.clear(); paintFind(); $("#find-list").scrollTop = 0; };
$("#find-list").addEventListener("touchmove", () => $("#find-q").blur(), { passive: true }); // en el celular, el teclado tapa media lista
$("#find-list").onclick = (c) => {
  const b = c.target.closest("[data-id], .find-r, [data-more]"), d = b?.dataset;
  if (!b) return;
  if (d.more) { find.all.add(d.more); paintFind(); return; }
  if (d.e) { showNext(b, find.got.e[d.e]); return; }
  const got = find.got;
  closeFind();
  if (d.l) goLeague(got.l[d.l]); else if (d.j) goPlayer(got.j[d.j]); else goEvent(S.events.find((e) => e.id === d.id));
};
// Flechas para recorrer los resultados, Intro para abrir y Esc para salir
$("#find").addEventListener("keydown", (k) => {
  const q = $("#find-q"), rows = $$("#find-list :is(.ev[data-id], .find-r)"), i = rows.indexOf(document.activeElement);
  if (k.key === "Escape") { k.stopPropagation(); closeFind(); }
  else if (k.key === "ArrowDown" || k.key === "ArrowUp") { k.preventDefault(); const to = i + (k.key === "ArrowDown" ? 1 : -1); (to < 0 ? q : rows[Math.min(to, rows.length - 1)] || q).focus(); }
  else if (k.key === "Enter" && k.target === q) { k.preventDefault(); if (matchMedia("(pointer: coarse)").matches) q.blur(); else rows[0]?.click(); } // sin eso, el mismo Intro pulsaría la lupa, que recibe el foco al cerrar
  else if ((k.key === "Enter" || k.key === " ") && k.target.matches(".ev")) { k.preventDefault(); k.target.click(); }
  else if (k.key.length === 1 && /\S/.test(k.key) && !k.ctrlKey && !k.metaKey && !k.altKey) q.focus(); // si se sigue escribiendo desde un resultado
});

// ---------- Guía de hoy: qué mirar y en qué orden ----------
const isToday = (iso) => dayOffset(iso) === 0;
const plural = (n, a, b) => `${n} ${n === 1 ? a : b}`;
function guideData(bets) {
  const live = (x) => !started(x.when), p = S.data.picks || {};
  const byTime = (a, b) => Date.parse(a.when) - Date.parse(b.when);
  // primero lo mejor respaldado: sin aviso, con doble confirmación y con más ventaja
  const rank = (a, b) => !!a.warning - !!b.warning || !!b.consensus - !!a.consensus || b.ev - a.ev;
  const value = (p.value || []).filter(live).sort(rank);
  const all = p.daily?.all, open = (c) => c && c.legs.every((l) => live(l) && isToday(l.when));
  const mine = myOdds();
  const pend = bets.filter((b) => b.status === "pending");
  // más de 6 h desde el último partido y sigue pendiente: hay que marcarla a mano
  const manual = pend.filter((b) => b.legs.every((l) => l.when) && Math.max(...b.legs.map((l) => Date.parse(l.when))) < Date.now() - 6 * 36e5);
  const settled = bets.filter((b) => ["won", "lost"].includes(b.status) && b.settled && isToday(b.settled));
  return {
    left: S.events.filter((e) => live(e) && isToday(e.when)).sort(byTime),
    today: value.filter((x) => isToday(x.when)), later: value.filter((x) => !isToday(x.when)),
    combo: open(all?.best) ? all.best : (all?.alternatives || []).find(open) || null,
    good: mine.rows.filter((r) => r.v.cls === "pos"), arbs: mine.arbs, typed: mine.rows,
    old: mine.rows.filter((r) => Date.now() - r.odds[0].t > 3 * 36e5).length,
    refArbs: p.arbs || [], pend, manual, settled, pnl: settled.reduce((a, b) => a + betProfit(b), 0),
  };
}
async function openGuide() {
  const g = guideData(await settleBets()), age = Math.floor((Date.now() - Date.parse(S.data.meta?.updated)) / 6e4);
  const findEv = (x) => S.events.find((e) => e.vkey === `${x.sport}|${x.event}`);
  const go = []; // partidos enlazados desde la guía
  const goBtn = (e, txt) => (e ? `<button class="btn-sm" data-g="${go.push(e) - 1}">${txt}</button>` : "");
  const step = (n, title, state, body) => `<section class="gs"><div class="gs-h"><span class="gs-n" aria-hidden="true">${n}</span><h4>${title}</h4><span class="gs-s ${state[1]}">${state[0]}</span></div>${body}</section>`;
  const pick = (x) => { const e = findEv(x), had = e && g.typed.some((r) => r.e === e);
    return `<div class="gp"><div class="t"><span>${esc(x.sport)} · ${esc(x.event)}</span><span>${isToday(x.when) ? "" : `${dayTag(x.when)} `}${hhmm(x.when)}</span></div>
      <div class="m"><span><b>${esc(x.pick)}</b> <span class="note">${esc(x.market)}</span>${x.consensus ? ` <span class="badge-ok">${ico("ok2", "Doble confirmación")}</span>` : ""} ${tag(x)}</span><span class="num"><span class="note">conviene desde</span> <b class="pos">${minOdd(x.prob)}</b></span></div>
      <div class="m"><span class="note">Prob. ${pct(x.prob, 0)} · ${esc(x.book || "referencia")} paga ${dec(x.odds)}</span></div>
      ${x.warning ? `<div class="note warn-note">${ico("warn")} ${esc(x.warning)}</div>` : ""}
      <div class="row-btns">${goBtn(e, had ? "Ver partido (ya pusiste cuotas)" : "Poner la cuota de mi casa")}</div></div>`; };
  const top = g.today.slice(0, 4), rest = [...g.today.slice(4), ...g.later];
  const s1 = step(2, "Picks de value: busca estas cuotas en tu casa", g.today.length ? [plural(g.today.length, "pick hoy", "picks hoy"), "pos"] : ["nada hoy", ""],
    (top.length ? top.map(pick).join("") : `<p class="note">No hay picks con value para lo que queda de hoy.</p>`)
    + (rest.length ? `<details class="alt"><summary>${g.today.length > 4 ? "Más picks de hoy y de otros días" : "Próximos días"} (${rest.length})</summary>${rest.slice(0, 12).map(pick).join("")}</details>` : ""));
  const s2 = step(1, "Combinada del día", ["", ""], `<div id="g-day"></div>`);
  const nArb = g.arbs.length;
  const s3 = step(3, "Decide con tus cuotas", g.good.length || nArb ? [[g.good.length && plural(g.good.length, "conviene", "convienen"), nArb && plural(nArb, "arbitraje", "arbitrajes")].filter(Boolean).join(" · "), "pos"] : [g.typed.length ? "ninguna conviene" : "sin cuotas", ""],
    (g.typed.length ? `${g.good.slice(0, 3).map((r) => `<div class="m"><span><b>${esc(r.c.label)}</b> <span class="note">${esc(r.e.label)} · ${isToday(r.e.when) ? "" : `${dayTag(r.e.when)} `}${hhmm(r.e.when)}</span></span><span class="num">${r.odds[0].o} <span class="note">${esc(r.odds[0].house)}</span> <b class="pos">${evTxt(r.v.ev)}</b></span></div>`).join("")}
      ${g.old ? `<p class="note warn-note">${plural(g.old, "cuota tiene", "cuotas tienen")} más de 3 horas: ${g.old === 1 ? "compruébala" : "compruébalas"} otra vez.</p>` : ""}
      ${g.good.length || nArb ? "" : `<p class="note">Escribiste ${plural(g.typed.length, "cuota", "cuotas")} y ninguna llega a la mínima. No apostar también es una buena decisión.</p>`}
      <div class="row-btns"><button class="btn-sm" data-o="open-odds">Ver Mis cuotas</button></div>`
      : `<p class="note">Cuando escribas las cuotas del paso 2, aquí verás cuáles convienen.</p>`)
    + (g.refArbs.length ? `<p class="note">También hay ${plural(g.refArbs.length, "arbitraje", "arbitrajes")} entre casas de referencia: ${g.refArbs.slice(0, 3).map((x) => esc(x.event)).join(", ")}. Míralo en la página principal, en «Arbitraje».</p>` : ""));
  const s4 = step(4, "Tus apuestas", g.manual.length ? [`${g.manual.length} por marcar`, "warn"] : g.pend.length ? [plural(g.pend.length, "pendiente", "pendientes"), ""] : ["al día", ""],
    `${g.settled.length ? `<div class="m"><span>Liquidadas hoy: ${g.settled.length}</span><b>${money(g.pnl)}</b></div>` : ""}
     ${g.manual.length ? `<p class="note warn-note">${plural(g.manual.length, "apuesta terminó", "apuestas terminaron")} hace más de 6 horas y no se ${g.manual.length === 1 ? "pudo" : "pudieron"} liquidar sola${g.manual.length === 1 ? "" : "s"}: marca el resultado.</p>` : ""}
     ${g.pend.length || g.settled.length ? "" : `<p class="note">Cuando apuestes algo, toca «La aposté» y se liquidará sola.</p>`}
     ${g.pend.length || g.settled.length ? `<div class="row-btns"><button class="btn-sm" data-o="open-bets">Ver Mis apuestas</button></div>` : ""}`);
  const nx = g.left[0];
  openModal(`<div class="prose guide"><h3>Guía de hoy</h3>
    <p class="note">${nx ? `${g.left.length === 1 ? "Queda 1 partido" : `Quedan ${g.left.length} partidos`} hoy. El próximo: <b>${esc(nx.label)}</b> a las ${hhmm(nx.when)}.` : "Hoy ya no quedan partidos por empezar."}${age >= 0 ? ` Datos de hace ${age < 60 ? `${Math.max(age, 1)} min` : ageTxt(age)}.` : ""}</p>
    ${age >= STALE_MIN ? `<p class="note warn-note">Los datos tienen más de 2 horas: recarga la página y comprueba las cuotas antes de decidir.</p>` : ""}
    ${s2}${s1}${s3}${s4}
    <p class="note">Si ninguna casa paga la mínima, hoy no hay nada que apostar. Es una guía estadística: ninguna selección es segura.</p></div>`, (el) => {
    $$("[data-g]", el).forEach((b) => (b.onclick = () => goEvent(go[+b.dataset.g])));
    $$("[data-o]", el).forEach((b) => (b.onclick = () => $("#" + b.dataset.o).click()));
    const day = () => {
      const c = S.data.picks?.daily?.all?.best, alt = g.combo !== c && g.combo, now = c && comboNow(c.legs, c.status), box = $("#g-day", el), st = $(".gs-s", box.closest(".gs"));
      const legs = (x) => x.legs.map((l) => legLine(l, `<span class="note">mín.</span> ${dec(l.min_odds)}`)).join("");
      const need = (x) => `<p class="note">Las dos juntas: ${pct(x.prob, 0)} de probabilidad. Juégala solo si tu casa paga <b>${dec(x.min_odds)}</b> o más.</p>${houseNote(x)}`;
      const pays = c && isOpen(c) && houseCls(c) === "pos";
      st.textContent = !c ? "hoy no hay" : pays ? "1xBet llega" : isOpen(c) ? `mín. ${dec(c.min_odds)}` : now.txt;
      st.className = `gs-s ${pays ? "pos" : c && isOpen(c) ? "" : now?.cls || ""}`;
      box.innerHTML = !c ? `<p class="note">Ningún par de partidos de hoy cumple las reglas.</p>`
        : `${c.day && dayOf(c.day) !== "hoy" ? `<p class="note">Es la de ${dayOf(c.day)}. ${NEW_DAY}</p>` : ""}${legs(c)}${isOpen(c) ? `${need(c)}<div class="row-btns"><button class="btn-sm btn-bet" id="g-combo">La aposté</button></div>` : ""}
          ${alt ? `<details class="alt"><summary>Otra opción de hoy que sigue abierta (no entra en el Historial)</summary>${legs(alt)}${need(alt)}<div class="row-btns"><button class="btn-sm" id="g-alt">La aposté</button></div></details>` : ""}`;
      [["#g-combo", c], ["#g-alt", alt]].forEach(([id, x]) => { if ($(id, el)) $(id, el).onclick = () => betDaily(x); });
    };
    day();
    S.onLive = day;
    liveTick();
    el.scrollTop = 0;
  });
}
$("#open-guide").onclick = opens(openGuide);

// ---------- monto por apuesta (editable, guardado solo en este navegador) ----------
const loadStake = () => { const v = parseFloat(store.get("lj_stake")); return v > 0 ? v : 10; };
const parseStake = (t) => { const v = /^\d+([.,]\d*)?$/.test(t.trim()) ? parseFloat(t.trim().replace(",", ".")) : NaN; return v > 0 && v <= 100000 ? v : null; };
const thousands = (t) => String(t).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const usd = (v, sign = true) => { const r = Math.round(v * 100) / 100 || 0; return `${r < 0 ? "−" : sign && r > 0 ? "+" : ""}$${thousands(Math.abs(r).toFixed(2))}`; };
// importe en dólares que se recalcula al cambiar el monto: u = unidades
const money = (u, sign = true) => `<span class="num ${sign ? evCls(u || null) : ""}" data-usd="${u}" data-sg="${sign ? 1 : ""}">${usd(u * loadStake(), sign)}</span>`;
const stakeInput = (t = "Monto por apuesta") => `<label class="kv stake"><span>${t}</span><span>$ <input type="text" class="stake-in" inputmode="decimal" autocomplete="off" maxlength="9" value="${loadStake()}"></span></label>`;
function bindStake(el, after) {
  const inp = $(".stake-in", el);
  inp.oninput = () => {
    const v = parseStake(inp.value);
    if (!v) return;
    store.set("lj_stake", v);
    $$("[data-usd]", el).forEach((x) => (x.textContent = usd(+x.dataset.usd * v, !!x.dataset.sg)));
    after?.();
  };
  inp.onblur = () => { inp.value = loadStake(); };
}

// ---------- historial ----------
const KIND = { dia_todos: "Combinada del día · todos los mercados", dia_cuotas: "Combinada del día · con cuotas", dia_varios: "Combinada de varios días", simple_1x: "Simple del día en 1xBet", simple: "Picks de value (simples)", sugerida: "Combinadas sugeridas" };
const dayOf = (d) => dayTag(`${d}T12:00:00-05:00`); // día guardado como AAAA-MM-DD, hora de Ecuador
function curveSvg(curve) {
  if (curve.length < 5) return ""; // con tres o cuatro puntos la línea no dice nada
  const W = 560, H = 140, ys = curve.map((c) => c[2]), mn = Math.min(0, ...ys), mx = Math.max(0, ...ys), rg = mx - mn || 1;
  const X = (i) => (i / (curve.length - 1)) * (W - 20) + 10, Y = (v) => H - 10 - ((v - mn) / rg) * (H - 20);
  const pts = curve.map((c, i) => `${X(i).toFixed(1)},${Y(c[2]).toFixed(1)}`).join(" ");
  return `<h4>Evolución, registro a registro</h4><svg viewBox="0 0 ${W} ${H}" class="curve" role="img" aria-label="Resultado acumulado">
    <line x1="10" x2="${W - 10}" y1="${Y(0)}" y2="${Y(0)}" class="zero"/><polyline points="${pts}" class="${ys.at(-1) >= 0 ? "up" : "down"}"/></svg>`;
}
function trackingBlock(tk) {
  if (!tk) return "";
  const intro = `<h4>Seguimiento del modelo en todos los partidos</h4><p class="note">Además de los picks, cada partido publicado guarda la última probabilidad del modelo antes de empezar y se compara con lo que pasó. Si el modelo dice 60%, debería salir más o menos 6 de cada 10.</p>`;
  if (!tk.markets?.length) return intro + `<p class="note">Aún sin partidos terminados (${tk.pending} en seguimiento). Se llena solo en los próximos días.</p>`;
  const rel = tk.reliability?.length ? `<div class="rel"><div class="rel-row note"><span>Decía</span><span><i class="lg p"></i>prometido <i class="lg r"></i>real</span><span>(casos)</span></div>${tk.reliability.map((b) => `<div class="rel-row"><span class="num">${esc(b.bin)}</span>
      <span class="rel-bar"><i style="width:${(b.pred * 100).toFixed(0)}%" class="p"></i><i style="width:${(b.real * 100).toFixed(0)}%" class="r"></i></span>
      <span class="num">${pct(b.pred, 0)} → ${pct(b.real, 0)} <span class="note">(${b.n})</span></span></div>`).join("")}</div>` : "";
  const rows = tk.markets.filter((m) => m.n >= 5).map((m) => `<tr><td>${esc(m.sport)} · ${esc({ 1: "Gana el local", X: "Empate", 2: "Gana el visitante" }[m.market] || m.market)}</td><td class="r">${m.n}</td><td class="r">${pct(m.pred, 0)}</td><td class="r">${pct(m.real, 0)}</td>
    <td class="r">${m.ll_market == null ? "—" : m.ll_model_m.toFixed(3)}</td><td class="r">${m.ll_market == null ? "—" : `<b class="${m.ll_model_m <= m.ll_market ? "pos" : "neg"}">${m.ll_market.toFixed(3)}</b>`}</td></tr>`).join("");
  return intro + rel + `<table class="ht"><tr><th></th><th class="r">Casos</th><th class="r">Prometido</th><th class="r">Real</th><th class="r">Error mod.</th><th class="r">Error merc.</th></tr>${rows}</table>
    <p class="note">Error (log-loss): más bajo = mejor. Mercado en rojo: acierta más que el modelo, así que ahí manda la cuota. ${tk.n_events} partidos liquidados y ${tk.pending} pendientes; con menos de ~200 casos por fila las diferencias son ruido.</p>`;
}
// Historial de los jugadores (src/player_track.py): lo que decía la página antes de empezar y lo que hizo cada uno. `sure`: las estadísticas
// de las que se sigue la línea de 75% o más; `cols`: las que van siempre en la misma columna; `all`: lo que casi nunca llega a tanto y se cuenta con todos;
// `dev`: los puntos que «Todas juntas» se aparta en un solo partido por suerte (desviación, medida en los ensayos de diciembre de 2026)
const MEN = {
  futbol: { name: "Fútbol", dev: 11.8, sure: { sh: ["Tiros", "tiro", "tiros"], sot: ["Tiros al arco", "tiro al arco", "tiros al arco"], fc: ["Faltas", "falta", "faltas"], fs: ["Faltas recibidas", "falta recibida", "faltas recibidas"],
    sv: ["Atajadas", "atajada", "atajadas"] }, all: { g: "Marca", a: "Asiste", y: "Ve tarjeta" }, who: "Todos los titulares" },
  nba: { name: "NBA", dev: 7.4, sure: { pts: ["Puntos", "punto", "puntos"], reb: ["Rebotes", "rebote", "rebotes"], ast: ["Asistencias", "asistencia", "asistencias"], fg3m: ["Triples", "triple", "triples"], stl: ["Robos", "robo", "robos"],
    blk: ["Tapones", "tapón", "tapones"], pra: ["P+R+A"], pr: ["P+R"], pa: ["P+A"], ra: ["R+A"] }, cols: ["pts", "reb", "ast", "fg3m"], all: {} },
  nfl: { name: "NFL", dev: 7.5, sure: { pass_yds: ["Yardas de pase", "yd de pase", "yd de pase"], pass_td: ["TD de pase", "TD de pase", "TD de pase"], cmp: ["Pases completos", "completo", "completos"], pass_att: ["Intentos de pase", "intento", "intentos"],
    rush_yds: ["Yardas por tierra", "yd por tierra", "yd por tierra"], rush_att: ["Acarreos", "acarreo", "acarreos"], rec: ["Recepciones", "recepción", "recepciones"], rec_yds: ["Yardas por recepción", "yd recibida", "yd recibidas"],
    rr_yds: ["Yardas tierra + recepción"] }, all: { td: "Anota un touchdown" }, who: "Todos los que jugaron" },
  nhl: { name: "NHL", dev: 7.1, sure: { sog: ["Tiros a puerta", "tiro a puerta", "tiros a puerta"], hits: ["Golpes", "golpe", "golpes"], blk: ["Tiros bloqueados", "bloqueo", "bloqueos"], saves: ["Atajadas", "atajada", "atajadas"] }, cols: ["sog", "hits", "blk"],
    all: { goals: "Marca", ast: "Asiste", pts: "Suma un punto" }, who: "Todos los que jugaron" },
};
const menSum = (all, sports = Object.keys(MEN)) => sports.flatMap((s) => Object.keys(MEN[s].sure).map((k) => all?.[s]?.sum?.[k])).reduce((a, x) => a.map((v, i) => v + (x?.[i] || 0)), [0, 0, 0]);
const menHits = (games) => { const l = games.flatMap((g) => g.who.flatMap((w) => w[3])); return `${l.filter((x) => x[3] > x[1]).length} de ${l.length}`; };
function menBlock() {
  return `<h4 id="hist-men" tabindex="-1">Líneas de jugadores</h4><p class="note">De cada jugador que jugó (en el fútbol, de cada titular) se sigue la línea más alta a la que la página daba 75% o más antes de empezar. Si la cuenta es buena, lo que decía y lo que pasó se parecen. No suman dinero: las fuentes gratis no dan la cuota de los jugadores.</p>
    <div class="seg daily-seg">${Object.keys(MEN).map((k) => `<button data-men="${k}" aria-pressed="false">${MEN[k].name}</button>`).join("")}</div><div id="men-box"></div>`;
}
function menTable(all, s) {
  const f = all[s] || {}, m = MEN[s], sum = f.sum || {};
  const row = (name, [n, said, hit] = [0], cls = "") => (n ? `<tr${cls}><td>${name}</td><td class="r">${thousands(n)}</td><td class="r">${pct(said / n, 0)}</td><td class="r"><b>${pct(hit / n, 0)}</b></td></tr>` : ""), sub = (t) => `<tr class="sub"><td colspan="4">${t}</td></tr>`;
  if (!f.n) return `<p class="note">${f.wait ? `${plural(f.wait, "partido jugándose", "partidos jugándose")} o por cerrar. ` : ""}Los primeros resultados salen en la actualización siguiente al final de cada partido.</p>`;
  const rare = Object.keys(m.all).map((k) => row(m.all[k], sum[k])).join(""), xi = row("Titular con 75% o más", sum.xi);
  const luck = Math.max(1, Math.round((3 * m.dev) / Math.sqrt(f.n)));
  return `<table class="vs log"><tr><th></th><th class="r">Casos</th><th class="r">Decía</th><th class="r">Pasó</th></tr>
    ${sub("Líneas de 75% o más")}${Object.keys(m.sure).map((k) => row(m.sure[k][0], sum[k])).join("")}${row("Todas juntas", menSum(all, [s]), ' class="all"')}
    ${rare ? sub(m.who) + rare : ""}${xi ? sub("Antes de saberse la alineación") + xi : ""}</table>
    <p class="note">${plural(f.n, "partido cerrado", "partidos cerrados")} desde el ${fmt(f.since, { day: "numeric", month: "long" })}${f.wait ? ` y ${f.wait} por cerrar` : ""}. Por ahora, hasta ${plural(luck, "punto", "puntos")} de diferencia en «Todas juntas» pueden ser solo suerte, y en una fila sola, más: los jugadores de un mismo partido aciertan o fallan juntos.</p>
    <div id="log-list"><p class="note">Cargando los partidos…</p></div>`;
}
// sus partidos, del más nuevo al más viejo y por días; tocar uno abre lo que hizo cada jugador
function menGame(g, s) {
  const team = g.g.split(/ vs | @ /), img = (i) => logo(g.logo?.[i], team[i]);
  const order = Object.keys(MEN[s].sure), cols = MEN[s].cols || [];
  const line = ([k, ln, p, did]) => `<div>${RES[did > ln ? "won" : "lost"]}<span>${plural(did, ...MEN[s].sure[k].slice(1))}<small>más de ${ln} · ${pct(p, 0)}</small></span></div>`;
  const cells = (ls) => { // sin una de las suyas queda el hueco, y la siguiente no cambia de columna
    const last = Math.max(...ls.map((x) => cols.indexOf(x[0]))), of = (k) => ls.find((x) => x[0] === k);
    return cols.slice(0, last + 1).map((k) => (of(k) ? line(of(k)) : "<div></div>")).join("") + ls.filter((x) => !cols.includes(x[0]) && order.includes(x[0])).sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(line).join("");
  };
  const side = (i) => { const men = g.who.filter((w) => w[0] === i); return men.length ? `<div class="log-h">${img(i)}${esc(team[i])}</div>${men.map(([, n, pic, ls]) => `<div class="log-p">${face(s === "futbol" ? pic : headshot(s, pic), n)}<b>${esc(n)}</b><div>${cells(ls)}</div></div>`).join("")}` : ""; };
  return `<details class="log-g"><summary><i class="chev">${ico("down")}</i><span class="log-t"><span>${img(0)}${esc(team[0])}</span>${g.score?.[0] == null ? `<i>${g.g.includes(" @ ") ? "@" : "vs"}</i>` : `<b class="num">${g.score.join(" – ")}</b>`}<span>${esc(team[1])}${img(1)}</span></span><b class="num">${menHits([g])}</b></summary>${side(0)}${side(1)}</details>`;
}
function menList(games, s, n, total) {
  const list = games.filter((g) => g?.who?.length && g.who.every((w) => Array.isArray(w?.[3])) && !isNaN(Date.parse(g.at))), days = new Map();
  list.slice(0, n).forEach((g) => { const d = ecDay(g.at); days.set(d, [...(days.get(d) || []), g]); });
  const cut = total > games.length && ecDay(list.at(-1)?.at); // del día más viejo puede faltar parte
  return [...days].map(([d, gs]) => `<div class="combo-h"><span>${cap(dayOf(d))}</span>${d === cut ? "" : `<b class="num">${menHits(list.filter((g) => ecDay(g.at) === d))}</b>`}</div>${gs.map((g) => attempt(() => menGame(g, s)) || "").join("")}`).join("")
    + (list.length > n ? `<button class="btn-sm" id="log-more">Ver más (${list.length - n})</button>` : "");
}
// la sección dentro del Historial: los partidos de cada deporte se piden al mirarlo
function bindMen(el, all) {
  const box = $("#men-box", el), got = {};
  if (!box) return;
  const show = async (s) => {
    S.men = s;
    $$("[data-men]", el).forEach((b) => { const on = b.dataset.men === s; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
    box.innerHTML = attempt(() => menTable(all, s)) ?? BROKEN;
    if (!$("#log-list", box)) return;
    const games = (got[s] ??= (await load(`players_log_${s}`))?.games);
    if (S.men !== s || !box.isConnected) return;
    let n = 6;
    const list = $("#log-list", box), draw = () => { // al ver más, siguen abiertos los que lo estaban y el foco pasa al primero nuevo
      const open = $$(".log-g", list).map((x) => x.open);
      list.innerHTML = attempt(() => menList(games, s, n, all[s].n)) ?? `<p class="note">No se pudieron cargar los partidos.</p>`;
      $$(".log-g", list).forEach((x, i) => { x.open = !!open[i]; });
      if (open.length) $$(".log-g summary", list)[open.length]?.focus();
      if ($("#log-more", list)) $("#log-more", list).onclick = () => { n += 20; draw(); };
    };
    draw();
  };
  $$("[data-men]", el).forEach((b) => (b.onclick = () => show(b.dataset.men)));
  show(MEN[S.men] ? S.men : Object.keys(MEN).find((s) => all[s]?.n) || "futbol");
}
// la combinada que se juega y una simple al día, las dos a lo que pagaba 1xBet cuando salieron
function versusBlock(h) {
  const rows = [["dia_todos", "Tu combinada"], ["simple_1x", "Una simple al día"]].map(([k, name]) => [name, h.house?.[k] || {}]);
  if (!rows.some(([, x]) => x.back > 0)) return "";
  return `<h4>¿Combinada o simple?</h4><table class="vs"><tr><th>A lo que paga 1xBet</th><th class="r">Días</th><th class="r">Resultado</th><th class="r">De $100 vuelven</th></tr>${rows.map(([name, x]) => {
    const back = Math.round(x.back * 100);
    return `<tr><td>${name}</td><td class="r">${x.n || 0}</td><td class="r">${x.n ? money(x.units) : "—"}</td><td class="r"><b class="${evCls(back - 100)}">${x.back > 0 ? `$${back}` : "—"}</b></td></tr>`;
  }).join("")}</table>
  <p class="note">«De $100 vuelven»: lo que se espera a la larga con ese precio y esa probabilidad. Fíate más de eso que del resultado, que con pocos días es casi solo suerte.</p>`;
}
// un registro del Historial: cabecera con el resultado y sus patas. En el calendario lleva otro título y el monto de ese nivel
const kindTxt = (k) => ({ simple: "Pick de value", sugerida: "Combinada sugerida" }[k] || KIND[k] || k);
function histRow(e, title = "", k = 1) {
  e = liveDone(e);
  const c = comboNow(e.legs, e.status), one = e.legs.length === 1, odds = `<b>${dec(e.odds)}</b>${e.odds_assumed ? ` <span class="note">mín.${e.house ? ` · 1xBet ${dec(e.house)}` : ""}</span>` : ""}`;
  return `<div class="combo"><div class="combo-h"><span>${title || `${cap(dayOf(e.day))} · ${esc(kindTxt(e.kind))}`}${e.warning ? ` <span class="warn" title="${esc(e.warning)}">${ico("warn", "Con aviso")}</span>` : ""}</span>
      <b class="${c.cls}">${e.status === "won" || e.status === "lost" ? money(e.profit * k) : c.txt}</b></div>
    ${e.legs.map((l) => legLine(l, one ? odds : dec(l.odds), /^(dia_(todos|varios)|simple_1x)$/.test(e.kind) ? "" : l.market)).join("")}
    <div class="ll ll-t"><span></span><span>Probabilidad ${pct(e.prob, 0)}</span>${one ? "" : `<span class="num">cuota ${odds}</span>`}</div></div>`;
}
$("#open-hist").onclick = opens(() => openHist());
async function openHist(view) {
  const [all, tk, men] = await Promise.all([load("history"), load("tracking"), load("players_log")]);
  if (!all) return openModal(`<h3>Historial</h3><p>${NO_DATA}</p>`);
  // Etapas: el modelo cambió y mezclar resultados de antes y después no dice cómo va el actual
  const st = all.stages || [], cur = st.at(-1), split = st.length > 1;
  // recién cambiado el modelo, la combinada del día (la que se juega) todavía es de la etapa anterior: se abre en «Todo»
  view = split ? view || (cur.by_kind.dia_todos.n ? cur.id : "all") : "all";
  const h = view === "all" ? all : st.find((s) => s.id === view), t = h.total;
  const at = (iso) => `${fmt(iso, { day: "numeric", month: "long" })} a las ${hhmm(iso)}`;
  const names = st.map((s, i) => (i === st.length - 1 ? "Modelo actual" : st.length === 2 ? "Antes" : `Etapa ${i + 1}`));
  const seg = !split ? "" : `<div class="seg daily-seg">${[...st.map((s, i) => [s.id, names[i]]).reverse(), ["all", "Todo"]].map(([id, n]) => `<button data-st="${id}" class="${id === view ? "on" : ""}" aria-pressed="${id === view}">${n}</button>`).join("")}</div>
    <p class="note">${view === "all" ? "Todos los registros juntos, de antes y de después del último cambio del modelo." : view === cur.id ? `Solo lo publicado desde el último cambio del modelo (${at(cur.from)}).` : `Lo publicado ${h.from ? `entre el ${at(h.from)} y el ${at(h.to)}` : `antes del ${at(h.to)}`}, con el modelo anterior.`}</p>`;
  const row = (name, a) => `<tr><td>${esc(name)}</td><td class="r">${a.n}</td><td class="r">${a.hit == null ? "—" : pct(a.hit, 0)}<span class="note"> / ${a.expected_hit == null ? "—" : pct(a.expected_hit, 0)}</span></td><td class="r">${a.n ? money(a.units) : "—"}</td><td class="r ${evCls(a.roi)}">${evTxt(a.roi)}</td><td class="r">${a.pending}</td></tr>`;
  const tbl = (obj, labels) => `<table class="ht"><tr><th></th><th class="r">Liquid.</th><th class="r">Acierto</th><th class="r">Resultado</th><th class="r">ROI</th><th class="r">Pend.</th></tr>
    ${(labels ? Object.keys(labels) : Object.keys(obj)).filter((k) => obj[k]?.n || obj[k]?.pending).map((k) => row(labels ? labels[k] : k, obj[k])).join("")}</table>`;
  const now = view === "all" || view === cur?.id, [mn, said, hit] = now ? menSum(men) : [0];
  const day = h.by_kind.dia_todos, kinds = Object.keys(KIND).filter((k) => h.recent.some((e) => e.kind === k));
  openModal(`<div class="prose"><h3>Historial</h3>
  ${seg}
  ${stakeInput()}
  <div class="kv"><span>Combinada del día · todos los mercados</span><span class="num nw">${day.n ? `${plural(day.won, "ganada", "ganadas")} de ${day.n} · <b>${money(day.units)}</b>` : day.pending ? "pendiente" : "—"}</span></div>
  <div class="kv"><span>Todos los registros juntos</span><span class="num nw">${t.n ? `${plural(t.won, "ganada", "ganadas")} de ${t.n} · <b>${money(t.units)}</b>` : "—"}</span></div>
  <div class="kv"><span>Pendientes</span><span class="num">${t.pending}</span></div>
  ${mn ? `<div class="kv"><span>Líneas de jugadores, ${plural(Object.keys(MEN).reduce((a, s) => a + (men[s]?.n || 0), 0), "partido", "partidos")}</span><span class="num nw">decía ${pct(said / mn, 0)}, pasó ${pct(hit / mn, 0)} · <button class="lnk" id="hist-go">ver</button></span></div>` : ""}
  <div class="row-btns"><button class="btn-sm" id="hist-cal">Ver día por día en el calendario</button></div>
  ${attempt(() => versusBlock(h)) || ""}
  <div class="mkt-h hist-h"><h4>Registros</h4>${kinds.length > 1 ? `<select id="hist-kind" aria-label="Tipo de registro"><option value="">Todos los tipos</option>${kinds.map((k) => `<option value="${k}">${esc(KIND[k])}</option>`).join("")}</select>` : ""}</div>
  <div id="hist-list"></div>
  ${curveSvg(h.curve)}
  ${split && view === "all" ? `<h4>Antes y después</h4>${tbl(Object.fromEntries(st.map((s, i) => [names[i], s.total])))}` : ""}
  ${t.n || t.pending ? `<h4>Por tipo</h4>${tbl(h.by_kind, KIND)}` : ""}
  ${h.by_kind.simple.n || h.by_kind.simple.pending ? `${h.by_consensus ? `<h4>Picks simples: doble confirmación o solo Pinnacle</h4>${tbl(h.by_consensus)}` : ""}
  <h4>Picks simples por deporte</h4>${tbl(h.by_sport)}
  <h4>Picks simples por mercado</h4>${tbl(h.by_market)}` : ""}
  <p class="note">«Acierto»: lo que ganó / lo que el modelo esperaba. Si queda por debajo durante muchas semanas, el modelo está optimista. Con menos de ~100 apuestas los números son casi solo suerte.</p>
  ${now ? (men ? menBlock() : "") + trackingBlock(tk) : ""}
  <details class="alt"><summary>Cómo se cuenta</summary><p class="note">Cada pick de value y cada combinada se registran al publicarse, con su cuota de ese momento, y se liquidan solos. Es una simulación: supone el mismo monto en todos los registros. Lo que apuestas de verdad está en «Mis apuestas».</p>
  <p class="note">De cada partido y equipo cuenta solo el primer pick simple, porque el ganador y los hándicaps del mismo equipo casi siempre se ganan o se pierden juntos. Y cada pick cuenta en una sola combinada sugerida y en una sola combinada del día, la primera que se publica.</p>
  <p class="note">La combinada del día queda fija con su primera publicación. «Todos los mercados» se liquida a la cuota mínima de ese momento; si se sabía, al lado sale lo que pagaba 1xBet. Cada ✓ o ✗ sale apenas se decide esa selección, aunque el partido siga; los totales de arriba se suman en la siguiente actualización, cada hora.</p>
  <p class="note">Las líneas de los jugadores van aparte y no suman en los totales. Vale lo último que decía la página antes de empezar el partido, y solo de quien jugó o, en el fútbol, de quien salió de titular. Se cierran en la actualización siguiente al final, con lo que ESPN publica de cada uno. La prórroga cuenta, como en las casas, menos en el fútbol: ahí el partido no se cuenta, porque ESPN la suma a los 90 minutos.</p>
  <p class="note">La simple del día solo sirve para comparar y no sale en la portada. Es un equipo que gana, con una cuota justa como la de tu combinada (1.45 a 1.62), y cada mañana sale el que mejor paga 1xBet para su probabilidad. Las dos se comparan al precio que tenía 1xBet cuando salieron; si ese día no había precio, no cuentan.</p></details></div>`, (el) => {
    bindStake(el);
    $("#hist-cal", el).onclick = opens(() => openCal("todo"));
    if ($("#hist-go", el)) $("#hist-go", el).onclick = () => { $("#hist-men", el).focus({ preventScroll: true }); $("#hist-men", el).scrollIntoView({ block: "start" }); };
    bindMen(el, men);
    $$("[data-st]", el).forEach((b) => (b.onclick = () => openHist(b.dataset.st)));
    let n = 8;
    const list = () => {
      const k = $("#hist-kind", el)?.value, rows = h.recent.filter((e) => !k || e.kind === k);
      $("#hist-list", el).innerHTML = (rows.slice(0, n).map((e) => attempt(() => histRow(e)) || "").join("") || `<p class="note">Todavía no hay registros en esta etapa.</p>`) + (rows.length > n ? `<button class="btn-sm" id="hist-more">Ver más (${rows.length - n})</button>` : "");
      if (rows.length > n) $("#hist-more", el).onclick = () => { n += 20; list(); };
    };
    if ($("#hist-kind", el)) $("#hist-kind", el).onchange = () => { n = 8; list(); };
    list();
    el.scrollTop = 0;
    S.watch = () => h.recent.filter((e) => e.status === "pending").flatMap((e) => e.legs);
    S.onLive = list;
    liveTick();
  });
}

// ---------- calendario: lo ganado o perdido cada día y hasta dónde llega la banca ----------
const CAL = { dia: "Combinada del día", todo: "Todo el Historial", mias: "Mis apuestas" };
const BANK = 100; // con cuánto empieza la banca. La meta es multiplicarla por diez y, al llegar, otra vez por diez
const calDate = (d, o) => cap(new Date(`${d}T12:00:00Z`).toLocaleDateString("es-EC", { timeZone: "UTC", ...o }).replace(",", ""));
const dayName = (d) => calDate(d, { weekday: "long", day: "numeric", month: "long" });
const usd0 = (v) => `$${thousands(Number.isInteger(v) ? v : v.toFixed(2))}`; // sin centavos si es entero
// día en que se decidió una apuesta tuya: el del partido que la perdió o, si no, el del último (la misma regla que history.py)
function betDay(x) {
  const at = (legs) => legs.map((l) => Date.parse(l.when)).filter((t) => t > 0), lost = x.status === "lost" ? at(x.legs.filter((l) => l.result === "lost")) : [], all = at(x.legs);
  return ecDay(lost.length ? Math.min(...lost) : all.length ? Math.max(...all) : x.settled || x.created);
}
// Recorre los días y lleva la banca. Con tus apuestas solo suma (real). En la combinada del día apuesta siempre el mismo monto:
// al llegar a la meta se multiplican por diez la meta y el monto, y si se queda en cero empieza otro intento.
function bankRun(list, stake, real) {
  const r = { bank: BANK, from: BANK, goal: BANK * 10, bet: stake, tries: 1, out: "", usd: {}, k: {} };
  for (const [d, [won, lost, , , units]] of list) {
    if (!(won + lost)) continue;
    const bet = real ? stake : Math.min(r.bet, r.bank);
    r.k[d] = bet / stake;
    r.bank += r.usd[d] = units * bet;
    while (r.bank >= r.goal) { r.from = r.goal; r.goal *= 10; r.bet *= 10; }
    if (!real && r.bank < 0.01) Object.assign(r, { bank: BANK, from: BANK, goal: BANK * 10, bet: stake, tries: r.tries + 1, out: d });
  }
  return r;
}
function bankBlock(r, real, first) {
  const won = r.bank - BANK, w = Math.max(0, Math.min(100, (r.bank / r.goal) * 100));
  return `<div class="bank"><span>Banca</span><span class="r">Meta</span><b class="num">${usd(r.bank, false)}</b><b class="num goal r">${usd0(r.goal)}</b>
    <div class="bank-bar" role="img" aria-label="${w.toFixed(0)}% de la meta"><i class="${won < 0 ? "dn" : won ? "up" : ""}" style="width:${w.toFixed(1)}%"></i><u></u></div>
    <span class="${evCls(won)}">${won ? `${usd(won)} desde los ${usd0(BANK)}` : `Empieza con ${usd0(BANK)}`}</span><span class="r">Faltan ${usd(r.goal - r.bank, false)}</span>
    ${real ? "" : `<p class="note">${r.tries > 1 ? `<b>Intento ${r.tries}.</b> ${r.tries > 2 ? `Los ${r.tries - 1} anteriores se quedaron` : "El anterior se quedó"} sin banca: ${usd0((r.tries - 1) * BANK)} perdidos${r.tries > 2 ? ", los últimos" : ""} el ${dayName(r.out).toLowerCase()}. ` : `Simulación desde el ${calDate(first, { day: "numeric", month: "long", year: "numeric" })}. `}De ${usd0(r.from)} a ${usd0(r.goal)} apostando ${usd0(r.bet)} al día; después, hasta ${usd0(r.goal * 10)}.</p>`}</div>`;
}
// importe de una celda: entero y con centavos si caben; en el celular, redondeado
function cash(v) {
  const a = Math.abs(Math.round(v * 100) / 100), s = `${v < 0 ? "−" : v > 0 ? "+" : ""}$`, k = (x) => (x >= 1e6 ? `${(x / 1e6).toFixed(1)}M` : `${(x / 1e3).toFixed(1)}k`).replace(".0", "");
  const full = a >= 1e5 ? k(a) : thousands(a.toFixed(Number.isInteger(a) || a >= 1000 ? 0 : 2));
  return `<b class="num ${evCls(v)}"><span class="c-full">${s}${full}</span><span class="c-mini">${s}${a >= 1000 ? k(a) : a < 10 ? full : Math.round(a)}</span></b>`;
}
$("#open-cal").onclick = opens(() => openCal());
async function openCal(view = "dia") {
  S.calView = view;
  const mine = view === "mias";
  let [h, bets] = await Promise.all([mine ? null : load("history"), mine ? settleBets() : []]);
  if (S.calView !== view) return; // tocó otra vista mientras cargaba
  if (!mine && !h?.days) return openModal(`<h3>Calendario</h3><p>${NO_DATA}</p>`);
  const today = ecDay(Date.now()), months = {}, of = (e) => e && (view === "todo" || e.kind === "dia_todos");
  let days, list; // día → [ganadas, perdidas, nulas, pendientes, unidades]
  const fill = () => {
    days = {};
    const add = (d, x) => /^\d{4}-\d\d-\d\d$/.test(d) && (days[d] = (days[d] || [0, 0, 0, 0, 0]).map((v, i) => v + (x[i] || 0)));
    if (mine) bets.forEach((b) => add(betDay(b), [...["won", "lost", "void", "pending"].map((s) => +(b.status === s)), betProfit(b)]));
    else {
      Object.entries(h.days).forEach(([d, kinds]) => Object.entries(kinds || {}).forEach(([k, x]) => (view === "todo" || k === "dia_todos") && Array.isArray(x) && add(d, x)));
      // lo que ya se decidió en directo y la próxima actualización todavía no sumó
      Object.values(months).forEach((mon) => Object.entries(mon || {}).forEach(([d, es]) => [].concat(es || []).filter(of).forEach((e) => attempt(() => {
        const x = liveDone(e);
        if (x !== e) add(d, [...["won", "lost", "void"].map((s) => +(x.status === s)), -1, x.profit]);
      }))));
    }
    list = Object.keys(days).sort();
  };
  fill();
  const first = [list[0] || today, today].sort()[0], last = [list.at(-1) || today, today].sort()[1];
  const settled = (d) => (days[d] ? days[d][0] + days[d][1] : 0);
  let m = today.slice(0, 7), sel = "", run = null, shown = 8;
  // al abrir un mes se elige el último día jugado; si todavía no hay ninguno, el primero que venga
  const pick = () => { const ds = list.filter((d) => d.startsWith(m)); sel = ds.filter((d) => d <= today).at(-1) || ds[0] || ""; };
  openModal(`<div class="prose"><h3>Calendario</h3>
    <div class="seg daily-seg">${Object.entries(CAL).map(([k, t]) => `<button data-v="${k}" class="${k === view ? "on" : ""}" aria-pressed="${k === view}">${t}</button>`).join("")}</div>
    ${mine && !bets.length ? `<p class="note">Todavía no guardaste apuestas. Cuando juegues la combinada toca «La aposté» y escribe la cuota que te dieron: aquí verás tu dinero de verdad, día por día.</p>` : ""}
    <div id="cal-bank"></div>
    ${stakeInput(mine ? "Valor de 1 unidad" : "Monto por apuesta")}
    <div class="cal-nav"><button id="cal-prev" aria-label="Mes anterior">${ico("back")}</button><h4 id="cal-m" aria-live="polite"></h4><button id="cal-next" aria-label="Mes siguiente">${ico("next")}</button><button class="btn-sm" id="cal-now">Hoy</button><span id="cal-sum"></span></div>
    <div id="cal" class="cal"></div>
    <div id="cal-day"></div>
    <details class="alt"><summary>Cómo se cuenta</summary>
      <p class="note">Cada apuesta cuenta en el día en que se jugó el partido que la decidió, hora de Ecuador. ${mine ? "Aquí solo está lo que guardaste con «La aposté» en este navegador, con la cuota que te dieron." : `Es una simulación desde el primer día con registros. La combinada del día es la de «Todos los mercados» y se paga a su cuota mínima: si tu casa te pagó menos, ganaste menos. Lo que jugaste de verdad está en «Mis apuestas».`}</p>
      ${view === "dia" ? `<p class="note">La banca empieza con ${usd0(BANK)} y apuesta cada día el monto que pongas. Al llegar a ${usd0(BANK * 10)} la meta pasa a ${usd0(BANK * 100)} y el monto también se multiplica por diez, y así en cada nivel. Si queda menos que el monto, apuesta lo que queda; en cero, empieza otro intento.</p>
      <p class="note">Es un camino largo: en 20.000 simulaciones con $10 al día y selecciones como las de aquí, cobrando siempre la cuota mínima se llega a ${usd0(BANK * 10)} en 7 de cada 10 intentos y se tarda unos 7 años. Con lo que paga de media una casa, casi nunca se llega.</p>` : ""}</details></div>`, (el) => {
    const draw = () => {
      const stake = loadStake();
      run = view === "todo" ? null : bankRun(list.map((d) => [d, days[d]]), stake, mine);
      const val = (d) => (run ? run.usd[d] || 0 : days[d][4] * stake);
      const total = (ds) => { const on = ds.filter(settled), n = on.reduce((a, d) => a + settled(d), 0); return n ? { n, won: on.reduce((a, d) => a + days[d][0], 0), v: on.reduce((a, d) => a + val(d), 0) } : null; };
      const cell = (d) => {
        const x = days[d], n = d && settled(d), cls = `cal-d${d === today ? " now" : ""}`, num = d ? `<i>${+d.slice(8)}</i>` : "";
        if (!x) return `<div class="${cls}${!d || d < first ? " off" : ""}">${num}</div>`;
        const v = val(d), how = n > 1 ? `${x[0]} de ${n}` : n ? (x[0] ? "ganada" : "perdida") : x[3] ? "" : "nula", wait = x[3] ? `${x[3]} ${x[3] === 1 ? "pendiente" : "pendientes"}` : "";
        return `<button class="${cls}${n && v ? (v > 0 ? " up" : " dn") : ""}" data-d="${d}" aria-pressed="${d === sel}" aria-label="${[dayName(d), n && usd(v), how, wait].filter(Boolean).join(", ")}">${num}${n ? cash(v) : ""}${how ? `<small>${how}</small>` : ""}${wait ? `<em title="${wait}">${ico("wait")}</em>` : ""}</button>`;
      };
      const len = new Date(Date.UTC(+m.slice(0, 4), +m.slice(5), 0)).getUTCDate(), lead = (new Date(`${m}-01T12:00:00Z`).getUTCDay() + 6) % 7;
      const all = Array.from({ length: Math.ceil((lead + len) / 7) * 7 }, (_, i) => (i < lead || i >= lead + len ? "" : `${m}-${String(i - lead + 1).padStart(2, "0")}`));
      const weeks = Array.from({ length: all.length / 7 }, (_, i) => all.slice(i * 7, i * 7 + 7)), sum = total(all.filter(Boolean));
      $("#cal", el).innerHTML = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do", `<span class="c-full">Semana</span><span class="c-mini">Sem.</span>`].map((t) => `<div class="cal-h">${t}</div>`).join("")
        + weeks.map((w) => { const t = total(w.filter(Boolean)); return w.map(cell).join("") + `<div class="cal-d wk">${t ? `${cash(t.v)}<small>${t.won} de ${t.n}</small>` : ""}</div>`; }).join("");
      $("#cal-bank", el).innerHTML = run ? bankBlock(run, mine, first) : "";
      $("#cal-m", el).textContent = calDate(`${m}-15`, { month: "long", year: "numeric" }).replace(" de ", " ");
      $("#cal-sum", el).innerHTML = sum ? `<b class="num ${evCls(sum.v)}">${usd(sum.v)}</b> <span class="note">${plural(sum.won, "ganada", "ganadas")} de ${sum.n}</span>` : `<span class="note">Sin resultados</span>`;
      $("#cal-prev", el).disabled = m <= first.slice(0, 7);
      $("#cal-next", el).disabled = m >= last.slice(0, 7);
      $("#cal-now", el).hidden = m === today.slice(0, 7);
      $$("[data-d]", el).forEach((b) => (b.onclick = () => {
        sel = b.dataset.d; shown = 8;
        $$("[data-d]", el).forEach((x) => x.setAttribute("aria-pressed", x === b));
        detail().then(() => $("#cal-day", el).firstElementChild?.scrollIntoView({ block: "nearest" })); // que asome sin tapar el mes
      }));
    };
    // lo que se jugó el día tocado
    let rows = [];
    const detail = async () => {
      const box = $("#cal-day", el), d = sel, mon = d.slice(0, 7);
      if (!d) { rows = []; box.innerHTML = ""; return; }
      if (!mine) months[mon] ??= await load(`historial-${mon}`);
      if (d !== sel) return; // tocó otro día mientras cargaba
      rows = mine ? bets.filter((b) => betDay(b) === d) : [].concat(months[mon]?.[d] || []).filter(of);
      const one = rows.length === 1, k = run?.k[d] || 1, name = dayName(d);
      const card = (e) => attempt(() => (mine ? betCard(e, one ? name : cap(dayTag(e.created))) : histRow(e, [one && name, (!one || view === "todo") && esc(kindTxt(e.kind))].filter(Boolean).join(" · "), k))) || "";
      box.innerHTML = !rows.length ? `<p class="note">No se pudo cargar lo que se jugó el ${name.toLowerCase()}. Vuelve a tocar el día en un momento.</p>`
        : (one ? "" : `<h4>${name} · ${rows.length} ${mine ? "apuestas" : "registros"}</h4>`) + rows.slice(0, shown).map(card).join("") + (rows.length > shown ? `<button class="btn-sm" id="cal-more">Ver más (${rows.length - shown})</button>` : "");
      if (rows.length > shown) $("#cal-more", el).onclick = () => { shown += 20; detail(); };
    };
    const go = (to) => { m = to; shown = 8; pick(); draw(); detail(); };
    const step = (n) => { const d = new Date(`${m}-15T12:00:00Z`); d.setUTCMonth(d.getUTCMonth() + n); go(d.toISOString().slice(0, 7)); };
    $("#cal-prev", el).onclick = () => step(-1);
    $("#cal-next", el).onclick = () => step(1);
    $("#cal-now", el).onclick = () => go(today.slice(0, 7));
    $$("[data-v]", el).forEach((b) => (b.onclick = opens(() => openCal(b.dataset.v))));
    bindStake(el, () => { draw(); detail(); });
    S.watch = () => rows.filter((e) => e.status === "pending").flatMap((e) => e.legs);
    // con cada marcador nuevo; los días solo se vuelven a pintar si alguno cambió
    S.onLive = async () => {
      if (mine) bets = await settleBets();
      const was = JSON.stringify(days);
      fill();
      if (JSON.stringify(days) !== was) draw();
      detail();
    };
    pick(); draw();
    detail().then(() => { S.onLive?.(); liveTick(); });
  }, true);
}

// ---------- lateral ----------
// las cuotas van en orden local / (empate) / visitante; el nombre «A @ B» es visitante @ local
function arbSide(x, i) {
  const at = x.event.includes(" @ "), [a, b] = x.event.split(at ? " @ " : " vs ");
  const two = at ? [b, a] : [a, b];
  return x.odds.length === 3 ? [two[0], "Empate", two[1]][i] : two[i];
}
function renderSide() {
  const p = S.data.picks;
  const findEv = (x) => S.events.find((e) => e.vkey === `${x.sport}|${x.event}`);
  const panel = (id, html) => attempt(() => ($(id).innerHTML = p ? html() : `<div class="empty">${NO_DATA}</div>`), $(id));
  panel("#side-value", () => p.value?.length ? p.value.slice(0, 12).map((x, i) => `<div class="vrow" data-i="${i}">
      <div class="t"><span>${crests(`${x.sport}|${x.event}`)}${x.sport === "Fútbol" ? "" : `<span class="note">${esc(x.sport)}</span> `}${esc(x.event)}</span><span>${hhmm(x.when)}</span></div>
      <div class="m"><span><b>${esc(x.pick)}</b> <span class="note">${esc(x.market)}</span>${x.consensus ? ` <span class="badge-ok" title="Doble confirmación: la cuota supera también el promedio de todas las casas (Kaunitz et al. 2017). En backtest: ROI +15.8% vs +5.1% sin ella.">${ico("ok2", "Doble confirmación")}</span>` : ""}${x.warning ? ` <span class="warn" title="${esc(x.warning)}">${ico("warn")}</span>` : ""} ${tag(x)}</span><span class="num">${dec(x.odds)}${x.book ? ` <span class="note">${esc(x.book)}</span>` : ""} <span class="pos">${evTxt(x.ev)}</span> <a class="bet-mini" data-b="${i}" title="La aposté" aria-label="La aposté">${ico("save")}</a></span></div><div class="m"><span class="note">Conviene en tu casa desde</span><b class="num">${minOdd(x.prob)}</b></div></div>`).join("")
    : `<div class="empty">Sin picks con value ahora mismo.</div>`);
  $$("#side-value .bet-mini").forEach((a) => (a.onclick = (ev) => { ev.stopPropagation(); const x = p.value[+a.dataset.b]; betDialog([legFromServer(x)], x.prob, x.odds); }));
  $$("#side-value .vrow").forEach((r) => (r.onclick = () => { const e = findEv(p.value[+r.dataset.i]); if (e) { setSport(e.sport); select(e.id); } }));
  panel("#side-arbs", () => p.arbs?.length ? p.arbs.map((x) => `<div class="vrow"><div class="t"><span>${esc(x.event)}</span><span class="pos">+${pct(x.margin, 2)}</span></div>${x.odds.map((o, i) => `<div class="m"><span><b>${esc(arbSide(x, i))}</b> <span class="note">${esc(x.books?.[i] || "")}</span></span><span class="num">${dec(o)} <span class="note">pon ${x.stakes_pct[i].toFixed(0)}%</span></span></div>`).join("")}</div>`).join("") + `<p class="note" style="padding:8px 14px;margin:0">Revisa que tus casas paguen esas mismas cuotas: si una baja, deja de ser arbitraje.</p>`
    : `<div class="empty">Sin arbitrajes en las cuotas de referencia. Para tus casas usa la calculadora.</div>`);
  renderDaily(p?.daily);
  panel("#side-parlays", () => p.parlays?.length ? p.parlays.map((c) => `<div class="vrow"><div class="t"><span>${c.legs.length} partidos · prob. ${pct(c.prob)}</span><span class="pos">${evTxt(c.ev)}</span></div>
      ${c.legs.map((l) => `<div class="m"><span><b>${esc(l.pick)}</b> <span class="note">${esc(l.event)}</span> ${tag(l)}</span><span class="num">${dec(l.odds)}${l.book ? ` <span class="note">${esc(l.book)}</span>` : ""}</span></div>`).join("")}
      <div class="m"><span class="note">${c.same_book ? `Cuota combinada ${dec(c.odds)}` : `Casas distintas: búscala en una sola casa`}</span><span class="num">mín. ${dec(c.min_odds)}</span></div></div>`).join("")
    : `<div class="empty">Hacen falta al menos dos picks con value en partidos distintos.</div>`);
  renderSlip();
  const meta = S.data.meta;
  if (meta) $("#updated").innerHTML = `Actualizado ${dayLabel(meta.updated).toLowerCase()} a las ${hhmm(meta.updated)}${meta.errors?.length ? " · hubo errores en la última actualización" : ""}${meta.missing?.length ? ` · falta la clave de ${esc(meta.missing.join(" y "))} en GitHub` : ""}${meta.coverage?.length ? ` · ${ico("warn")} ${meta.coverage.length} partidos programados sin modelo` : ""}`;
  if (meta?.coverage?.length) $("#updated").title = "Partidos programados en ligas seguidas que la página no muestra (ESPN, TheSportsDB o Wikipedia):\n" + meta.coverage.join("\n");
}

// ---------- combinada del día ----------
S.dailyMode = "all";
const DAILY = { all: "Todos los mercados", multi: "Varios días", odds: "Con cuotas reales" };
const isOpen = (c) => c.legs.every((l) => !started(l.when));
const NEW_DAY = "La de hoy sale entre las 6:00 y las 7:15.";
// Lo que paga 1xBet por la combinada del día. Su precio, la probabilidad y la mínima son siempre del mismo momento
const housePays = (c) => (typeof c.house?.odds === "number" && c.house.odds > 1 ? c.house.odds : 0);
const houseCls = (c) => { const o = housePays(c); return !o ? "" : o >= c.min_odds ? "pos" : c.prob * o < 1 ? "neg" : ""; };
function houseNote(c) {
  if (!c.house) return "";
  const o = housePays(c), k = houseCls(c), lose = Math.round((1 - c.prob * o) * 100), at = c.house.at;
  // onexbet.py (LAST) pide otra vez las cuotas en los 90 minutos antes del primer partido, si las que hay ya tienen un rato
  const first = Math.min(...c.legs.map((l) => Date.parse(l.when))), again = Date.now() < first - 90 * 60e3 && Date.parse(at) < first - 180 * 60e3;
  if (!o) return `<p class="house">1xBet ${c.legs.some((l) => l.house) ? "solo tiene precio para una de las dos" : "no tiene precio en los datos para estos partidos"}. Compara tu casa con la mínima.</p>`;
  return `<p class="house"><b class="${k}">1xBet ${k === "pos" ? "llega" : k ? "no llega" : "no llega por poco"}: paga ${dec(o)}</b>${Date.parse(at) ? ` (${isToday(at) ? "" : "ayer "}a las ${hhmm(at)})` : ""}.${
    k === "pos" ? "" : k ? ` A ese precio se ${lose > 1 ? `pierden unos $${lose}` : "pierde $1 o menos"} de cada $100 a la larga.` : " A ese precio, a la larga ni ganas ni pierdes."}${
    !again ? "" : k === "pos" ? " Un precio así suele bajar antes del partido." : " Se vuelve a mirar cerca de una hora antes del primer partido."}</p>`;
}
// «La aposté» de una combinada del día: con la cuota de 1xBet si se sabe y no sueles apostar en otra casa
function betDaily(c, odds) {
  const h = !odds && housePays(c) && ["", "1xBet"].includes(store.get("lj_book") || "") ? c.house : null;
  betDialog(c.legs.map(legFromServer), c.prob, h ? h.odds : odds ? c.odds : c.min_odds, h ? "1xBet" : "");
}
// tablero de una combinada: columnas alineadas, marcador de cada partido y ✓ o ✗ por pata
function comboCard(c, odds, title) {
  const x3 = !odds && c.legs.some((l) => l.house), now = comboNow(c.legs, c.status);
  const nums = (p, v, h) => `<span class="num">${pct(p, 0)}</span><b class="num">${v}</b>${x3 ? h : ""}`;
  return `<div class="combo${x3 ? " x3" : ""}"><div class="combo-h"><b>${title}</b><b class="${now.cls}">${now.txt === "pendiente" ? "" : now.txt}</b></div>
    <div class="leg leg-h" aria-hidden="true"><span>Prob.</span><span>${odds ? "Cuota" : "Mín."}</span>${x3 ? "<span>1xBet</span>" : ""}</div>
    ${c.legs.map((l) => legCard(l, nums(l.prob, dec(odds ? l.odds : l.min_odds), `<span class="num">${l.house ? dec(l.house) : "—"}</span>`))).join("")}
    <div class="leg leg-t"><b>${c.legs.length === 2 ? "Las dos juntas" : `Las ${c.legs.length} juntas`}</b>${nums(c.prob, dec(odds ? c.odds : c.min_odds), `<b class="num ${houseCls(c)}">${housePays(c) ? dec(housePays(c)) : "—"}</b>`)}</div></div>`;
}
const renderDaily = (d) => attempt(() => drawDaily(d), $("#side-daily"));
function drawDaily(d) {
  const box = $("#side-daily");
  if (!d) { box.innerHTML = `<div class="empty">${S.data.picks ? "La última actualización no pudo calcularla. Vuelve a mirar en una hora." : NO_DATA}</div>`; return; }
  const m = d[S.dailyMode] || S.dailyMode === "odds" ? S.dailyMode : "odds", odds = m === "odds", a = odds ? d : d[m], b = a.best, p = a.prev, r = a.rules;
  const note = (t) => `<p class="note">${t}</p>`;
  const list = (t, legs, sub) => (legs?.length ? `<details class="alt"><summary>${t} (${legs.length})</summary>${legs.map((l) => legLine(l, dec(l.odds)) + (sub && l.why ? `<p class="note warn-note">${esc(l.why)}</p>` : "")).join("")}</details>` : "");
  const main = !b ? `<div class="empty">${odds ? "Hoy no hay dos selecciones con cuota real que cumplan las reglas. Mira «Todos los mercados»." : "Hoy no hay pares que cumplan las reglas."}</div>`
    : comboCard(b, odds, b.day ? cap(dayOf(b.day)) : "Hoy")
    + (isOpen(b) ? `${houseNote(b)}<div class="row-btns"><button class="btn-sm btn-bet" id="daily-bet">La aposté</button><button class="btn-sm" id="daily-add">Pasar a Mi combinada</button></div>
        ${note(odds ? `${b.ev >= 0 ? "Con value a estas cuotas." : "Sin value: la casa cobra margen."} Juégala solo si tu casa paga <b>${dec(b.min_odds)}</b> o más por las dos juntas.${b.same_book ? "" : " Estas cuotas son de casas distintas: búscala entera en una sola."}`
      : `Juégala solo si tu casa paga <b>${dec(b.min_odds)}</b> o más por las dos juntas.${b.legs.some((l) => tierOf(l) === 2) ? " «Solo modelo» no es un aviso: es que no hay cuotas del mercado con que comparar esa selección." : ""}`)}`
      : b.day && dayOf(b.day) !== "hoy" ? note(NEW_DAY) : m === "multi" ? note("Se paga cuando termina el último partido.") : "")
    + (b.repeat ? note("Repite un pick de otra combinada del día, así que no cuenta en el Historial.") : "");
  box.innerHTML = `<div class="seg daily-seg">${Object.entries(DAILY).filter(([k]) => k === "odds" || d[k]).map(([k, t]) => `<button data-m="${k}" class="${k === m ? "on" : ""}" aria-pressed="${k === m}">${t}</button>`).join("")}</div>${main}
    ${p ? ((c) => `<div class="combo prev"><div class="combo-h"><b>${cap(dayOf(p.day))}</b><b class="${c.cls}">${c.txt}</b></div>${p.legs.map((l) => legLine(l)).join("")}</div>`)(comboNow(p.legs, p.status)) : ""}
    ${a.alternatives?.length ? `<details class="alt"><summary>Más opciones${m === "multi" ? "" : " de hoy"} (${a.alternatives.length})</summary>${a.alternatives.map((c, i) => comboCard(c, odds, `Opción ${i + 2}`)).join("")}</details>` : ""}
    ${odds && !b ? list("Califican", d.legs) + list("Casi califican", d.near, true) : ""}
    <details class="alt"><summary>Cómo se elige</summary>${odds ? note(`Cada pata con cuota de ${r.min_odd} a ${r.max_odd}, modelo y mercado de acuerdo (ambos con ${pct(r.min_prob, 0)} o más y a menos de ${Math.round(r.max_diff * 100)} puntos), sin avisos y solo partidos de hoy que aún no empiezan.`)
      : note(`Dos selecciones de partidos distintos${a.candidates ? `, entre ${a.candidates} candidatas` : ""} de todos los mercados (goles, doble oportunidad, córners, tarjetas, tiros al arco, ganador y props de NFL/NHL), con ${pct(r.p_lo, 0)} a ${pct(r.p_hi, 0)} de probabilidad cada una y cuota justa de ${dec(r.fair_lo)} a ${dec(r.fair_hi)} entre las dos. ${m === "multi" ? "Sale el par más probable, con ventaja para lo que respalda el mercado. Mezcla partidos de hoy, mañana y pasado mañana, sin usar los de «Todos los mercados»."
        : "Si 1xBet tiene precio, sale el par que mejor paga para su probabilidad; si no, el más probable, con ventaja para lo que respalda el mercado. Solo partidos de hoy (hora de Ecuador) y con la hora confirmada."}`)
        + note(`${TAGS[1]} La probabilidad mezcla el modelo con las cuotas del mercado. En 5.000 partidos pasados, las selecciones así prometían 83% y se cumplió el 83%.`)
        + note(`${TAGS[2]} No hay cuotas del mercado para esa selección y la probabilidad sale solo del modelo. En 5.265 partidos pasados de ligas sin cuotas, prometían 83% y se cumplió el 82%.`)
        + note(m === "multi" ? "Los datos no traen la cuota de tu casa para estos mercados: por eso se da la mínima (Mín.)."
          : "1xBet es la única de tus casas que está en los datos. Tiene la NBA y las ligas medianas y grandes, pero no «Marca el…», córners, tarjetas ni jugadores. Con las demás, compara tú con la mínima (Mín.).")
        + (m === "multi" ? "" : note("Cerca de una hora antes del primer partido se vuelven a mirar la probabilidad, la mínima y el precio: si un equipo llega peor, su cuota sube y la mínima también. Si por la mañana 1xBet no llegaba, mira otra vez entonces; si ya llegaba, ese precio suele bajar."))}${note(`Queda fija con su primera publicación de la mañana y se liquida sola en el Historial${m === "all" ? ", a la mínima de esa primera publicación" : ""}.`)}</details>`;
  $$(".daily-seg button", box).forEach((x) => (x.onclick = () => { S.dailyMode = x.dataset.m; renderDaily(d); }));
  if ($("#daily-bet")) $("#daily-bet").onclick = () => betDaily(b, odds);
  if ($("#daily-add")) $("#daily-add").onclick = () => b.legs.forEach((l) => {
    const ev = S.events.find((e) => e.vkey === `${l.sport}|${l.event}`);
    if (ev) addLeg(ev, `d:${l.market}:${l.pick}`, odds ? `${l.pick} (${l.market})` : l.pick, l.prob, l.spec);
  });
}

const ecDay = (t) => new Date(new Date(t).getTime() - 5 * 3600e3).toISOString().slice(0, 10); // AAAA-MM-DD, hora de Ecuador
function dayTag(w) {
  if (isNaN(Date.parse(w))) return "";
  const d = Math.round((new Date(ecDay(w)) - new Date(ecDay(Date.now()))) / 864e5);
  return { 0: "hoy", 1: "mañana", "-1": "ayer" }[d] || new Date(w).toLocaleDateString("es-EC", { weekday: "short", day: "numeric", month: "short", timeZone: TZ }).replace(/[,.]/g, "");
}

// ---------- navegación ----------
function setSport(s) {
  S.sport = s; S.league = "";
  document.body.classList.remove("show-detail"); // en el celular el partido abierto taparía la lista nueva
  $$("#sports button").forEach((b) => b.classList.toggle("on", b.dataset.sport === s));
  renderFilter(); renderList(); liveTick();
}
$$("#sports button[data-sport]").forEach((b) => (b.onclick = () => { S.sel = null; setSport(b.dataset.sport); }));
$$("#day-seg button").forEach((b) => (b.onclick = () => { S.day = b.dataset.day; $$("#day-seg button").forEach((x) => x.classList.toggle("on", x === b)); renderList(); }));
$$(".mnav [data-open]").forEach((b) => (b.onclick = () => $("#" + b.dataset.open).click()));
$("#only-value").onchange = (e) => { S.onlyValue = e.target.checked; renderList(); };

/* ---------- aviso de datos viejos ---------- */
const STALE_MIN = 120;
// loaded: datos que muestra esta pestaña; published: los últimos que hay en el servidor (o null si no se pudo mirar)
function staleState(loaded, published, now) {
  const age = Math.floor((now - Date.parse(loaded)) / 60000);
  if (!(age >= STALE_MIN)) return null;
  if (published && Date.parse(published) > Date.parse(loaded)) return { kind: "reload", age };
  // El reloj descansa de 00:00 a 06:00 de Ecuador (UTC-5) y su primera vuelta puede llegar hasta pasadas las 07:00
  const ec = new Date(now - 5 * 3600000), min = ec.getUTCHours() * 60 + ec.getUTCMinutes();
  return { kind: min < 435 && age < 9 * 60 ? "night" : "stale", age };
}
const ageTxt = (m) => (m < 1440 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${Math.floor(m / 1440)} día${m >= 2880 ? "s" : ""}`);
// fuentes que llevan rato sin responder y deportes que la última actualización no pudo recalcular
const SOURCES = { ESPN: "Los partidos y marcadores de NBA, NFL, NHL, MLB y tenis pueden ir con retraso.", "football-data": "Las cuotas de referencia del fútbol pueden ser viejas.",
  "The Odds API": "Las cuotas de varias casas y los picks de value no se actualizan.", TheSportsDB: "Pueden faltar partidos de ligas de fútbol pequeñas.", Wikipedia: "Pueden faltar partidos de algunas copas de fútbol.",
  "API-Football": "Es un respaldo: algunos resultados de fútbol pueden tardar más." };
const GAP_MIN = 100; // un fallo suelto no es noticia: se avisa cuando ya van al menos dos actualizaciones seguidas
function sourceNotes(d) {
  const gap = (t) => Math.floor((Date.parse(d.meta?.updated) - Date.parse(t)) / 6e4), out = [];
  const old = Object.entries({ futbol: "Fútbol", nba: "NBA", nfl: "NFL", nhl: "NHL", mlb: "MLB", tenis: "Tenis" }).filter(([k]) => gap(d[k]?.at) >= GAP_MIN);
  if (old.length) out.push(`<b>Sin actualizar:</b> ${old.map(([k, n]) => `${n} (hace ${ageTxt(gap(d[k].at))})`).join(", ")}.`);
  for (const [n, s] of Object.entries(d.meta?.sources || {})) {
    if (SOURCES[n] && gap(s?.since) >= GAP_MIN) out.push(`<b>${n} no responde desde ${dayTag(s.since)} a las ${hhmm(s.since)}.</b> ${SOURCES[n]}`);
  }
  for (const n of d.meta?.missing || []) if (SOURCES[n]) out.push(`<b>Falta la clave de ${n} en GitHub.</b> ${SOURCES[n]}`);
  return out;
}
function renderStale(published = null, now = Date.now()) {
  const box = $("#stale"), loaded = S.data.meta?.updated;
  const st = loaded ? staleState(loaded, published, now) : null;
  const notes = st ? [] : !loaded ? [`<b>No se pudo comprobar de cuándo son los datos.</b> Recarga la página antes de decidir nada.`] : attempt(() => sourceNotes(S.data)) || [];
  box.classList.toggle("hidden", !st && !notes.length);
  if (!st) { box.innerHTML = notes.map((t) => `<span>${t}</span>`).join(""); return; }
  const txt = {
    reload: "Ya hay datos más nuevos: recarga la página para verlos.",
    night: "De madrugada la página no se actualiza; vuelve a hacerlo entre las 6:00 y las 7:15 (hora de Ecuador). Las cuotas pueden haber cambiado.",
    stale: "La actualización automática va con retraso. Las cuotas y las alineaciones pueden haber cambiado: compruébalas en tu casa antes de apostar.",
  }[st.kind];
  box.innerHTML = `<span><b>Datos de hace ${ageTxt(st.age)}.</b> ${txt}</span><button class="ghost" style="display:inline-block">Recargar</button>`;
  $("button", box).onclick = () => location.reload();
}
async function checkStale() {
  renderStale();
  if ($("#stale").classList.contains("hidden")) return;
  try {
    const r = await fetch("data/meta.json", { cache: "no-store" });
    if (r.ok) renderStale((await r.json()).updated);
  } catch { /* sin conexión: queda el aviso normal */ }
}
setInterval(checkStale, 5 * 60000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) checkStale(); });

(async () => {
  const names = ["meta", "picks", "nba", "futbol", "nfl", "nhl", "mlb", "tenis"];
  const got = await Promise.all(names.map(load));
  S.data = Object.fromEntries(names.map((n, i) => [n, got[i]]));
  const pk = S.data.picks;
  if (pk) {
    const open = (list, ok) => (Array.isArray(list) ? list : []).filter((x) => attempt(() => ok(x)));
    const leg = (x) => x.event && x.pick && x.prob > 0 && x.odds > 1 && Date.parse(x.when) > Date.now();
    pk.value = open(pk.value, leg);
    pk.arbs = open(pk.arbs, (x) => x.odds.length && Date.parse(x.when) > Date.now());
    pk.parlays = open(pk.parlays, (c) => c.legs.length && c.legs.every(leg));
  }
  for (const step of [buildEvents, renderSide, checkStale, liveTick, () => setSport(S.events.some((e) => e.values.length) ? "value" : "futbol"), receiveLink, readyFind]) attempt(step);
})();
