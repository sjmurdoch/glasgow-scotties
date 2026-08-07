# Scottie Route Planner

A static walking-route planner for the Scotties in the City art trail in Glasgow, published to GitHub Pages from `docs/`. Given a start point and a limit (distance or time), it works out the route collecting the most sculptures.

Live: https://sjmurdoch.github.io/glasgow-scotties/

## Layout

| Path | What it is |
| --- | --- |
| `docs/` | The published site. Everything here ships as-is; there is no build step. |
| `docs/route.js` | The optimiser, as an ES module with no DOM dependencies. |
| `docs/app.js` | Map, controls, rendering. Imports `route.js`. |
| `docs/data/trail.json` | Generated. Sculptures, stops, and the walking-distance matrix. |
| `docs/vendor/leaflet/` | Vendored Leaflet 1.9.4 — deliberately not a CDN. |
| `scripts/` | The data pipeline and the deploy-time build stamper. |
| `tests/` | Playwright and unit tests. |

## Commands

```sh
python3 -m http.server -d docs        # serve locally on :8000

uv run scripts/fetch_scotties.py      # refresh docs/data/scotties.json
uv run scripts/build_matrix.py        # rebuild docs/data/trail.json

uv run playwright install chromium
uv run pytest                         # the whole suite
```

Pipeline settings live in `config.toml`, and every one of them can equally be given as an environment variable (`SCOTTIES_OSRM_PROFILE`) or a command-line option (`--osrm-profile`), with the command line winning over the environment over the file. `scripts/config.py` holds the single list of settings that makes all three forms work; add new settings there.

## Things that are the way they are for a reason

**The trail data is scraped, and the source has quirks.** The site's map is a WP Go Maps embed serving markers from `wp-json/wpgmza/v1/markers`. Marker titles are not reliably sculpture names — some carry the sponsoring studio or school instead, and one points at a redirecting alias — so `fetch_scotties.py` joins markers to the trail listing page on the sculpture slug and follows redirects. Cleveden Secondary is listed on the trail but has no published marker, so it cannot be routed to and is absent from the data.

**91 sculptures stand at 50 stops.** Each city library holds four or five, Buchanan Galleries seven. `build_matrix.py` groups sculptures sharing an exact coordinate into a stop carrying a prize equal to how many are there. Grouping on the coordinate rather than the name avoids inventing a proximity threshold. Route over stops, never over sculptures.

**Walking distances are precomputed, not computed live.** Straight-line distance is a median 1.45× understatement across this trail and up to 7.4× for pairs split by the Clyde, so the 50×50 matrix comes from OSRM once and ships as a static file. The published site needs no routing service to plan between stops; only the leg from the user's own start point is fetched live, with a straight-line × 1.45 fallback. The matrix is asymmetric — the foot profile respects some one-way restrictions — so reversing a route segment means re-measuring it, not comparing edge by edge.

**Time limits and distance limits share one currency.** `planRoute` works in metres. A time limit becomes `minutes × pace`, and minutes spent at each stop become `stopCost`, a per-stop charge. Charging dwell per stop rather than correcting afterwards is the whole point: how long a route stands still depends on how many stops it picks, which is what the optimiser is deciding. Raising dwell from 3 to 15 minutes should drop a two-hour walk from seven stops to four, not overrun.

**The distance shown is the measured one, not the planned one.** The plan is costed from the matrix, but the line drawn on the map is OSRM's actual through-route and runs longer, because each matrix entry snaps its endpoints independently while a real walk has to join up. How much longer varies with the route: a few percent over a long circuit, but 17% on a two-hour West End walk and 4.6× on a short there-and-back, so nothing in the interface may call the gap "slight". Once the geometry arrives, `reportMeasuredDistance` replaces the headline figure, the per-leg figures in the itinerary, and the time, and says so if the walk turns out to exceed the limit. Do not revert this to reporting the planned figure — a silent 4% understatement is how a 7 km walk becomes 7.3 km. Move the headline and the legs together or not at all: rewriting only the headline once left a walk billed as 432 m whose two steps read 47 m and 47 m.

**An overrun is shown where the number is, not only in the status line.** The status paragraph lives at the foot of the controls, a panel away from the estimate it contradicts, so `showOverLimit` also reddens the offending stat and puts `#limit-notice` directly under the summary. And durations in prose go through `formatDurationWords`, not `formatDuration`: "about 17m over your limit", in a sentence that had just said "5.3 km", reads as seventeen metres.

**The checklist wraps downwards.** It is 91 items under a `max-height`, and CSS multi-column under a height cap flows into further columns off to the *right* — `overflow-y: auto` quietly makes the x-axis scrollable too, which hid 60 of the 91 on desktop and 81 on a phone behind a scrollbar macOS does not draw until you are already scrolling. Keep it a grid. A test that only counts the labels will not notice; `test_every_sculpture_can_be_reached_without_scrolling_sideways` measures whether they are actually inside the box.

**Every stop is open to the public.** Stops are tagged `street` or `venue`, meaning only whether reaching one depends on the time of day. An earlier version wrongly labelled two stops as private sites that might turn visitors away; that was incorrect and put people off collecting them. Never imply a stop is off limits. The tool says opening hours are worth checking; it does not claim to know them.

**`[hidden]` is forced with `!important`.** Class selectors like `.summary { display: grid }` outrank the user agent's `[hidden] { display: none }`, which once left a first-time visitor looking at a route of zeroes. Keep the attribute authoritative.

## Testing

Tests serve `docs/` locally and stub OSRM, Nominatim, and the tile server, so they run offline and deterministically. The OSRM stub answers from the same matrix the site ships, which keeps it honest without pretending to be a router. Tiles are fulfilled with a blank PNG rather than aborted, so console-error assertions stay meaningful.

`tests/test_optimality.py` checks the heuristic against the true optimum: for budgets small enough to brute force, a Held-Karp bitmask search finds the exact answer and the planner must match it on both Scotties collected and distance walked. If you change the search, this is the test that tells you whether it still works.

Prefer testing behaviour a user would notice over implementation detail. Several past bugs — a stale route presented as current, an unreachable budget leaving "Working out the best route…" on screen forever — were invisible to assertions that only checked elements existed.

## Deploying

Pushing to `main` triggers `.github/workflows/pages.yml`, which stamps the footer with the commit via `scripts/stamp_build.py` and publishes `docs/`. The stamp edits the workflow's own checkout only; `docs/index.html` in the repo keeps its placeholder and reads "running from a working copy" when served locally. The stamp step must stay before the upload step, and a test asserts that ordering.

## Local environment notes

Chromium cannot launch inside the Claude Code sandbox on this machine — it dies with a Mach port `Permission denied`. Run anything that starts a browser unsandboxed, with an absolute `PLAYWRIGHT_BROWSERS_PATH`, because `$TMPDIR` differs between sandboxed and unsandboxed commands. Sandboxed `uv` calls need `UV_CACHE_DIR` pointed somewhere writable.

The SSH agent has been unreliable in this working copy. If `git push` fails with `communication with agent failed`, push over HTTPS with the `gh` token instead of changing the `origin` remote.
