# Dfs — Dress for Success

Every morning my daughter asks: *what should I wear?* Dfs answers that
question automatically: it compiles weather forecasts and observations,
runs them through a decision model, and presents a clear clothing choice
in Swedish.

## How it works

```
yr.no (forecast) ─┐
                  ├─> weather summary ─> decision (Jev / threshold rules) ─> clothing by body zone
SMHI (observed) ──┘
```

- **Data sources** (both key-free): [yr.no / MET Norway](https://api.met.no/weatherapi/locationforecast/2.0/)
  for forecasts, [SMHI open data](https://opendata-download-metobs.smhi.se/) for current observations.
- **Decision model**: [TypeSafe Jev](https://openrouter.ai/models?order=top-weekly) via OpenRouter
  (`typesafe/jev-router`) returns a structured category + rationale. If no API
  key is configured, or the call fails, deterministic threshold rules produce a
  decision instead — the page is never empty.
- **Categories**: warm & dry, warm & rain risk, cold & dry, cold & slask,
  cold & rain, snow, hot — each mapped to garments per body zone
  (head, hands, neck, upper body, legs, feet).
- **Interface**: a Swedish web page with location search, a raw-data panel
  (hourly table + nearest station observations), and the decision card.
  A separate **kiosk view** (`/dfskiosk`) is designed for a dedicated
  screen (planned: Raspberry Pi with external monitor).

## Run it

```bash
docker compose up --build
# open http://localhost:8901/
```

Optionally enable the decision model:

```bash
OPENROUTER_API_KEY=sk-or-... docker compose up --build
```

The app is deliberately small: one Python file (stdlib only, no
dependencies), one static frontend, one container. Language strings are
collected in a single dict in `server.py` so translations are easy; code
and comments are English, user-facing text is Swedish.

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/healthz` | health check (`dfs-ok`) |
| `GET /api/geocode?q=<place>` | location search (yr.no) |
| `GET /api/report?lat=&lon=&name=&region=&tz=` | full report: weather summary, hourly rows, SMHI observation, decision, garments |

## Roadmap

- Morning compile job (~06:55) with persisted decisions
- Garment suggestions positioned on a body outline
- Raspberry Pi kiosk builds (V2/V3)
- More sources (SMHI warnings, personal weather stations)

## Deployment

This repository holds the idea and the interface. The deployment setup
(container placement, tunnels, release process) is maintained in a
separate, private repository.
