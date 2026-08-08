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

**The prize is a setting, not a fact.** "Aim for" chooses what `planRoute` maximises, and it is the only thing that differs between the two aims — the search itself is untouched. `planPrizes` hands it either the uncollected Scottie count per stop, or `PLACE_WEIGHT + that count` for any stop with something left. The weight makes the ordering lexicographic: no route can hold more than 91 Scotties, far below the weight, so one more place always beats any number of extra sculptures, while the second term still breaks ties toward the richer stop rather than taking a corner holding one over a library holding five for the same walk. Keep `currentPrizes` returning true Scottie counts — `renderItinerary` uses it to decide whether the trail is finished. And because the search returns the prize it maximised, `plan()` overwrites `state.result.scotties` with `plannedGain()` before anything reports it; without that, a places-mode walk bills itself as "8039 Scotties".

**Walking distances are precomputed, not computed live.** Straight-line distance is a median 1.45× understatement across this trail and up to 7.4× for pairs split by the Clyde, so the 50×50 matrix comes from OSRM once and ships as a static file. The published site needs no routing service to plan between stops; only the leg from the user's own start point is fetched live, with a straight-line × 1.45 fallback. The matrix is asymmetric — the foot profile respects some one-way restrictions — so reversing a route segment means re-measuring it, not comparing edge by edge.

**Time limits and distance limits share one currency.** `planRoute` works in metres. A time limit becomes `minutes × pace`, and minutes spent at each stop become `stopCost`, a per-stop charge. Charging dwell per stop rather than correcting afterwards is the whole point: how long a route stands still depends on how many stops it picks, which is what the optimiser is deciding. Raising dwell from 3 to 15 minutes should drop a two-hour walk from seven stops to four, not overrun.

**The distance shown is the measured one, not the planned one.** The plan is costed from the matrix, but the line drawn on the map is OSRM's actual through-route and runs longer, because each matrix entry snaps its endpoints independently while a real walk has to join up. How much longer varies with the route: a few percent over a long circuit, but 17% on a two-hour West End walk and 4.6× on a short there-and-back, so nothing in the interface may call the gap "slight". Once the geometry arrives, `reportMeasuredDistance` replaces the headline figure, the per-leg figures in the itinerary, and the time, and says so if the walk turns out to exceed the limit. Do not revert this to reporting the planned figure — a silent 4% understatement is how a 7 km walk becomes 7.3 km. Move the headline and the legs together or not at all: rewriting only the headline once left a walk billed as 432 m whose two steps read 47 m and 47 m.

**An overrun is shown where the number is, not only in the status line.** The status paragraph lives at the foot of the controls, a panel away from the estimate it contradicts, so `showOverLimit` also reddens the offending stat and puts `#limit-notice` directly under the summary. And durations in prose go through `formatDurationWords`, not `formatDuration`: "about 17m over your limit", in a sentence that had just said "5.3 km", reads as seventeen metres.

**The checklist wraps downwards.** It is 91 items under a `max-height`, and CSS multi-column under a height cap flows into further columns off to the *right* — `overflow-y: auto` quietly makes the x-axis scrollable too, which hid 60 of the 91 on desktop and 81 on a phone behind a scrollbar macOS does not draw until you are already scrolling. Keep it a grid. A test that only counts the labels will not notice; `test_every_sculpture_can_be_reached_without_scrolling_sideways` measures whether they are actually inside the box.

**Every stop is open to the public.** Stops are tagged `street` or `venue`, meaning only whether reaching one depends on the time of day. An earlier version wrongly labelled two stops as private sites that might turn visitors away; that was incorrect and put people off collecting them. Never imply a stop is off limits. The tool says opening hours are worth checking; it does not claim to know them.

**Anything from outside the page goes through `escapeHtml` before it reaches `innerHTML`.** Three sources qualify: the `from` permalink parameter, the Nominatim `display_name`, and every stop and sculpture name, which come from a scrape. Leaflet assigns a string popup body straight to `innerHTML`, and the itinerary steps are `innerHTML` too, so both are HTML sinks. A security review found four interpolations that skipped the helper — the start-marker popup, the itinerary step name, the "You finish at X" line, and the nearest-stop suggestion — while the map popup escaped the very same `stop.name`. `textContent` and `setAttribute` do not parse markup and need no escaping; the sinks to watch are `innerHTML` and `bindPopup`/`setPopupContent` with a string. `scripts/fetch_scotties.py` unescapes before stripping tags, never the other way round: strip-then-unescape let `&lt;img src=x onerror=…&gt;` past the regex with no angle brackets to match and then assembled it into the tag the regex existed to remove. `tests/test_app.py` has an escaping section and `tests/test_fetch_scotties.py` guards the scraper; both fail if the escaping is removed.

**`[hidden]` is forced with `!important`.** Class selectors like `.summary { display: grid }` outrank the user agent's `[hidden] { display: none }`, which once left a first-time visitor looking at a route of zeroes. Keep the attribute authoritative.

**The goal is 91, not one good walk.** Finishing the trail is a campaign of a dozen outings — the full tour is about 100 km — so the trail progress bar under the masthead is the tool's primary readout, not decoration. It states the total before any action is taken, and its second hatched segment shows the planned walk as a bite out of the 91 so a route reads as progress rather than an isolated score. Everything that changes `state.collected` goes through `setCollected`, which is what keeps the checklist, the itinerary, the map pins and the bar in agreement. See `COGNITIVE-WALKTHROUGHS.md` for the reasoning.

**A find is recorded from wherever the user is looking.** The alphabetical list of 91 is the last resort, not the mechanism: standing at Buchanan Galleries with seven in front of you, finding seven names among ninety-one is not a thing anyone does outdoors. The itinerary and the map popups both carry checkboxes, and multi-Scottie stops carry a "Collect all N here" button. Two consequences to preserve: `refreshItinerarySteps` updates the steps in place rather than re-rendering, because the steps list only what is still wanted and a re-render would make each entry vanish the instant it was found; and `drawStops` updates markers rather than rebuilding the layer, because rebuilding closes the popup the user is halfway down. The stale fade covers the summary only — ticking mid-walk does invalidate the totals, but not the directions being navigated by.

**Finishing the trail is a mode, not a big number in the distance box.** "Everything I still need" runs `planCompleteRoute`, a shortest-tour search over every remaining stop, because the completionist's question is "what does finishing take?" and an orienteering search under a budget cannot answer it — the box caps at 60 km and the answer is around 100. There is no budget in this mode, so `planBudget` returns `Infinity`, nothing can overrun, and the status must not talk about what "the plan allowed".

**Pace and dwell are asked as "who is walking?", not as km/h.** They decide what any limit is worth, and nobody can estimate their own party in km/h. Left on the adult defaults, a teacher's three-hour school window planned a ten-stop, 10.9 km march and said so with no hint that the numbers behind it were assumptions; the group preset turns the same window into three stops and 6 km. `PARTY_PRESETS` sets both numbers together and the hint states what it set, because a preset the user cannot check is not better than a control they cannot use. Both fields stay editable, and editing one deselects the preset rather than leaving a claim on screen that no longer describes the walk. The preset is not a URL parameter — pace and dwell already travel in the permalink, so `syncPartyToValues` re-derives it, which is also what stops a link arriving with a party its own numbers contradict. The figures are rough starting points, not measurements; do not present them as measured.

**The plan gets printed, and the printer used to lose most of it.** A group walk is planned once and led by several adults from that one plan. `.itinerary` sits under `max-height: 46vh; overflow-y: auto` and a printer honours it, so a three-stop walk printed with five of Buchanan Galleries' seven sculptures missing, the fifth cut mid-name, followed by two pages of blank map and truncated checklist. The `@media print` block lifts the cap, drops the controls, map, legend and 91-item checklist, and shows `#route-origin` — the only place on paper that says where the walk starts, whether it returns, and the pace the times assume. It must stay last in `style.css`: it re-declares the light palette, and without that a dark-mode browser prints pale grey on white. Tick boxes print empty and names print unstruck, because a sheet printed for the next group must not arrive carrying the last one's finds. The stale notice is deliberately kept on paper — a printout of a stale route is wrong, and the sheet should say so.

**Clearing collected Scotties arms first.** One tap used to wipe a campaign, next to a search box and a scrolling list, with no undo. The button becomes "Clear N — tap again" and stands down after a few seconds or on any other action. Not a `confirm()`: it would block the page and is no easier to hit correctly one-handed outdoors.

## Testing

Tests serve `docs/` locally and stub OSRM, Nominatim, and the tile server, so they run offline and deterministically. The OSRM stub answers from the same matrix the site ships, which keeps it honest without pretending to be a router. Tiles are fulfilled with a blank PNG rather than aborted, so console-error assertions stay meaningful.

`tests/test_optimality.py` checks the heuristic against the true optimum: for budgets small enough to brute force, a Held-Karp bitmask search finds the exact answer and the planner must match it on both Scotties collected and distance walked. If you change the search, this is the test that tells you whether it still works.

Prefer testing behaviour a user would notice over implementation detail. Several past bugs — a stale route presented as current, an unreachable budget leaving "Working out the best route…" on screen forever — were invisible to assertions that only checked elements existed.

## Cognitive walkthough

To perform a cognitive walkthrough from the perspective of a given persona, use the following instruction.

> Take on the persona of [INSERT PERSONA DEFINITION HERE].
>
> Perform a cognitive walkthough. Update the app so that at each stage:
> - The user will try to achieve the right result
> - The user will notice that the correct action is available
> - The user will associate the correct action with the result they're trying to achieve
> - After the action is performed, the user will see that progress is made toward the goal
>
> This persona is only one of several that will use the app, so take care not to compromise existing qualities of the app without good reason.
>
> Add a summary of each cognitive walkthrough performed to COGNITIVE-WALKTHROUGHS.md, including the persona, issues identified, and changes made.

## Deploying

Pushing to `main` triggers `.github/workflows/pages.yml`, which stamps the footer with the commit via `scripts/stamp_build.py` and publishes `docs/`. The stamp edits the workflow's own checkout only; `docs/index.html` in the repo keeps its placeholder and reads "running from a working copy" when served locally. The stamp step must stay before the upload step, and a test asserts that ordering.

## Local environment notes

Chromium cannot launch inside the Claude Code sandbox on this machine — it dies with a Mach port `Permission denied`. Run anything that starts a browser unsandboxed, with an absolute `PLAYWRIGHT_BROWSERS_PATH`, because `$TMPDIR` differs between sandboxed and unsandboxed commands. Sandboxed `uv` calls need `UV_CACHE_DIR` pointed somewhere writable.

The SSH agent has been unreliable in this working copy. If `git push` fails with `communication with agent failed`, push over HTTPS with the `gh` token instead of changing the `origin` remote.
