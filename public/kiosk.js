// Dfs kiosk view: full-screen, no input, auto-refresh.
// Intended for a dedicated screen (later: Raspberry Pi, V2/V3).
const PLACE = "Bagarmossen";   // kiosk location
const REFRESH_MINUTES = 10;    // re-fetch interval

const kioskEl = document.getElementById("kiosk");
const stampEl = document.getElementById("stamp");
const clockEl = document.getElementById("clock");

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function qs(params) {
  return new URLSearchParams(params).toString();
}

function tickClock() {
  clockEl.textContent = new Date().toLocaleTimeString("sv-SE", {
    hour: "2-digit", minute: "2-digit",
  });
}

function renderReport(r) {
  kioskEl.innerHTML = "";

  const head = el("div", "kiosk-head");
  head.appendChild(el("div", "big-emoji", r.emoji));
  const title = el("div", "kiosk-title");
  title.appendChild(el("h1", null, r.category));
  title.appendChild(el("p", "rationale", r.rationale));
  head.appendChild(title);
  kioskEl.appendChild(head);

  const grid = el("div", "garment-grid");
  for (const item of r.items) {
    const cell = el("div", "garment");
    cell.appendChild(el("div", "g-emoji", item.emoji));
    cell.appendChild(el("div", "g-name", item.name));
    cell.appendChild(el("div", "g-zone", item.zone));
    grid.appendChild(cell);
  }
  kioskEl.appendChild(grid);

  if (r.rainGear) {
    kioskEl.appendChild(el("div", "rain-banner", r.rainGear));
  }

  if (r.smhi) {
    const bits = [];
    if (r.smhi.tempC !== undefined) bits.push(`${r.smhi.tempC} °C`);
    if (r.smhi.windMs !== undefined) bits.push(`vind ${r.smhi.windMs} m/s`);
    if (r.smhi.precipMm !== undefined) bits.push(`nederbörd ${r.smhi.precipMm} mm`);
    const obs = el("div", "obs-line");
    obs.appendChild(el("span", null,
      `⛅ ${r.smhi.station}: ${bits.join(", ") || "inga data"}`));
    kioskEl.appendChild(obs);
  }

  stampEl.textContent =
    `${r.place.name} — uppdaterad ${new Date(r.compiledAt).toLocaleString("sv-SE")}`;
}

function renderError(message) {
  kioskEl.innerHTML = "";
  kioskEl.appendChild(el("div", "error", message));
}

async function load() {
  try {
    const geo = await fetch("api/geocode?" + qs({ q: PLACE }));
    const geoData = await geo.json();
    if (!geoData.results || !geoData.results.length) {
      renderError(`Hittade inte platsen "${PLACE}".`);
      return;
    }
    const place = geoData.results[0];
    const rep = await fetch("api/report?" + qs({
      lat: place.lat, lon: place.lon, name: place.name,
      region: place.region || "", tz: place.timeZone || "Europe/Stockholm",
    }));
    const report = await rep.json();
    if (report.error) throw new Error(report.error);
    renderReport(report);
  } catch (err) {
    renderError(err.message || "Kunde inte hämta väder.");
  }
}

function schedule() {
  load();
  setTimeout(schedule, REFRESH_MINUTES * 60 * 1000);
}

tickClock();
setInterval(tickClock, 30 * 1000);
schedule();
