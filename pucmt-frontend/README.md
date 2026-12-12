# PUCMT Frontend — Productive Use Cluster Mapping Tool

React dashboard for exploring and filtering mini-grid investment clusters
across all 54 African countries.

---

## Quick Start

```bash
# Install dependencies
npm install

# Configure API URL
cp .env.example .env
# Edit .env → set REACT_APP_API_URL=http://localhost:8000

# Start dev server
npm start
# Opens at http://localhost:3000
```

---

## Features

- **Country switcher** — Switch between all 54 African countries from the top bar. Map pans smoothly to the selected country.
- **Interactive map** — Leaflet.js with colour-coded cluster markers (green/yellow/red by score)
- **Heatmap layer** — Toggle density heatmap overlay
- **Top clusters sidebar** — Ranked list with score rings and region metadata
- **Filters** — Min score slider, min population slider, region dropdown
- **Cluster detail panel** — Score breakdown bars, radar chart, key metrics
- **Live API** — All data fetched from FastAPI backend

---

## Project Structure

```
src/
├── components/
│   ├── MapView.js            # Leaflet map — dynamic centre per country
│   ├── Sidebar.js            # Top clusters + filters (country-aware)
│   ├── ClusterDetail.js      # Detail panel + radar chart
│   └── *.module.css          # Scoped styles
├── hooks/
│   └── useFilters.js         # Filter state + memoised filtering
├── pages/
│   ├── Dashboard.js          # Country switcher + layout orchestration
│   └── Dashboard.module.css
├── services/
│   └── api.js                # Axios client + all API calls
├── App.js
├── index.js
└── index.css                 # Design tokens + global styles
```

---

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `REACT_APP_API_URL` | `http://localhost:8000` | FastAPI backend URL |

---

## Build for Production

```bash
npm run build
# Output in build/
```
