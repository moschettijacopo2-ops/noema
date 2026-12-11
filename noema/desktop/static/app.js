"use strict";
const TOKEN = document.querySelector('meta[name="noema-token"]').content;
const $ = (s, el = document) => el.querySelector(s);
const KIND = { text: ["Testo", "📄"], document: ["Documento", "📑"], image: ["Immagine", "🖼️"], audio: ["Audio", "🎧"], video: ["Video", "🎬"] };
const PROV = { assistant: "assistente", heuristic: "euristica", extractor: "estratto" };
const S = { lib: null, filter: { kind: null, level: null }, levels: null, level: 2, files: [], current: null, tab: "overview", polling: null };

function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function hsize(n) { const u = ["B", "KB", "MB", "GB"]; let i = 0; while (n >= 1024 && i < 3) { n /= 1024; i++; } return (i ? n.toFixed(1) : n) + " " + u[i]; }
function ftime(t) { if (t == null) return ""; t = Math.max(0, +t); const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = Math.floor(t % 60); return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0"); }
function toast(msg, ms = 3200) { const t = $("#toast"); t.textContent = msg; t.classList.add("show"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), ms); }
function url(path, params = {}) { const u = new URL(path, location.origin); u.searchParams.set("t", TOKEN); for (const [k, v] of Object.entries(params)) u.searchParams.set(k, v); return u.toString(); }
async function api(path, opts = {}) {
  const r = await fetch(path.startsWith("/api") ? path : "/api/" + path, { ...opts, headers: { "X-Noema-Token": TOKEN, ...(opts.body && !(opts.body instanceof Blob) ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) } });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}
const post = (p, body) => api(p, { method: "POST", body: JSON.stringify(body) });
function highlight(text, terms) {
  let h = esc(text);
  for (const t of terms || []) { if (t.length < 3) continue; h = h.replace(new RegExp("(" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\w*)", "gi"), "<mark>$1</mark>"); }
  return h;
}

/* ---------------------------------------------------------------- libreria */
async function loadLibrary() {
  S.lib = await api("library");
  $("#folder").value = S.lib.folder;
  const st = S.lib.stats;
  $("#stats").innerHTML = `
    <div class="stat"><b>${st.archives}</b><span>archivi</span></div>
    <div class="stat"><b>${st.ratio ? "×" + st.ratio : "—"}</b><span>riduzione</span></div>
    <div class="stat"><b>${hsize(st.source_bytes)}</b><span>originali</span></div>
    <div class="stat"><b>${hsize(st.archive_bytes)}</b><span>archivi</span></div>`;
  renderFilters(); renderGrid();
}
function renderFilters() {
  const kinds = S.lib.stats.by_kind || {};
  $("#f-kind").innerHTML = [`<button class="chip ${!S.filter.kind ? "on" : ""}" data-k="">Tutti</button>`]
    .concat(Object.keys(KIND).filter(k => kinds[k]).map(k => `<button class="chip ${S.filter.kind === k ? "on" : ""}" data-k="${k}">${KIND[k][1]} ${KIND[k][0]} <small>${kinds[k]}</small></button>`)).join("");
  $("#f-level").innerHTML = [`<button class="chip ${S.filter.level == null ? "on" : ""}" data-l="">Tutti</button>`]
    .concat([0, 1, 2, 3].map(l => `<button class="chip ${S.filter.level === l ? "on" : ""}" data-l="${l}">L${l}</button>`)).join("");
}
function renderGrid() {
  const items = S.lib.archives.filter(a => !a.error && (!S.filter.kind || a.kind === S.filter.kind) && (S.filter.level == null || a.level === S.filter.level));
  $("#grid-count").textContent = items.length + " archivi";
  if (!S.lib.archives.length) {
    $("#grid").innerHTML = `<div class="empty" style="grid-column:1/-1"><p style="font-size:2.5rem">◈</p><p><b>La libreria è vuota.</b></p><p>Crea il primo archivio con <b>＋ Nuovo archivio</b> o trascina file in questa finestra.</p></div>`;
    return;
  }
  $("#grid").innerHTML = items.map(a => `
    <article class="card" tabindex="0" data-rel="${esc(a.rel)}">
      <div class="thumb" ${a.has_thumb ? `style="background-image:url('${url("/api/thumb", { rel: a.rel })}')"` : (a.palette || []).length ? `style="background:linear-gradient(90deg,${a.palette.join(",")})" title="Solo palette: pixel non conservati"` : ""}>${a.has_thumb || (a.palette || []).length ? "" : KIND[a.kind][1]}</div>
      <div class="body">
        <div class="title">${esc(a.title)}</div>
        <div class="badges"><span class="badge lvl">L${a.level}</span><span class="badge">${KIND[a.kind][0]}</span><span class="badge">×${a.ratio}</span>${a.enriched ? '<span class="badge ai">arricchito</span>' : ""}</div>
        <div class="sum">${esc(a.summary)}</div>
      </div>
    </article>`).join("") + S.lib.archives.filter(a => a.error).map(a => `<article class="card"><div class="body"><div class="title">⚠ ${esc(a.rel)}</div><div class="sum">${esc(a.error)}</div></div></article>`).join("");
}
function show(view) { for (const v of ["grid", "search", "detail"]) $("#view-" + v).hidden = v !== view; window.scrollTo(0, 0); }

/* ---------------------------------------------------------------- ricerca */
let searchTimer;
async function doSearch(q) {
  if (!q.trim()) { show(S.current ? "detail" : "grid"); return; }
  const res = await api("search?" + new URLSearchParams({ q, kind: S.filter.kind || "" }));
  show("search");
  $("#results").innerHTML = res.length ? res.map(r => `
    <div class="result" data-rel="${esc(r.archive)}" data-q="${esc(q)}">
      <div><b>${esc(r.title)}</b> <span class="badge lvl">L${r.level}</span> <span class="badge">${KIND[r.kind][0]}</span> <span class="muted" style="font-size:.8rem">${esc(r.archive)}</span></div>
      ${r.hits.map(h => `<div class="hit"><span class="loc">${h.page ? "p. " + h.page : h.time != null ? h.time : esc(fieldName(h.field))}</span>${highlight(h.snippet || "", h.matched)}</div>`).join("")}
    </div>`).join("") : `<div class="empty">Nessun risultato per «${esc(q)}».</div>`;
}
function fieldName(f) { return { title: "titolo", summary: "sintesi", keywords: "parole chiave", topics: "argomenti", entities: "entità", description: "descrizione", facts: "fatto", segment: "testo" }[f] || f; }

/* ---------------------------------------------------------------- dettaglio */
async function openArchive(rel, tab = "overview", q = "") {
  try { S.current = await api("archive?" + new URLSearchParams({ rel })); } catch (e) { toast("Errore: " + e.message); return; }
  S.tab = tab; S.q = q; renderDetail(); show("detail");
}
function provTag(field) { const p = (S.current.manifest.provenance || {})[field]; return p ? `<span class="prov ${p}" title="provenienza">${PROV[p] || p}</span>` : ""; }
function renderDetail() {
  const A = S.current, i = A.info, s = A.semantic;
  const tabs = [["overview", "Panoramica"], ["content", A.info.kind === "audio" || A.info.kind === "video" ? "Media e trascrizione" : "Contenuto"]];
  if (A.assets.some(x => x.type === "PREV" && /^(frames|pages|images)\//.test(x.name))) tabs.push(["gallery", A.info.kind === "video" ? "Scene" : "Pagine e immagini"]);
  tabs.push(["loss", "Perdite"], ["rebuild", "Ricostruisci"], ["enrich", "Arricchisci"], ["tech", "Tecnico"]);
  $("#view-detail").innerHTML = `
    <div class="detail-head">
      <button class="back ghost" id="btn-back">← Libreria</button>
      <div style="flex:1;min-width:0">
        <h2>${esc(s.title)}</h2>
        <div class="badges" style="margin-top:.35rem"><span class="badge lvl">${esc(i.level_name)}</span><span class="badge">${KIND[i.kind][0]} · ${esc(i.source.mime)}</span>${i.enriched_by_assistant ? '<span class="badge ai">semantica da assistente</span>' : '<span class="badge">semantica euristica</span>'}${s.language && s.language !== "und" ? `<span class="badge">lingua: ${esc(s.language)}</span>` : ""}</div>
        <div class="sizes">${esc(i.source.filename)} · ${hsize(i.source.bytes)} → <b>${hsize(i.archive_bytes)}</b> (×${i.ratio})</div>
      </div>
    </div>
    <nav class="tabs">${tabs.map(([k, l]) => `<button data-tab="${k}" class="${S.tab === k ? "on" : ""}">${l}</button>`).join("")}</nav>
    <div id="tab"></div>`;
  ({ overview: tabOverview, content: tabContent, gallery: tabGallery, loss: tabLoss, rebuild: tabRebuild, enrich: tabEnrich, tech: tabTech }[S.tab] || tabOverview)($("#tab"));
}
function mediaBlock(A) {
  const has = (f, n) => A.assets.some(x => x.type === f && x.name === n);
  const a = (f, n) => url("/api/asset", { rel: A.rel, fourcc: f, name: n });
  if (has("PRXY", "proxy.mp4")) return `<div class="media"><video id="player" controls preload="metadata" src="${a("PRXY", "proxy.mp4")}"></video><p class="muted" style="font-size:.78rem">Proxy L3 a qualità ridotta.</p></div>`;
  if (has("PRXY", "proxy.opus")) return `<div class="media"><audio id="player" controls preload="metadata" src="${a("PRXY", "proxy.opus")}"></audio><p class="muted" style="font-size:.78rem">Proxy L3 mono a bassa velocità.</p></div>`;
  if (has("PRXY", "proxy.webp")) return `<div class="media"><img src="${a("PRXY", "proxy.webp")}" alt="${esc(A.semantic.title)}"><p class="muted" style="font-size:.78rem">Proxy L3 (max 768 px).</p></div>`;
  if (has("PREV", "thumb.webp")) return `<div class="media"><img src="${a("PREV", "thumb.webp")}" style="width:100%;image-rendering:auto" alt=""><p class="muted" style="font-size:.78rem">Miniatura L2 (160 px) ingrandita: dettagli non recuperabili.</p></div>`;
  const st = A.structure, v = A.semantic.visual || {};
  if (A.info.kind === "image") {
    if (st.color_grid) { const c = st.grid_cols || 8; return `<div class="schematic" style="aspect-ratio:${v.aspect_ratio || 1.5}"><div class="grid8" style="grid-template-columns:repeat(${c},1fr);height:100%">${st.color_grid.map(x => `<span style="background:${x}"></span>`).join("")}</div><div class="note">Rappresentazione schematica: i pixel non sono conservati.</div></div>`; }
    if (v.palette) return `<div class="schematic" style="aspect-ratio:${v.aspect_ratio || 1.5};display:flex">${v.palette.map(p => `<span style="flex:${p.share};background:${p.hex}"></span>`).join("")}<div class="note">Solo palette: i pixel non sono conservati a questo livello.</div></div>`;
  }
  const fr = A.segments.find(x => x.frame);
  if (fr) return `<div class="media"><img src="${a("PREV", fr.frame)}" alt=""></div>`;
  return "";
}
function tabOverview(el) {
  const A = S.current, s = A.semantic, v = s.visual || {};
  const ents = {}; for (const e of s.entities || []) (ents[e.type] = ents[e.type] || []).push(e);
  const media = mediaBlock(A);
  el.innerHTML = `<div class="two"><div>
      ${s.summary?.short ? `<div class="panel"><h4>Sintesi ${provTag("summary")}</h4><p>${esc(s.summary.short)}</p>${s.summary.long && s.summary.long !== s.summary.short ? `<details><summary class="muted">Sintesi estesa</summary><p>${esc(s.summary.long)}</p></details>` : ""}</div>` : ""}
      ${s.description && s.description !== s.summary?.long ? `<div class="panel"><h4>Descrizione ${provTag("description")}</h4><p>${esc(s.description)}</p></div>` : ""}
      ${(s.facts || []).length ? `<div class="panel"><h4>Fatti ${provTag("facts")}</h4><ul>${s.facts.map(f => `<li>${esc(f.text)}${f.segment ? ` <span class="muted">(${esc(f.segment)})</span>` : ""}</li>`).join("")}</ul></div>` : ""}
      ${(s.keywords || []).length ? `<div class="panel"><h4>Parole chiave ${provTag("keywords")}</h4><div class="chips">${s.keywords.map(k => `<span class="chip">${esc(k.term)}</span>`).join("")}</div>${(s.topics || []).length ? `<h4 style="margin-top:.8rem">Argomenti</h4><div class="chips">${s.topics.map(k => `<span class="chip">${esc(k)}</span>`).join("")}</div>` : ""}</div>` : ""}
      ${Object.keys(ents).length ? `<div class="panel"><h4>Entità ${provTag("entities")}</h4>${Object.entries(ents).map(([t, l]) => `<div style="margin:.3rem 0"><span class="muted" style="font-size:.78rem">${esc(t)}</span><div class="chips">${l.map(e => `<span class="chip">${esc(e.text)}${e.count > 1 ? ` <small>×${e.count}</small>` : ""}</span>`).join("")}</div></div>`).join("")}</div>` : ""}
      ${s.notes ? `<div class="panel"><h4>Note dell'assistente</h4><p>${esc(s.notes)}</p></div>` : ""}
    </div><div>
      ${media ? `<div class="panel">${media}</div>` : ""}
      ${v.palette ? `<div class="panel"><h4>Colori</h4><div class="swatches">${v.palette.map(p => `<span title="${esc(p.name)} ${Math.round(p.share * 100)}%" style="flex:${p.share};background:${p.hex}"></span>`).join("")}</div><div class="chips">${v.palette.map(p => `<span class="chip">${esc(p.name)} <small>${Math.round(p.share * 100)}%</small></span>`).join("")}</div>${v.setting || v.people || v.objects ? `<table class="tbl" style="margin-top:.6rem">${[["Ambiente", v.setting], ["Persone", v.people], ["Oggetti", Array.isArray(v.objects) ? v.objects.join(", ") : v.objects], ["Stile", v.style]].filter(r => r[1]).map(r => `<tr><th>${r[0]}</th><td>${esc(r[1])}</td></tr>`).join("")}</table>` : ""}</div>` : ""}
      ${A.structure.envelope ? `<div class="panel"><h4>Andamento del volume</h4><canvas class="env" id="env"></canvas><p class="muted" style="font-size:.78rem">Attività sonora ${Math.round((A.structure.audio_stats?.active_ratio || 0) * 100)}% · picco ${A.structure.audio_stats?.peak_dbfs} dBFS</p></div>` : ""}
      <div class="panel loss bad"><h4>Non recuperabile</h4><ul>${(A.loss.not_recoverable || []).slice(0, 4).map(x => `<li>${esc(x)}</li>`).join("")}</ul>${(A.loss.not_recoverable || []).length > 4 ? `<a href="#" data-tab="loss" class="link">tutte le perdite…</a>` : ""}</div>
    </div></div>`;
  drawEnvelope();
}
function drawEnvelope() {
  const c = $("#env"); if (!c) return; if (!c.clientWidth) { requestAnimationFrame(drawEnvelope); return; }
  const env = S.current.structure.envelope; const dpr = devicePixelRatio || 1;
  c.width = c.clientWidth * dpr; c.height = c.clientHeight * dpr; const g = c.getContext("2d");
  g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#4b5bdc"; const w = c.width / env.length, mid = c.height / 2;
  env.forEach((v, i) => { const h = Math.max(1, v * mid * .95); g.fillRect(i * w, mid - h, Math.max(1, w - .5), h * 2); });
}
function tabContent(el) {
  const A = S.current, kind = A.info.kind;
  if (A.info.level < 1) { el.innerHTML = `<div class="panel loss bad"><h4>Contenuto non conservato</h4><p>Questo archivio è di livello L0 (Impronta): conserva solo titolo, sintesi, parole chiave ed entità. Il testo integrale non è recuperabile.</p></div>`; return; }
  const speech = A.segments.filter(x => x.kind === "speech");
  const media = mediaBlock(A);
  if (kind === "audio" || kind === "video") {
    el.innerHTML = `${media ? `<div class="panel">${media}</div>` : ""}
      <div class="panel"><h4>Trascrizione ${provTag("transcript")}</h4>${speech.length ? `<div class="transcript">${speech.map(x => `<div class="line"><span class="t" data-seek="${x.start ?? ""}">${ftime(x.start)}</span><span>${x.speaker ? `<span class="spk">${esc(x.speaker)}: </span>` : ""}${highlight(x.text, S.q ? S.q.split(/\s+/) : [])}</span></div>`).join("")}</div>` : `<p class="muted">Nessuna trascrizione in questo archivio. ${esc((A.loss.not_recoverable || []).find(x => x.includes("trascritto")) || "")}</p>`}</div>`;
    return;
  }
  el.innerHTML = `${kind === "image" && media ? `<div class="panel">${media}</div>` : ""}
    <div class="panel"><h4>${kind === "image" ? "Testo riconosciuto (OCR)" : "Testo integrale"} <span class="muted" style="font-weight:400;font-size:.8rem">${A.text_total.toLocaleString("it")} caratteri</span></h4>
    ${A.text ? `<pre class="text">${highlight(A.text, S.q ? S.q.split(/\s+/) : [])}</pre>` : `<p class="muted">Nessun testo.</p>`}</div>`;
}
function tabGallery(el) {
  const A = S.current;
  const scenes = A.segments.filter(x => x.kind === "scene" && x.frame);
  const a = (f, n) => url("/api/asset", { rel: A.rel, fourcc: f, name: n });
  if (scenes.length) {
    el.innerHTML = `<div class="gallery">${scenes.map(sc => `<figure><img loading="lazy" src="${a("PREV", sc.frame)}" alt=""><figcaption><b data-seek="${sc.start}">${ftime(sc.start)}–${ftime(sc.end)}</b> ${esc(sc.description || "")}${sc.text ? `<div class="muted">«${esc(sc.text.slice(0, 140))}»</div>` : ""}</figcaption></figure>`).join("")}</div>`;
  } else {
    const prev = A.assets.filter(x => x.type === "PREV" && /^(pages|images)\//.test(x.name));
    el.innerHTML = `<div class="gallery">${prev.map(p => { const hasP = A.assets.some(x => x.type === "PRXY" && x.name === p.name); return `<figure><img loading="lazy" style="object-fit:contain;background:#fff" src="${a(hasP ? "PRXY" : "PREV", p.name)}" alt=""><figcaption>${esc(p.name.startsWith("pages/") ? "Pagina " + parseInt(p.name.slice(6)) : "Immagine " + parseInt(p.name.slice(7)))}</figcaption></figure>`; }).join("")}</div>`;
  }
}
function tabLoss(el) {
  const L = S.current.loss;
  el.innerHTML = `<div class="two"><div>
    <div class="panel loss bad"><h4>Non recuperabile da questo archivio</h4><ul>${(L.not_recoverable || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    <div class="panel loss bad"><h4>Mai recuperabile (qualunque livello)</h4><ul>${(L.never_recoverable || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
  </div><div>
    <div class="panel loss ok"><h4>Conservato (${esc(L.level_name)})</h4><ul>${(L.kept || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    <div class="panel"><h4>Livello superiore?</h4><p>${esc(L.upgrade_possible)}</p></div>
  </div></div>`;
}
function tabRebuild(el) {
  const A = S.current;
  el.innerHTML = `<p class="muted">Ogni ricostruzione è un'approssimazione consentita dal livello dell'archivio. I file vengono salvati nella cartella <code>ricostruzioni</code> della libreria.</p>
  <div class="targets">${A.targets.map(t => `<div class="target ${t.available ? "" : "off"}"><div><code>${esc(t.target)}</code> <span class="muted">${esc(t.extension)}</span></div><div>${esc(t.description)}</div>${t.available ? `<button data-rebuild="${esc(t.target)}">Ricostruisci</button>` : `<div class="muted" style="font-size:.8rem">Non disponibile: ${esc(t.reason)}</div>`}<div class="out"></div></div>`).join("")}</div>`;
}
function tabEnrich(el) {
  el.innerHTML = `<div class="panel"><h4>Arricchimento semantico da un assistente</h4>
    <p class="muted">Incolla l'oggetto JSON prodotto da un assistente compatibile (skill <code>noema-archivist</code>). Titolo, sintesi, descrizione, entità, fatti e descrizioni delle scene verranno aggiornati e la provenienza registrata. Non si possono aggiungere informazioni che il livello non prevede.</p>
    <textarea id="enr" rows="14" spellcheck="false" placeholder='{"title": "...", "summary_short": "...", "description": "...", "entities": [{"text": "...", "type": "person"}]}'></textarea>
    <div style="margin-top:.6rem;display:flex;gap:.5rem"><button class="primary" id="btn-enrich">Applica arricchimento</button><button id="btn-tpl">Inserisci modello</button></div></div>`;
}
function tabTech(el) {
  const A = S.current, m = A.manifest;
  const md = Object.entries(A.metadata || {}).filter(([, v]) => typeof v !== "object");
  el.innerHTML = `<div class="two"><div>
    <div class="panel"><h4>Chunk dell'archivio</h4><table class="tbl"><tr><th>Tipo</th><th>Nome</th><th>Dimensione</th><th>Codec</th></tr>${A.info.chunks.map(c => `<tr><td><code>${c.type}</code></td><td>${esc(c.name)}</td><td>${hsize(c.stored_bytes)}</td><td>${c.codec}</td></tr>`).join("")}</table></div>
    ${md.length ? `<div class="panel"><h4>Metadati dell'originale</h4><table class="tbl">${md.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("")}${A.metadata.exif ? Object.entries(A.metadata.exif).map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(typeof v === "object" ? JSON.stringify(v) : v)}</td></tr>`).join("") : ""}</table></div>` : ""}
  </div><div>
    <div class="panel"><h4>Identità</h4><table class="tbl">
      <tr><th>ID</th><td><code>${esc(m.id)}</code></td></tr><tr><th>Creato</th><td>${esc(m.created)}</td></tr><tr><th>Generatore</th><td>${esc(m.generator)}</td></tr>
      <tr><th>Analizzatore</th><td>${esc(m.analyzer)}</td></tr><tr><th>Capacità usate</th><td>${esc((m.capabilities || []).join(", ") || "—")}</td></tr>
      <tr><th>SHA-256 originale</th><td style="word-break:break-all"><code>${esc(m.source.sha256)}</code></td></tr></table>
      <div style="margin-top:.7rem;display:flex;gap:.5rem"><button id="btn-verify">Verifica integrità</button><button class="danger" id="btn-delete">Elimina archivio</button></div><div id="verify-out" style="margin-top:.5rem"></div></div>
    <div class="panel"><h4>Provenienza dei campi</h4><table class="tbl">${Object.entries(m.provenance || {}).map(([k, v]) => `<tr><th>${esc(k)}</th><td><span class="prov ${v}">${PROV[v] || v}</span></td></tr>`).join("")}</table>
      ${(m.enrichment || []).map(e => `<p class="muted" style="font-size:.8rem">Arricchito ${esc(e.at)} da ${esc(e.by?.agent || "assistente")} ${esc(e.by?.model || "")}: ${esc((e.fields || []).join(", "))}</p>`).join("")}
      ${(m.warnings || []).length ? `<h4 style="margin-top:.8rem">Avvisi</h4><ul>${m.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}</div>
  </div></div>`;
}

/* ---------------------------------------------------------------- creazione */
async function openNew() {
  if (!S.levels) S.levels = await api("levels");
  S.files = []; $("#drop-list").textContent = "Nessun file selezionato."; $("#path").value = "";
  renderLevels(); $("#dlg-new").showModal();
}
function renderLevels() {
  const L = S.levels.levels;
  $("#levels").innerHTML = Object.entries(L).map(([n, l]) => `<label class="lvl-card ${+n === S.level ? "on" : ""}"><input type="radio" name="lvl" value="${n}" ${+n === S.level ? "checked" : ""}><b>${esc(l.name)}</b>${esc(l.purpose)}</label>`).join("");
  const kinds = guessKinds();
  $("#level-loss").innerHTML = `<b>Con ${esc(L[S.level].name)} non saranno recuperabili:</b>` + kinds.map(k => `<div><i>${KIND[k][0]}</i><ul>${S.levels.loss[k][S.level].map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("") + `<div class="muted">Mai recuperabile: ${esc(S.levels.always[0])}</div>`;
}
function guessKinds() {
  const map = f => /\.(mp4|mkv|mov|avi|webm|m4v)$/i.test(f) ? "video" : /\.(mp3|wav|flac|m4a|ogg|opus|aac)$/i.test(f) ? "audio" : /\.(png|jpe?g|gif|webp|bmp|tiff?|heic)$/i.test(f) ? "image" : /\.(txt|md|csv|json)$/i.test(f) ? "text" : "document";
  const ks = [...new Set(S.files.map(f => map(f.name)))];
  return ks.length ? ks : ["document", "image", "audio", "video"];
}
function addFiles(list) { S.files.push(...list); $("#drop-list").textContent = S.files.map(f => `${f.name} (${hsize(f.size)})`).join(" · "); renderLevels(); }
async function createArchives() {
  const path = $("#path").value.trim();
  if (!S.files.length && !path) { toast("Seleziona almeno un file."); return; }
  const files = S.files.slice(); S.files = [];
  if (path) { try { await post("pack-path", { path, level: S.level }); } catch (e) { toast("Errore: " + e.message); } }
  for (const f of files) {
    try { await api("upload", { method: "POST", body: f, headers: { "X-Filename": encodeURIComponent(f.name), "X-Level": String(S.level) } }); }
    catch (e) { toast(`Errore con ${f.name}: ${e.message}`); }
  }
  toast("Archiviazione avviata: segui l'avanzamento in «Attività».");
  pollJobs();
}
async function pollJobs() {
  clearTimeout(S.polling);
  const jobs = await api("jobs");
  $("#jobs").innerHTML = jobs.length ? jobs.map(j => `<div class="job"><b>${esc(j.label)}</b><div class="muted">${esc(j.status)}${j.error ? ": " + esc(j.error) : ""}</div>${j.result ? j.result.map(r => r.error ? `<div style="color:var(--bad)">✗ ${esc(r.file)}: ${esc(r.error)}</div>` : `<div><a href="#" class="link" data-open="${esc(r.rel)}">${esc(r.title)}</a> ×${r.ratio}</div>`).join("") : ""}${["completato", "errore"].includes(j.status) ? "" : '<div class="bar"><i></i></div>'}</div>`).join("") : '<p class="muted">Nessuna attività.</p>';
  const running = jobs.some(j => !["completato", "errore"].includes(j.status));
  if (running) S.polling = setTimeout(pollJobs, 1000);
  if (S._wasRunning && !running) loadLibrary();
  S._wasRunning = running;
}

/* ---------------------------------------------------------------- eventi */
document.addEventListener("click", async ev => {
  const t = ev.target.closest("[data-rel],[data-k],[data-l],[data-tab],[data-rebuild],[data-seek],[data-open],button,a");
  if (!t) return;
  if (t.dataset.open) { ev.preventDefault(); openArchive(t.dataset.open); return; }
  if (t.matches(".card[data-rel]")) return openArchive(t.dataset.rel);
  if (t.matches(".result")) return openArchive(t.dataset.rel, "content", t.dataset.q);
  if (t.dataset.k !== undefined) { S.filter.kind = t.dataset.k || null; renderFilters(); renderGrid(); show("grid"); return; }
  if (t.dataset.l !== undefined) { S.filter.level = t.dataset.l === "" ? null : +t.dataset.l; renderFilters(); renderGrid(); show("grid"); return; }
  if (t.dataset.tab) { ev.preventDefault(); S.tab = t.dataset.tab; renderDetail(); return; }
  if (t.dataset.seek !== undefined && t.dataset.seek !== "") {
    let p = $("#player"); if (!p && S.tab !== "content") { S.tab = "content"; renderDetail(); p = $("#player"); }
    if (p) { p.currentTime = +t.dataset.seek; p.play?.(); } return;
  }
  if (t.dataset.rebuild) {
    t.disabled = true; const out = t.parentElement.querySelector(".out"); out.textContent = "In corso…";
    try { const r = await post("reconstruct", { rel: S.current.rel, target: t.dataset.rebuild }); out.innerHTML = `<a class="link" href="${url("/api/download", { rel: r.rel })}">Scarica ${esc(r.rel.split("/").pop())}</a>`; }
    catch (e) { out.textContent = "✗ " + e.message; } t.disabled = false; return;
  }
  switch (t.id) {
    case "btn-new": return openNew();
    case "btn-back": S.current = null; show("grid"); return;
    case "btn-clear": $("#q").value = ""; show(S.current ? "detail" : "grid"); return;
    case "btn-folder": try { await post("folder", { folder: $("#folder").value }); S.current = null; show("grid"); await loadLibrary(); toast("Libreria aperta."); } catch (e) { toast("Errore: " + e.message); } return;
    case "btn-create": ev.preventDefault(); $("#dlg-new").close(); return createArchives();
    case "btn-verify": { const r = await post("verify", { rel: S.current.rel }); $("#verify-out").innerHTML = r.ok ? '<span style="color:var(--ok)">✓ Archivio integro (tutti i chunk verificati con SHA-256).</span>' : `<span style="color:var(--bad)">✗ ${esc(r.problems.join("; "))}</span>`; return; }
    case "btn-delete": if (confirm(`Eliminare definitivamente l'archivio «${S.current.semantic.title}»?`)) { await post("delete", { rel: S.current.rel }); S.current = null; toast("Archivio eliminato."); show("grid"); loadLibrary(); } return;
    case "btn-tpl": $("#enr").value = JSON.stringify({ noema_enrichment: "1.0", by: { agent: "", model: "" }, title: S.current.semantic.title, summary_short: "", summary_long: "", description: "", keywords: [], entities: [], facts: [], notes: "", confidence: 0.8 }, null, 2); return;
    case "btn-enrich": {
      let obj; try { obj = JSON.parse($("#enr").value); } catch { toast("JSON non valido."); return; }
      for (const k of Object.keys(obj)) if (obj[k] === "" || (Array.isArray(obj[k]) && !obj[k].length)) delete obj[k];
      try { const r = await post("enrich", { rel: S.current.rel, enrichment: obj }); toast("Arricchito: " + r.fields.join(", ")); await loadLibrary(); openArchive(S.current.rel); } catch (e) { toast("Errore: " + e.message); } return;
    }
  }
});
document.addEventListener("keydown", ev => { if (ev.key === "Enter" && ev.target.matches(".card")) openArchive(ev.target.dataset.rel); });
$("#q").addEventListener("input", ev => { clearTimeout(searchTimer); searchTimer = setTimeout(() => doSearch(ev.target.value), 250); });
$("#levels").addEventListener("change", ev => { S.level = +ev.target.value; renderLevels(); });
$("#file").addEventListener("change", ev => addFiles([...ev.target.files]));
const drop = $("#drop");
["dragenter", "dragover"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", ev => addFiles([...ev.dataTransfer.files]));
document.body.addEventListener("dragover", ev => ev.preventDefault());
document.body.addEventListener("drop", ev => { if (ev.target.closest("#drop")) return; ev.preventDefault(); if (ev.dataTransfer.files.length) { openNew().then(() => addFiles([...ev.dataTransfer.files])); } });
window.addEventListener("resize", drawEnvelope);
loadLibrary().then(pollJobs).catch(e => toast("Errore: " + e.message));
