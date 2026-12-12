// Dfs frontend. Talks to the local API (server.py):
//   GET api/geocode?q=<place>
//   GET api/report?lat=&lon=&name=&region=&tz=
// All URLs are relative so the page also works behind a path prefix
// (e.g. /dfs/) via the Cloudflare tunnel.

const placeInput = document.getElementById("place");
const refreshBtn = document.getElementById("refresh");
const placesEl = document.getElementById("places");
const reportsEl = document.getElementById("reports");
const rawEl = document.getElementById("raw");
const stampEl = document.getElementById("stamp");

let activePlace = null;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function qs(params) {
  return new URLSearchParams(params).toString();
}

function renderPlaces(results) {
  placesEl.innerHTML = "";
  for (const p of results) {
    const btn = el("button", null,
      p.region ? `${p.name} (${p.region})` : p.name);
    btn.dataset.place = JSON.stringify(p);
    if (activePlace && p.id === activePlace.id) btn.classList.add("active");
    btn.addEventListener("click", () => {
      activePlace = p;
      placeInput.value = p.name;
      renderPlaces(results);
      loadReport(p);
    });
    placesEl.appendChild(btn);
  }
}

// Raw weather data panel — rendered above the decision card.
function renderRawData(r) {
  const wrap = el("section", "raw");
  wrap.appendChild(el("h2", null, "📟 Rådata"));

  const w = r.weather || {};
  const summary = [
    w.t_max !== undefined && w.t_max !== null ? `${w.t_max} °C (min ${w.t_min} °C)` : null,
    w.precip_mm !== undefined ? `nederbörd ${w.precip_mm} mm` : null,
    w.wind_max !== undefined ? `vind upp till ${w.wind_max} m/s` : null,
    (w.symbols || []).join(", ") || null,
  ].filter(Boolean).join(" · ");
  if (summary) wrap.appendChild(el("p", "raw-summary", summary));

  const rows = r.hourly || [];
  if (rows.length) {
    const table = el("table", "raw-table");
    const head = el("tr");
    for (const h of ["Tick", "°C", "mm/6h", "Symbol"]) head.appendChild(el("th", null, h));
    table.appendChild(head);
    for (const row of rows) {
      const tr = el("tr");
      tr.appendChild(el("td", null, row.time));
      tr.appendChild(el("td", null, row.tempC ?? "–"));
      tr.appendChild(el("td", null, row.precip_mm ?? "–"));
      tr.appendChild(el("td", null, row.symbol || "–"));
      table.appendChild(tr);
    }
    const scroller = el("div", "raw-scroll");
    scroller.appendChild(table);
    wrap.appendChild(scroller);
  }

  if (r.smhi) {
    const bits = [];
    if (r.smhi.tempC !== undefined) bits.push(`${r.smhi.tempC} °C`);
    if (r.smhi.windMs !== undefined) bits.push(`vind ${r.smhi.windMs} m/s`);
    if (r.smhi.precipMm !== undefined) bits.push(`nederbörd ${r.smhi.precipMm} mm`);
    const obs = el("p", "raw-obs",
      `⛅ ${r.smhi.station} (${r.smhi.distanceKm} km)${r.smhi.observedAt ? " · " + r.smhi.observedAt.replace("T", " ") : ""} — ${bits.join(", ") || "inga data"}`);
    wrap.appendChild(obs);
  }

  wrap.appendChild(el("p", "raw-src", "Källor: yr.no (prognos) + SMHI (observationer)"));
  return wrap;
}

function renderReport(r) {
  reportsEl.innerHTML = "";
  rawEl.innerHTML = "";
  rawEl.appendChild(renderRawData(r));

  const card = el("article", "report");

  const head = el("div", "report-head");
  head.appendChild(el("h2", null, `${r.emoji} ${r.category}`));
  const badge = el("span", r.decision === "jev" ? "badge jev" : "badge rules",
    r.decision === "jev" ? "🤖 Jev" : "📐 tröskelvärden");
  head.appendChild(badge);
  card.appendChild(head);
  card.appendChild(el("p", "meta",
    `${r.place.name}${r.place.region ? ", " + r.place.region : ""} — ${r.date}`));
  card.appendChild(el("p", "meta", r.rationale));
  if (r.note) card.appendChild(el("p", "note", r.note));

  const ul = el("ul", "garments");
  for (const item of r.items) {
    const li = el("li");
    li.appendChild(el("span", null, `${item.emoji} ${item.name}`));
    li.appendChild(el("span", "zone", item.zone));
    ul.appendChild(li);
  }
  card.appendChild(ul);

  if (r.rainGear) card.appendChild(el("div", "rain-callout", r.rainGear));

  reportsEl.appendChild(card);
  if (r.compiledAt) {
    stampEl.textContent =
      "Uppdaterad: " + new Date(r.compiledAt).toLocaleString("sv-SE");
  }
}

function renderError(message) {
  reportsEl.innerHTML = "";
  rawEl.innerHTML = "";
  reportsEl.appendChild(el("div", "error", message));
}

async function searchPlace(query) {
  const resp = await fetch("api/geocode?" + qs({ q: query }));
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || "sök misslyckades");
  return data.results || [];
}

async function loadReport(place) {
  const resp = await fetch("api/report?" + qs({
    lat: place.lat, lon: place.lon,
    name: place.name, region: place.region || "",
    country: place.country || "", tz: place.timeZone || ""
  }));
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || "hämtning misslyckades");
  renderReport(data);
}

async function refresh() {
  const query = placeInput.value.trim();
  if (!query) return;
  refreshBtn.disabled = true;
  try {
    const results = await searchPlace(query);
    if (!results.length) {
      renderPlaces([]);
      renderError(`Inget träff för "${query}" — prova ett annat platsnamn.`);
      return;
    }
    renderPlaces(results);
    activePlace = results[0];
    renderPlaces(results);
    await loadReport(activePlace);
  } catch (err) {
    renderError(err.message || "Något gick fel.");
  } finally {
    refreshBtn.disabled = false;
  }
}

document.getElementById("search").addEventListener("submit", (e) => {
  e.preventDefault();
  refresh();
});

// Load the default place on open.
refresh();
