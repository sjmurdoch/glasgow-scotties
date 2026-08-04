# Scottie Route Planner

A walking route planner for [Scotties in the City](https://scottiesinthecity.co.uk/art-trail/), the Glasgow art trail in aid of Maggie's. Give it a starting point and how far you are willing to walk, and it works out the route that collects the most Scottie sculptures.

**Live site:** https://sjmurdoch.github.io/glasgow-scotties/

This is an unofficial fan-made tool, not affiliated with the trail organisers.

## How it works

### Where the coordinates come from

The trail's map is a [WP Go Maps](https://www.wpgmaps.com/) embed, which serves its markers from a public WordPress REST endpoint:

```
https://scottiesinthecity.co.uk/wp-json/wpgmza/v1/markers
```

Each marker carries a latitude, longitude, a short location description, and a link to the sculpture's own page. `scripts/fetch_scotties.py` pulls those, cross-references the trail listing page for the display names, and writes `docs/data/scotties.json`.

Two quirks are worth knowing about:

- Some markers are titled with the sponsoring studio or school rather than the sculpture. The marker called "Studio Paperpattern" is really *McDoodle*, and the one at Elie Street Nursery is *Angus*. The listing page is authoritative for names, so the script joins the two on the sculpture slug and follows redirects where a marker points at an alias.
- 92 sculptures are listed but only 91 have map markers. *Cleveden Secondary* has no location published, so it cannot be routed to and is left out.

### Stops, not sculptures

The 91 sculptures stand at only **50 distinct spots**. Every city library hosts a group of four or five "wee Scotties", and Buchanan Galleries has seven. `scripts/build_matrix.py` groups sculptures that share a coordinate into a single *stop* carrying a prize equal to how many Scotties are there. Reaching the Mitchell Library collects five at once.

### Real walking distances

Straight-line distance is a poor guide in Glasgow: the Clyde, the M8, and the rail corridors all force detours. Measured against the trail, the real walking distance is a median of **1.45×** the straight line, and as much as **7.4×** for the worst pair.

So the 50×50 matrix of walking distances is fetched once from [OSRM](https://project-osrm.org/)'s foot profile and shipped as a static file (`docs/data/trail.json`, 35 KB). The published site needs no routing service to plan between stops. Only the leg from your own starting point is looked up live, and if that request fails the planner falls back to straight-line distance scaled by 1.45 and says so.

### Choosing the route

Maximising sculptures collected within a budget is an [orienteering problem](https://en.wikipedia.org/wiki/Orienteering_problem) — a prize-collecting travelling salesman with a fuel limit. It is NP-hard, so `docs/route.js` uses a randomised greedy construction (GRASP) followed by 2-opt and Or-opt local search, restarted a few hundred times within a time bound.

Two details matter. The distance matrix is asymmetric, because the foot profile still respects some one-way restrictions, so reversing a segment means re-measuring it rather than comparing edge by edge. And after local search frees up distance, the planner tries to spend it on more stops before giving up.

### Limiting by time rather than distance

Most people know how long they have, not how many kilometres they want. Setting a time limit converts to the same currency the optimiser already works in: available minutes multiplied by walking pace becomes the distance budget, and the minutes spent at each stop become a *per-stop* cost charged alongside the walk to it.

Charging that per stop rather than correcting for it afterwards is what makes the answer right. How much lingering time a route needs depends on how many stops it chooses, which is exactly what the optimiser is deciding — so the two have to be traded off together. Raise the time at each stop from 3 to 15 minutes and a two-hour walk drops from seven stops to four, instead of quietly overrunning.

At 50 stops this settles in well under a second. That it actually reaches the optimum is tested rather than assumed: for budgets small enough that exhaustive search is feasible, `tests/test_optimality.py` computes the true optimum with a Held-Karp bitmask search and compares. Across budgets from 1 to 3.5 km, with and without a per-stop cost, the heuristic matches the exact answer on both the number of Scotties and the distance walked.

### What the distance figure means

The plan is costed from the precomputed matrix, but the line drawn on the map is OSRM's actual through-route, and it runs a few percent longer — each matrix entry snaps its two endpoints independently, while a real walk has to join up. Left alone that gap makes a "7 km" walk quietly 7.3 km on the ground. Once the real geometry arrives the planner reports the measured distance instead, recalculates the time from it, and says plainly if the walk turns out to exceed the limit you set.

### Most of the trail has opening hours

Every sculpture is open to the public, but only 22 of the 91 stand on the open street. The other 69 are at venues that open and close: 46 across eleven city libraries, the rest in museums, galleries, shopping centres, transport concourses, and two staffed office campuses. A route that is perfect on distance is still no use at nine o'clock on a Sunday, so `build_matrix.py` tags each stop `street` or `venue` from the location name the trail publishes, and the planner passes that on — per stop in the itinerary, and as a summary above it.

The tool deliberately does not claim to know actual opening times, only that they are worth checking. Nor does it suggest anywhere might turn you away, because nowhere will. The classification is a keyword match on location names and is deliberately conservative: anything unrecognised is treated as street, so it errs towards not nagging. One consequence is that gated parks and gardens, which can close at dusk, are currently counted as street.

## Features

- Start from your GPS location, a searched address or postcode, or a point picked on the map
- Limit the walk by **distance** or by **time available**, at your own walking pace
- Loop back to the start, or finish wherever the route ends
- Estimated walking time from your own pace and how long you linger at each stop
- Tick off Scotties you have already found; they are excluded from future routes and remembered in your browser
- Shareable links that restore a plan, and a Google Maps handoff for turn-by-turn directions

## Running it locally

```sh
python3 -m http.server -d docs
```

Then open http://localhost:8000/.

## Refreshing the data

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv run scripts/fetch_scotties.py     # docs/data/scotties.json
uv run scripts/build_matrix.py       # docs/data/trail.json
```

Both scripts take their settings from `config.toml`, and every setting can equally be given as an environment variable or a command-line option, with command line winning over environment over file:

```sh
uv run scripts/build_matrix.py --osrm-profile foot
SCOTTIES_OSRM_BASE_URL=http://localhost:5000 uv run scripts/build_matrix.py
```

Run `--help` on either script for the full list. If you are rebuilding the matrix often, point `osrm.base_url` at your own OSRM instance rather than leaning on the public demo server, which is rate limited.

## Tests

```sh
uv run playwright install chromium
uv run pytest
```

The tests serve `docs/` locally and stub OSRM, Nominatim, and the tile server, so they run offline and deterministically. The OSRM stub answers from the same precomputed matrix the site ships. They cover the optimiser's guarantees — never exceeding the budget, never visiting a stop twice, honouring collected sculptures, beating a naive nearest-first walk — and the page's behaviour end to end.

## Deployment

GitHub Actions publishes `docs/` to Pages on every push to `main` (`.github/workflows/pages.yml`). In the repository settings, set **Pages → Build and deployment → Source** to **GitHub Actions**.

## Data and licensing

Sculpture names and locations belong to the Scotties in the City trail. Walking distances come from OSRM and map data from [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, © OpenStreetMap contributors, ODbL. The code here is MIT licensed.
