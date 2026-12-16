// Munin phase 1: drop a file, read the report, export it, check for updates.
// The page has no file or network access of its own; every action goes through a Rust command.

const { invoke, Channel } = window.__TAURI__.core;
const { getCurrentWebview } = window.__TAURI__.webview;

const IS_MAC = navigator.userAgent.includes("Mac");
const MOD = IS_MAC ? "⌘" : "Ctrl+";
const FILE_MANAGER = IS_MAC ? "Finder" : "Stifinder";

const LEVEL = { warning: "Advarsel", notice: "Bemærk", info: "Info" };
const COUNT = { warning: ["advarsel", "advarsler"], notice: ["at bemærke", "at bemærke"], info: ["info", "info"] };
const ENT = { email: "E-mailadresser", url: "URL'er", domain: "Domæner", ipv4: "IP-adresser", phone: "Telefonnumre", iban: "IBAN-numre", cpr: "Mulige CPR-numre" };
const MONO = new Set(["sha256", "sha1", "md5", "message_id", "coordinates", "latitude", "longitude", "entropy", "size_bytes", "mime"]);
const MONO_COLS = new Set(["SHA-256", "#", "URL", "Mål"]);
const PARTS = [["findings", "Fund"], ["details", "Alle detaljer"], ["entities", "Fundet i teksten"], ["file", "Fil og hashes"]];
const CHANNEL_HELP = {
  stable: "Kun afprøvede versioner. Anbefalet til dem, du deler med.",
  beta: "Nye funktioner før alle andre. Kan have fejl.",
};

const svg = (w, body, extra = 'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"') =>
  `<svg width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" ${extra} aria-hidden="true">${body}</svg>`;
const ico = {
  up: svg(16, '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>'),
  file: (w = 22) => svg(w, '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>', 'stroke-width="1.8" stroke-linejoin="round"'),
  mail: (w = 22) => svg(w, '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>', 'stroke-width="1.8"'),
  image: (w = 22) => svg(w, '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>', 'stroke-width="1.8" stroke-linejoin="round"'),
  drop: svg(44, '<path d="M12 15V4"/><path d="m7 9 5-5 5 5"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>', 'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"'),
  save: svg(16, '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>'),
  plus: svg(16, '<path d="M12 5v14M5 12h14"/>'),
  copy: svg(16, '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>'),
  ext: svg(14, '<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>'),
  lock: svg(14, '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>'),
  map: svg(16, '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2z"/><path d="M9 4v14M15 6v14"/>'),
};

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const $ = (id) => document.getElementById(id);

const state = {
  info: { app: "", engine: "" },
  sessions: [], // { report, at, preview, case }
  current: null,
  busy: null, // file name being analysed
  error: "",
  channel: localStorage.getItem("channel") === "beta" ? "beta" : "stable",
};

// ---------- formatting ----------

function fmtValue(v) {
  if (v === true) return "Ja";
  if (v === false) return "Nej";
  if (Array.isArray(v)) return v.map(fmtValue).join(", ");
  if (v && typeof v === "object") return JSON.stringify(v);
  return String(v ?? "");
}

function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

function ago(date) {
  const min = Math.round((Date.now() - date.getTime()) / 60000);
  if (min < 1) return "lige nu";
  if (min < 60) return `for ${min} min`;
  return date.toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" });
}

function kindIcon(kind, w) {
  if (kind === "image") return ico.image(w);
  if (kind === "eml" || kind === "msg") return ico.mail(w);
  return ico.file(w);
}

function badge(report) {
  const n = (lv) => report.findings.filter((f) => f.level === lv).length;
  if (n("warning")) return ["warning", plural(n("warning"), "advarsel", "advarsler")];
  if (n("notice")) return ["notice", plural(n("notice"), ...COUNT.notice)];
  return ["info", "Ingen advarsler"];
}

// ---------- chrome ----------

function renderChrome() {
  const beta = state.channel === "beta" ? " · <i>Beta</i>" : "";
  $("ver").innerHTML = state.info.app ? `v${esc(state.info.app)}${beta}` : "";
  $("open-update").innerHTML = `${ico.up}Søg efter opdatering`;
  $("engine-ver").textContent = state.info.engine ? `Motor ${state.info.engine}` : "Motor …";
}

function setCrumb(html) {
  $("crumb").innerHTML = html;
}

let toastTimer;
function toast(msg, ok = false) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.toggle("ok", ok);
  t.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add("hidden"), ok ? 2500 : 7000);
}

// ---------- start ----------

function showStart() {
  state.current = null;
  setCrumb("Ny analyse");
  const rows = state.sessions
    .map((s, i) => {
      const [lv, txt] = badge(s.report);
      return `<button class="rrow" type="button" data-open="${i}">
        <span class="i">${kindIcon(s.report.kind, 22)}</span>
        <span class="n">${esc(s.report.file.name)}</span>
        <span class="m">${esc(s.report.kind_label)}</span>
        <span class="badge ${lv}">${esc(txt)}</span>
        <span class="m">${ago(s.at)}</span></button>`;
    })
    .reverse()
    .join("");
  const busy = state.busy;
  $("main").innerHTML = `
    <div class="start">
      <div class="drop">
        ${busy
          ? `<span class="spin big"></span><h2>Analyserer …</h2><p>${esc(busy)}</p>`
          : `<span class="ico">${ico.drop}</span>
             <h2>Træk en fil hertil</h2>
             <p>Filen læses kun. Den kopieres, ændres eller sendes ikke nogen steder hen.</p>
             ${state.error ? `<p class="err">${esc(state.error)}</p>` : ""}
             <button class="btn" type="button" id="pick">Vælg fil …<span class="kbd">${MOD}O</span></button>
             <div class="types"><span class="chip">Billeder</span><span class="chip">PDF</span><span class="chip">Office</span><span class="chip">E-mail</span><span class="chip">+ alt andet: grundinfo</span></div>`}
      </div>
      ${rows ? `<div class="recent"><h3>Seneste i denne session</h3>${rows}</div>` : ""}
    </div>`;
}

async function analyzePath(path) {
  if (state.busy) return;
  const name = path.split(/[\\/]/).pop();
  state.busy = name;
  state.error = "";
  closeOverlay();
  showStart();
  try {
    const report = await invoke("analyze", { path });
    const session = { report, at: new Date(), preview: null, case: "" };
    if (report.kind === "image") {
      session.preview = await invoke("preview", { path }).catch(() => null);
    }
    state.sessions.push(session);
    state.busy = null;
    showReport(session);
  } catch (err) {
    state.busy = null;
    state.error = `${name}: ${err}`;
    showStart();
  }
}

async function pickFile() {
  if (state.busy) return;
  const path = await invoke("pick_file");
  if (path) analyzePath(path);
}

// ---------- report ----------

function fieldRows(fields) {
  return fields
    .map((f) => {
      let cls = MONO.has(f.key) ? "mono" : "";
      if (["spf", "dkim", "dmarc"].includes(f.key)) cls = f.value === "pass" ? "pass" : "fail";
      return `<dt>${esc(f.label)}</dt><dd class="${cls}">${esc(fmtValue(f.value))}</dd>`;
    })
    .join("");
}

function tables(s) {
  return s.tables
    .map((t) => `<table><caption>${esc(t.title)}</caption>
      <thead><tr>${t.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
      <tbody>${t.rows
        .map((r) => `<tr>${r
          .map((c, i) => {
            const col = t.columns[i];
            const v = fmtValue(c);
            const short = col === "SHA-256" && v.length > 16 ? `${v.slice(0, 16)}…` : v;
            return `<td class="${MONO_COLS.has(col) ? "mono" : ""}" title="${esc(v)}">${esc(short)}</td>`;
          })
          .join("")}</tr>`)
        .join("")}</tbody></table>`)
    .join("");
}

function gpsCard(s) {
  const g = Object.fromEntries(s.fields.map((f) => [f.key, f.value]));
  const rest = s.fields.filter((f) => !["coordinates", "latitude", "longitude"].includes(f.key));
  const coords = g.coordinates ?? `${g.latitude}, ${g.longitude}`;
  return `<section class="card" id="sec-gps"><h2>${esc(s.title)}<span class="c">fra EXIF</span></h2>
    <div class="gps"><div>
      <div class="big">${esc(coords)}</div>
      ${rest.length ? `<dl>${fieldRows(rest)}</dl>` : ""}
      <div class="btns">
        <button class="btn" type="button" data-copy="${esc(coords)}">${ico.copy}Kopiér koordinater</button>
        ${typeof g.latitude === "number" ? `<button class="btn" type="button" id="open-map" data-lat="${g.latitude}" data-lon="${g.longitude}">${ico.ext}Åbn i kort</button>` : ""}
      </div>
      <div class="hint">"Åbn i kort" åbner din browser og sender koordinaterne til OpenStreetMap. Munin spørger først.</div>
    </div><div class="grid"><span>intet kort offline</span></div></div></section>`;
}

function showReport(session) {
  state.current = session;
  const r = session.report;
  const secs = r.sections.filter((s) => s.id !== "file");
  const fileSec = r.sections.find((s) => s.id === "file") ?? { title: "Fil", fields: [] };
  const counts = r.findings.reduce((a, f) => ((a[f.level] = (a[f.level] || 0) + 1), a), {});
  const entN = Object.values(r.entities).reduce((a, v) => a + v.length, 0);
  const size = fileSec.fields.find((f) => f.key === "size")?.value ?? "";
  const n = (s) => s.fields.length + s.tables.reduce((a, t) => a + t.rows.length, 0);

  setCrumb(`<button class="crumb-home" type="button" id="crumb-home">Start</button><span>›</span><b>${esc(r.file.name)}</b>`);

  const toc = [
    `<button type="button" class="${counts.warning ? "hot" : ""}" data-jump="sec-findings">Fund<em>${r.findings.length}</em></button>`,
    ...secs.map((s) => `<button type="button" data-jump="sec-${esc(s.id)}">${esc(s.title)}<em>${n(s)}</em></button>`),
    entN ? `<button type="button" data-jump="sec-ents">Fundet i teksten<em>${entN}</em></button>` : "",
    `<button type="button" data-jump="sec-file">Fil og hashes<em>${fileSec.fields.length}</em></button>`,
    r.errors.length ? `<button type="button" class="hot" data-jump="sec-errors">Fejl under analyse<em>${r.errors.length}</em></button>` : "",
  ].join("");

  const dims = r.sections.find((s) => s.id === "image")?.fields.find((f) => f.key === "dimensions")?.value;
  const visual = r.kind === "image"
    ? `<div class="thumb">${session.preview ? `<img src="${session.preview}" alt="Forhåndsvisning af billedet">` : `forhåndsvisning ikke mulig${dims ? ` · ${esc(fmtValue(dims))}` : ""}`}</div>`
    : `<div class="ficon">${kindIcon(r.kind, 22)}</div>`;

  const side = `
    <aside class="side">
      <div class="fcard">
        ${visual}
        <div class="fname">${esc(r.file.name)}</div>
        <div class="fmeta">${esc(r.kind_label)} · ${esc(size)}</div>
        <div class="hash"><span>SHA-256</span>${esc(r.file.sha256)}</div>
      </div>
      <div class="actions">
        <button class="btn primary" type="button" data-export="pdf">${ico.save}Eksportér PDF<span class="kbd">${MOD}E</span></button>
        <button class="btn" type="button" data-export="md">${ico.file(16)}Gem som Markdown</button>
        <button class="btn" type="button" id="copy-hashes">${ico.copy}Kopiér alle hashes</button>
        <button class="btn" type="button" id="new-file">${ico.plus}Analysér ny fil<span class="kbd">${MOD}N</span></button>
      </div>
      <div><h3>I rapporten</h3><nav class="toc">${toc}</nav></div>
    </aside>`;

  const countText = Object.entries(counts).map(([k, v]) => plural(v, ...COUNT[k])).join(" · ");
  const findings = `<section class="card" id="sec-findings"><h2>Fund<span class="c">${countText}</span></h2>
    ${r.findings.length
      ? `<div class="findings">${r.findings.map((f) => `<div class="finding ${f.level}"><span class="lv">${LEVEL[f.level]}</span><span>${esc(f.text)}</span></div>`).join("")}</div>`
      : `<div class="none">Ingen fund. Detaljerne står nedenfor.</div>`}</section>`;

  const cards = secs
    .map((s) => s.id === "gps"
      ? gpsCard(s)
      : `<section class="card" id="sec-${esc(s.id)}"><h2>${esc(s.title)}</h2><div class="body">${s.fields.length ? `<dl>${fieldRows(s.fields)}</dl>` : ""}${tables(s)}</div></section>`)
    .join("");

  const ents = entN
    ? `<section class="card" id="sec-ents"><h2>Fundet i teksten<span class="c">${entN}</span></h2><div class="ents">${Object.entries(r.entities)
        .map(([k, vs]) => `<div class="g"><span>${esc(ENT[k] || k)}</span><div class="vals">${vs.map((v) => `<code>${esc(v)}</code>`).join("")}</div></div>`)
        .join("")}</div></section>`
    : "";
  const file = `<section class="card" id="sec-file"><h2>Fil og hashes</h2><div class="body"><dl>${fieldRows(fileSec.fields)}</dl></div></section>`;
  const errors = r.errors.length
    ? `<section class="card errors" id="sec-errors"><h2>Fejl under analyse</h2><ul>${r.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></section>`
    : "";

  $("main").innerHTML = side + `<div class="content" id="content">${findings}${cards}${ents}${file}${errors}</div>`;
}

async function copy(text, what) {
  try {
    await invoke("copy_text", { text });
    toast(`${what} kopieret.`, true);
  } catch (err) {
    toast(`Kunne ikke kopiere: ${err}`);
  }
}

function copyHashes() {
  const f = state.current.report.file;
  copy(`${f.name}\nSHA-256  ${f.sha256}\nSHA-1    ${f.sha1}\nMD5      ${f.md5}`, "Hashes");
}

// ---------- overlays ----------

function openOverlay(html, onKey) {
  $("overlay").innerHTML = `<div class="scrim">${html}</div>`;
  state.overlayKey = onKey;
  const first = $("overlay").querySelector("[autofocus]") ?? $("overlay").querySelector("button");
  first?.focus();
}

function closeOverlay() {
  if (state.installing) return;
  $("overlay").innerHTML = "";
  state.overlayKey = null;
}

const overlayOpen = () => $("overlay").innerHTML !== "";

function confirmMap(lat, lon) {
  openOverlay(`<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="map-title">
    <header>${ico.map}<h2 id="map-title">Åbn i kort?</h2></header>
    <div class="db"><p>Din browser åbner OpenStreetMap med koordinaterne <span class="mono">${lat.toFixed(6)}, ${lon.toFixed(6)}</span>. Det sender positionen til kortsiden. Munin selv sender intet.</p></div>
    <footer><button class="btn ghost" type="button" data-close>Annullér</button><button class="btn primary" type="button" id="map-yes" autofocus>Åbn i browser</button></footer>
  </div>`);
  $("map-yes").onclick = async () => {
    closeOverlay();
    try {
      await invoke("open_map", { lat, lon });
    } catch (err) {
      toast(`Kunne ikke åbne kortet: ${err}`);
    }
  };
}

// ---------- export ----------

function openExport(format = "pdf") {
  const session = state.current;
  if (!session || overlayOpen()) return;
  const analyst = localStorage.getItem("analyst") ?? "";
  const parts = JSON.parse(localStorage.getItem("parts") ?? "null") ?? PARTS.map(([k]) => k);
  openOverlay(`<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="x-title">
    <header>${ico.save}<h2 id="x-title">Eksportér rapport</h2><button class="x" type="button" data-close aria-label="Luk">×</button></header>
    <div class="db form">
      <label>Sag / reference<input type="text" id="x-case" value="${esc(session.case)}" autofocus><small>Står øverst i rapporten. Valgfri.</small></label>
      <label>Udarbejdet af<input type="text" id="x-analyst" value="${esc(analyst)}"><small>Huskes til næste gang.</small></label>
      <div><div class="lbl">Med i rapporten</div>
        <div class="checks">${PARTS.map(([k, label]) => `<label><input type="checkbox" data-part="${k}" ${parts.includes(k) ? "checked" : ""}>${label}</label>`).join("")}</div></div>
      <div class="row"><span class="k">Format</span><div class="seg" id="x-format">
        <button type="button" data-fmt="pdf" aria-pressed="${format === "pdf"}">PDF</button><button type="button" data-fmt="md" aria-pressed="${format === "md"}">Markdown</button></div></div>
      <div id="x-res"></div>
    </div>
    <footer><button class="btn ghost" type="button" data-close>Luk</button><button class="btn primary" type="button" id="x-save"></button></footer>
  </div>`);
  const setFormat = (fmt) => {
    $("x-format").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.fmt === fmt)));
    $("x-save").innerHTML = `${ico.save}Gem ${fmt === "pdf" ? "PDF" : "Markdown"} …`;
    $("x-save").dataset.fmt = fmt;
  };
  setFormat(format);
  $("x-format").onclick = (e) => e.target.dataset.fmt && setFormat(e.target.dataset.fmt);
  $("x-save").onclick = () => saveExport(session);
  state.overlayKey = (e) => {
    if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.type === "text") saveExport(session);
  };
}

async function saveExport(session) {
  const btn = $("x-save");
  if (btn.disabled) return;
  const include = [...document.querySelectorAll("[data-part]")].filter((c) => c.checked).map((c) => c.dataset.part);
  const res = $("x-res");
  if (!include.length) {
    res.innerHTML = `<div class="fail-box">Vælg mindst én del, der skal med i rapporten.</div>`;
    return;
  }
  const format = btn.dataset.fmt;
  const analyst = $("x-analyst").value.trim();
  session.case = $("x-case").value.trim();
  localStorage.setItem("analyst", analyst);
  localStorage.setItem("parts", JSON.stringify(include));
  btn.disabled = true;
  res.innerHTML = "";
  try {
    const path = await invoke("export_report", {
      req: {
        report: session.report,
        format,
        case: session.case || null,
        analyst: analyst || null,
        include,
        file_name: session.report.file.name.replace(/\.[^.]+$/, "") || session.report.file.name,
      },
    });
    if (path) {
      res.innerHTML = `<div class="saved"><b>Gemt.</b> <code>${esc(path)}</code>
        <div class="btns"><button class="btn" type="button" id="x-open">Åbn ${format === "pdf" ? "PDF" : "fil"}</button><button class="btn ghost" type="button" id="x-reveal">Vis i ${FILE_MANAGER}</button></div></div>`;
      $("x-open").onclick = () => invoke("open_written", { path }).catch((err) => toast(String(err)));
      $("x-reveal").onclick = () => invoke("reveal_written", { path }).catch((err) => toast(String(err)));
    }
  } catch (err) {
    res.innerHTML = `<div class="fail-box">Rapporten blev ikke gemt: ${esc(err)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

// ---------- update ----------

function openUpdate() {
  if (overlayOpen()) return;
  openOverlay(`<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="u-title">
    <header>${ico.up}<h2 id="u-title">Søg efter opdatering</h2><button class="x" type="button" data-close aria-label="Luk">×</button></header>
    <div class="db">
      <div class="row"><span class="k">Installeret</span><span class="mono">${esc(state.info.app)}</span></div>
      <div class="row"><span class="k">Kanal</span>
        <div class="seg" id="u-seg"><button type="button" data-ch="stable">Stabil</button><button type="button" data-ch="beta">Beta</button></div>
        <span class="seghelp" id="u-help"></span></div>
      <div class="result" id="u-res" aria-live="polite"></div>
      <div class="priv">${ico.lock}<span>Munin kontakter kun GitHub Releases, og kun når du trykker. Der sendes versionsnummer og platform, intet om dine filer.</span></div>
    </div>
    <footer id="u-foot"></footer>
  </div>`);
  $("u-seg").onclick = (e) => {
    const ch = e.target.dataset.ch;
    if (!ch || state.installing) return;
    state.channel = ch;
    localStorage.setItem("channel", ch);
    renderChrome();
    updateState("idle");
  };
  updateState("idle");
}

function releaseNotes(body) {
  if (!body) return "";
  const lines = body.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const items = lines.filter((l) => /^[-*] /.test(l)).map((l) => `<li>${esc(l.slice(2))}</li>`);
  const text = lines.filter((l) => !/^[-*] /.test(l) && !l.startsWith("#")).map((l) => `<p>${esc(l)}</p>`);
  return `<div class="notes">${text.join("")}${items.length ? `<ul>${items.join("")}</ul>` : ""}</div>`;
}

function updateState(st, data) {
  const res = $("u-res");
  const foot = $("u-foot");
  if (!res) return;
  const label = state.channel === "beta" ? "beta" : "stabil";
  $("u-seg").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.ch === state.channel)));
  $("u-help").textContent = CHANNEL_HELP[state.channel];
  const close = (text = "Luk") => `<button class="btn ghost" type="button" data-close>${text}</button>`;

  if (st === "idle") {
    res.innerHTML = `<div class="muted">${state.lastCheck ? `Sidst tjekket ${state.lastCheck}.` : "Sidst tjekket: aldrig i denne session."}</div>`;
    foot.innerHTML = `${close()}<button class="btn primary" type="button" id="u-check">${ico.up}Søg nu</button>`;
  } else if (st === "checking") {
    res.innerHTML = `<h3><span class="spin"></span>Søger efter ${label} version …</h3>`;
    foot.innerHTML = close("Annullér");
  } else if (st === "none") {
    res.innerHTML = `<h3 class="ok">Du har den nyeste ${label} version</h3><div class="muted">Installeret: ${esc(state.info.app)}.</div>`;
    foot.innerHTML = `${close()}<button class="btn" type="button" id="u-check">Søg igen</button>`;
  } else if (st === "error") {
    res.innerHTML = `<h3 class="bad">Kunne ikke søge</h3><div class="muted">${esc(data)}</div>`;
    foot.innerHTML = `${close()}<button class="btn" type="button" id="u-check">Prøv igen</button>`;
  } else if (st === "found") {
    const date = data.date ? new Date(data.date * 1000).toLocaleDateString("da-DK", { day: "numeric", month: "short", year: "numeric" }) : "";
    res.innerHTML = `<h3>Ny version: <span class="v">${esc(data.version)}</span></h3>
      <div class="muted">${date ? `Udgivet ${esc(date)} · ` : ""}signeret · du har ${esc(data.current)}</div>${releaseNotes(data.notes)}
      ${state.sessions.length ? `<div class="muted gap">Munin genstarter. Rapporterne i denne session gemmes ikke, så eksportér dem først.</div>` : ""}`;
    foot.innerHTML = `${close("Senere")}<button class="btn primary" type="button" id="u-install">Installér og genstart</button>`;
  } else if (st === "installing") {
    res.innerHTML = `<h3><span class="spin"></span>Henter ${esc(data.version)} …</h3><div class="muted">Signaturen tjekkes, før noget installeres.</div><div class="bar"><i id="u-bar"></i></div>`;
    foot.innerHTML = `<button class="btn ghost" type="button" disabled>Vent …</button>`;
  }
  $("u-check")?.addEventListener("click", checkUpdate);
  $("u-install")?.addEventListener("click", () => installUpdate(data));
}

async function checkUpdate() {
  updateState("checking");
  const channel = state.channel;
  try {
    const found = await invoke("check_update", { channel });
    if (channel !== state.channel) return;
    state.lastCheck = `kl. ${new Date().toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" })}`;
    updateState(found ? "found" : "none", found);
  } catch (err) {
    if (channel === state.channel) updateState("error", String(err));
  }
}

async function installUpdate(found) {
  state.installing = true;
  updateState("installing", found);
  const progress = new Channel();
  progress.onmessage = ({ downloaded, total }) => {
    const bar = $("u-bar");
    if (bar && total) bar.style.width = `${Math.min(100, (downloaded / total) * 100)}%`;
  };
  try {
    await invoke("install_update", { progress });
  } catch (err) {
    state.installing = false;
    updateState("error", String(err));
  }
}

// ---------- events ----------

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.hasAttribute("data-close")) return closeOverlay();
  if (t.id === "pick") return pickFile();
  if (["new-file", "home", "crumb-home"].includes(t.id)) return showStart();
  if (t.id === "open-update") return openUpdate();
  if (t.id === "copy-hashes") return copyHashes();
  if (t.id === "open-map") return confirmMap(Number(t.dataset.lat), Number(t.dataset.lon));
  if (t.dataset.copy) return copy(t.dataset.copy, "Koordinater");
  if (t.dataset.export) return openExport(t.dataset.export);
  if (t.dataset.open) return showReport(state.sessions[Number(t.dataset.open)]);
  if (t.dataset.jump) $(t.dataset.jump)?.scrollIntoView({ block: "start" });
});

$("overlay").addEventListener("mousedown", (e) => {
  if (e.target.classList.contains("scrim")) closeOverlay();
});

document.addEventListener("keydown", (e) => {
  const mod = IS_MAC ? e.metaKey : e.ctrlKey;
  if (e.key === "Escape" && overlayOpen()) return closeOverlay();
  if (overlayOpen()) {
    state.overlayKey?.(e);
    return;
  }
  if (mod && e.key.toLowerCase() === "e" && state.current) {
    e.preventDefault();
    openExport("pdf");
  } else if (mod && e.key.toLowerCase() === "o") {
    e.preventDefault();
    pickFile();
  } else if (mod && e.key.toLowerCase() === "n" && state.current) {
    e.preventDefault();
    showStart();
  }
});

getCurrentWebview().onDragDropEvent(({ payload }) => {
  const app = document.querySelector(".app");
  if (payload.type === "enter" || payload.type === "over") {
    if (!state.busy) app.classList.add("dragging");
  } else if (payload.type === "drop") {
    app.classList.remove("dragging");
    if (payload.paths.length > 1) toast("Træk én fil ad gangen. Munin analyserer den første.");
    if (payload.paths.length) analyzePath(payload.paths[0]);
  } else {
    app.classList.remove("dragging");
  }
});

// The page is a tool, not a document: no browser context menu or text-drag of the chrome.
document.addEventListener("contextmenu", (e) => {
  if (!e.target.closest(".content, .hash, input")) e.preventDefault();
});

renderChrome();
showStart();
invoke("info")
  .then((info) => {
    state.info = info;
    renderChrome();
  })
  .catch((err) => {
    state.error = `Motoren kunne ikke starte: ${err}`;
    showStart();
  });
