#!/usr/bin/env python3
"""Dfs app server.

Serves the static frontend and a small JSON API that fetches weather data
for a location. The morning decision job and the Jev decision model are
wired in later stages; today the category is derived from plain
thresholds and clearly marked as provisional.

English code, Swedish user-facing strings (language strings are kept in
one dict so translation stays easy).

No secrets. External calls: yr.no location search and api.met.no
(locationforecast 2.0). Klart.se is a planned source (no public JSON API
found yet).
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

PORT = 8901
ROOT = Path(__file__).resolve().parent / "public"
UA = {"User-Agent": "dfs-app/0.1 (personal project; contact via repo owner)"}

# Thresholds — config parameters, tuned for the daughter later.
WARM_MIN = 15.0
HOT_MIN = 25.0
SLASK_MAX = 2.0        # rain below this temperature behaves like slask
PRECIP_MM = 0.2        # below this, precipitation counts as "risk" only

# Swedish strings in one place for easy translation later.
SV = {
    "categories": {
        "warm_dry": "Varmt & torrt",
        "warm_rain_risk": "Varmt & regn risk",
        "cold_dry": "Kallt & torrt",
        "cold_slask": "Kallt & slask",
        "cold_rain": "Kallt & regn",
        "snow": "Snö",
        "hot": "Hett",
    },
    "emojis": {
        "warm_dry": "😎",
        "warm_rain_risk": "🌦",
        "cold_dry": "🧣",
        "cold_slask": "❄️",
        "cold_rain": "🌧",
        "snow": "🌨",
        "hot": "🥵",
    },
    "rain_gear": "☔ Ta med regnjacka eller paraply!",
    "provisional": "Uppskattat enl. tröskelvärden — decision model kommer senare",
    "garments": {
        "warm_dry": [
            ("Huvud", "Keps", "🧢"),
            ("Överkropp", "T-shirt", "👕"),
            ("Ben", "Korta byxor", "🩳"),
        ],
        "warm_rain_risk": [
            ("Huvud", "Keps", "🧢"),
            ("Överkropp", "T-shirt", "👕"),
            ("Ben", "Lätt byxa", "👖"),
        ],
        "cold_dry": [
            ("Huvud", "Mössa", "🧢"),
            ("Överkropp", "Tröj + varm jacka", "🧥"),
            ("Ben", "Långa byxor", "👖"),
            ("Fötter", "Skor", "👟"),
        ],
        "cold_slask": [
            ("Huvud", "Mössa", "🧢"),
            ("Händer", "Vantar", "🧤"),
            ("Överkropp", "Varm jacka", "🧥"),
            ("Ben", "Långa byxor", "👖"),
            ("Fötter", "Gummistövlar + varma strumpor", "👢"),
        ],
        "cold_rain": [
            ("Huvud", "Mössa", "🧢"),
            ("Överkropp", "Vattentät jacka", "🧥"),
            ("Ben", "Långa byxor", "👖"),
            ("Fötter", "Vattentäta skor", "👟"),
        ],
        "snow": [
            ("Huvud", "Mössa", "🧢"),
            ("Händer", "Vantar", "🧤"),
            ("Hals", "Halsduka", "🧣"),
            ("Överkropp", "Vinterjacka", "🧥"),
            ("Ben", "Långa byxor", "👖"),
            ("Fötter", "Vattentäta stövlar", "👢"),
        ],
        "hot": [
            ("Huvud", "Keps", "🧢"),
            ("Överkropp", "T-shirt", "👕"),
            ("Ben", "Korta byxor", "🩳"),
        ],
    },
    "rain_categories": {"warm_rain_risk", "cold_rain", "cold_slask", "snow"},
}


def http_get_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def geocode(query: str):
    """Return candidate locations from the yr.no location search."""
    url = "https://www.yr.no/api/v0/locations/search?" + urllib.parse.urlencode({"q": query})
    data = http_get_json(url)
    out = []
    for loc in data.get("_embedded", {}).get("location", [])[:8]:
        pos = loc.get("position", {})
        if "lat" not in pos:
            continue
        out.append({
            "id": loc.get("id"),
            "name": loc.get("name"),
            "lat": pos["lat"],
            "lon": pos["lon"],
            "region": (loc.get("region") or {}).get("name"),
            "country": (loc.get("country") or {}).get("name"),
            "timeZone": loc.get("timeZone") or "Europe/Stockholm",
        })
    return out


# ---------------------------------------------------------------------------
# SMHI observations (opendata-download-metobs.smhi.se, key-free).
# One national "latest hour" file per parameter; nearest station wins.
# ---------------------------------------------------------------------------

SMHI_BASE = "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter"
SMHI_PARAMS = {"temp": "1", "wind": "4", "precip": "7"}  # parameter ids
SMHI_TTL_SECONDS = 600
_smhi_cache = {}


def smhi_station_data(param_key: str):
    """Fetch (and briefly cache) one SMHI parameter's all-stations file."""
    now = time.monotonic()
    hit = _smhi_cache.get(param_key)
    if hit and now - hit[0] < SMHI_TTL_SECONDS:
        return hit[1]
    url = f"{SMHI_BASE}/{SMHI_PARAMS[param_key]}/station-set/all/period/latest-hour/data.json"
    data = http_get_json(url)
    stations = data.get("station", [])
    _smhi_cache[param_key] = (now, stations)
    return stations


def _haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def smhi_observation(lat: float, lon: float):
    """Latest SMHI observation from the nearest station with temperature."""
    stations = smhi_station_data("temp")
    if not stations:
        return None
    best = min(
        (s for s in stations if s.get("latitude") is not None),
        key=lambda s: _haversine_km(lat, lon, s["latitude"], s["longitude"]),
    )
    key = best.get("key")
    out = {
        "station": best.get("name"),
        "distanceKm": round(_haversine_km(lat, lon, best["latitude"], best["longitude"]), 1),
        "observedAt": None,
    }
    for field, param_key in (("tempC", "temp"), ("windMs", "wind"), ("precipMm", "precip")):
        try:
            others = smhi_station_data(param_key)
            match = next((s for s in others if s.get("key") == key), None)
            values = (match or {}).get("value") or []
            if values:
                latest = values[-1]
                val = latest.get("value")
                if val is not None:
                    out[field] = float(val)
                    if out["observedAt"] is None:
                        out["observedAt"] = datetime.fromtimestamp(
                            latest["date"] / 1000, ZoneInfo("Europe/Stockholm")
                        ).isoformat(timespec="minutes")
        except (TypeError, ValueError, StopIteration):
            continue
    return out


def summarize_today(fc: dict, tz_name: str) -> dict:
    """Reduce a locationforecast to one day of numbers."""
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)
    today = now_local.date()
    t_min = t_max = None
    precip = 0.0
    wind_max = 0.0
    symbols = set()
    for entry in fc.get("properties", {}).get("timeseries", []):
        try:
            when = datetime.fromisoformat(entry["time"].replace("Z", "+00:00")).astimezone(tz)
        except (KeyError, ValueError):
            continue
        if when.date() != today:
            continue
        data = entry.get("data", {})
        temp = (data.get("instant") or {}).get("details", {}).get("air_temperature")
        if temp is not None:
            t_min = temp if t_min is None else min(t_min, temp)
            t_max = temp if t_max is None else max(t_max, temp)
        for window in ("next_1_hours", "next_6_hours", "next_12_hours"):
            block = data.get(window) or {}
            amount = (block.get("details") or {}).get("precipitation_amount")
            if amount:
                # next_1_hours is per hour; 6/12-hour windows are totals —
                # only count hourly amounts to avoid double counting.
                if window == "next_1_hours":
                    precip += amount
            summary = block.get("summary") or {}
            code = summary.get("symbol_code")
            if code:
                symbols.add(code)
        wind = (data.get("instant") or {}).get("details", {}).get("wind_speed")
        if wind:
            wind_max = max(wind_max, wind)
    return {
        "date": today.isoformat(),
        "t_min": round(t_min, 1) if t_min is not None else None,
        "t_max": round(t_max, 1) if t_max is not None else None,
        "precip_mm": round(precip, 1),
        "wind_max": round(wind_max, 1),
        "symbols": sorted(symbols),
    }


def summarize_hourly(fc: dict, tz_name: str, limit: int = 24) -> list:
    """Raw hourly rows for today: clock time, temperature, precipitation,
    symbol code. Served as-is in the 'raw data' panel."""
    tz = ZoneInfo(tz_name)
    today = datetime.now(tz).date()
    rows = []
    for entry in fc.get("properties", {}).get("timeseries", []):
        try:
            when = datetime.fromisoformat(entry["time"].replace("Z", "+00:00")).astimezone(tz)
        except (KeyError, ValueError):
            continue
        if when.date() != today:
            continue
        data = entry.get("data", {})
        details = (data.get("instant") or {}).get("details", {})
        six_hours = (data.get("next_6_hours") or {}).get("details", {})
        one_hour = data.get("next_1_hours") or {}
        rows.append({
            "time": when.strftime("%H:%M"),
            "tempC": details.get("air_temperature"),
            "precip_mm": six_hours.get("precipitation_amount"),
            "symbol": (one_hour.get("summary") or {}).get("symbol_code"),
        })
        if len(rows) >= limit:
            break
    return rows


def is_wintry(symbol: str) -> bool:
    return any(k in symbol for k in ("snow", "sleet", "hail", "frost"))


def derive_category(summary: dict) -> str:
    """Provisional threshold rules — replaced by the Jev decision model later."""
    t_max = summary["t_max"]
    precip = summary["precip_mm"]
    wintry = any(is_wintry(s) for s in summary["symbols"])
    rainy = any(("rain" in s or "drizzle" in s or "shower" in s) for s in summary["symbols"])
    if wintry:
        return "snow"
    if precip >= PRECIP_MM or rainy:
        wet = precip >= PRECIP_MM
        if not wet:
            if t_max is not None and t_max >= WARM_MIN:
                return "warm_rain_risk"
            return "cold_rain"
        if t_max is not None and t_max <= SLASK_MAX:
            return "cold_slask"
        if t_max is not None and t_max >= WARM_MIN:
            return "cold_rain"  # warm rain is rare; treat conservatively
        return "cold_rain"
    if t_max is None:
        return "cold_dry"
    if t_max >= HOT_MIN:
        return "hot"
    if t_max >= WARM_MIN:
        return "warm_dry"
    return "cold_dry"


# ---------------------------------------------------------------------------
# Jev decision model via OpenRouter. Model is pinned so the same decision
# logic runs every day. The API key lives on the machine only (environment
# or /run/secrets/openrouter_key) — never in a repository or chat.
# Structured JSON output is validated; on any failure the deterministic
# threshold rules take over so the page is never empty.
# ---------------------------------------------------------------------------

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
JEV_MODEL_DEFAULT = "typesafe/jev-router"  # only Jev id on OpenRouter; override via DFS_JEV_MODEL
JEV_CATEGORIES = tuple(SV["categories"].keys())
JEV_MAX_CHARS = 160

JEV_SYSTEM_PROMPT = (
    "You are the clothing decision engine of Dfs (Dress for Success). "
    "Given today's weather data, choose exactly one category describing "
    "the day. Reply with strict JSON only, no prose, matching the schema "
    '{"category": <string>, "rationale": <string>}. "category" must be one '
    "of: " + ", ".join(JEV_CATEGORIES) + ". "
    '"rationale" is one short Swedish sentence, max 120 characters.'
)


def openrouter_key():
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    secret = Path("/run/secrets/openrouter_key")
    if secret.is_file():
        try:
            return secret.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None
    return None


def _jev_attempt(key: str, summary: dict, smhi):
    """One Jev call; returns (category, rationale) or raises."""
    payload = {
        "model": os.environ.get("DFS_JEV_MODEL", JEV_MODEL_DEFAULT),
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": JEV_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(
                {"today": summary, "smhi": smhi}, ensure_ascii=False)},
        ],
        "max_tokens": 200,
    }
    req = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "User-Agent": UA["User-Agent"],
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        body = json.load(resp)
    content = body["choices"][0]["message"]["content"]
    decision = json.loads(content)
    cat = decision.get("category")
    if cat not in JEV_CATEGORIES:
        raise ValueError(f"invalid category: {cat!r}")
    rationale = str(decision.get("rationale") or "").strip()[:JEV_MAX_CHARS]
    return cat, rationale or None


def jev_decide(summary: dict, smhi):
    """Ask Jev for the category. Returns (category, rationale) or None."""
    key = openrouter_key()
    if not key:
        return None
    for attempt in range(2):  # validate + one retry
        try:
            return _jev_attempt(key, summary, smhi)
        except urllib.error.HTTPError as exc:
            # API error bodies never contain the key; safe to log.
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            print(f"jev attempt {attempt}: HTTP {exc.code}: {detail}",
                  file=sys.stderr, flush=True)
        except Exception as exc:
            print(f"jev attempt {attempt}: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
    return None  # fall through to threshold rules


def build_report(place: dict) -> dict:
    fc = http_get_json(
        "https://api.met.no/weatherapi/locationforecast/2.0/compact?"
        + urllib.parse.urlencode({"lat": place["lat"], "lon": place["lon"]})
    )
    tz = place.get("timeZone", "Europe/Stockholm")
    summary = summarize_today(fc, tz)
    hourly = summarize_hourly(fc, tz)
    smhi = smhi_observation(place["lat"], place["lon"])

    bits = []
    if summary["t_max"] is not None:
        span = f" (min {summary['t_min']} °C)" if summary["t_min"] is not None else ""
        bits.append(f"{summary['t_max']} °C{span}")
    bits.append(f"nederbörd {summary['precip_mm']} mm")
    bits.append(f"vind upp till {summary['wind_max']} m/s")

    decision = jev_decide(summary, smhi)
    if decision:
        category, rationale = decision
        decision_source = "jev"
        note = None
    else:
        category = derive_category(summary)
        rationale = ", ".join(bits)
        decision_source = "rules"
        note = SV["provisional"]
    rain_gear = SV["rain_gear"] if category in SV["rain_categories"] else None
    return {
        "place": {k: place.get(k) for k in ("name", "region", "country")},
        "date": summary["date"],
        "category": SV["categories"][category],
        "categoryKey": category,
        "emoji": SV["emojis"][category],
        "rationale": rationale,
        "note": note,
        "decision": decision_source,
        "items": [
            {"zone": z, "name": n, "emoji": e} for (z, n, e) in SV["garments"][category]
        ],
        "rainGear": rain_gear,
        "weather": summary,
        "hourly": hourly,
        "smhi": smhi,
        "compiledAt": datetime.now(ZoneInfo("Europe/Stockholm")).isoformat(timespec="seconds"),
    }


def strip_prefix(path: str) -> str:
    """Allow the app to run behind path routes (e.g. /dfs/*, /dfskiosk/*).

    Cloudflare path routes deliver the full path, so /dfs/x and /dfskiosk/x
    are normalized to /x. The /dfskiosk route serves the kiosk view; the app
    also works when served at the root.
    """
    # /dfskiosk must be checked first: it also starts with "/dfs".
    if path == "/dfskiosk" or path.startswith("/dfskiosk/"):
        stripped = path[len("/dfskiosk"):]
        if stripped in ("", "/"):
            return "/kiosk.html"
        return stripped
    if path == "/dfs" or path.startswith("/dfs/"):
        stripped = path[len("/dfs"):]
        return stripped if stripped else "/"
    return path


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # Static file responses get no-cache so CDNs and browsers always
        # revalidate; JSON responses set their own Cache-Control already.
        if getattr(self, "_serve_static", False):
            self._serve_static = False
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        # Redirect bare prefixes to their trailing-slash form so relative
        # asset URLs resolve correctly behind a Cloudflare path route.
        raw = urllib.parse.urlparse(self.path).path
        if raw in ("/dfs", "/dfskiosk"):
            self.send_response(301)
            self.send_header("Location", raw + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.path = strip_prefix(self.path)
        self._serve_static = False
        parts = urllib.parse.urlparse(self.path)
        if parts.path == "/api/healthz":
            self.send_json({"status": "dfs-ok"})
            return
        if parts.path == "/api/geocode":
            q = urllib.parse.parse_qs(parts.query).get("q", [""])[0].strip()
            if not q:
                self.send_json({"error": "q required"}, 400)
                return
            try:
                self.send_json({"results": geocode(q)})
            except Exception as exc:  # upstream failure — show, don't crash
                self.send_json({"error": f"geocode failed: {exc}"}, 502)
            return
        if parts.path == "/api/report":
            qs = urllib.parse.parse_qs(parts.query)
            try:
                lat = float(qs["lat"][0])
                lon = float(qs["lon"][0])
            except (KeyError, ValueError):
                self.send_json({"error": "lat and lon required"}, 400)
                return
            place = {
                "name": qs.get("name", ["?"])[0],
                "region": qs.get("region", [""])[0],
                "country": qs.get("country", [""])[0],
                "timeZone": qs.get("tz", ["Europe/Stockholm"])[0],
                "lat": lat,
                "lon": lon,
            }
            try:
                self.send_json(build_report(place))
            except Exception as exc:
                self.send_json({"error": f"forecast failed: {exc}"}, 502)
            return
        self._serve_static = True
        super().do_GET()

    def log_message(self, fmt, *args):
        pass  # keep logs quiet during development


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"dfs-app listening on :{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
