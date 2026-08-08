# Cognitive walkthroughs

A log of the cognitive walkthroughs performed on the planner. Each entry records the persona it was done in, the issues that persona exposed, and what changed as a result.

At each stage a walkthrough asks the four standard questions:

1. **Goal** — will the user try to achieve the right result?
2. **Availability** — will the user notice that the correct action is available?
3. **Association** — will the user connect that action with the result they want?
4. **Feedback** — after acting, will the user see progress toward their goal?

## The completionist

**Persona:** a competitive collector — someone who intends to be the first person to collect all 91 Scotties, and who will make many walks over several days to do it. Walked 2026-08-08.

The persona matters, because it exposed a mismatch the tool did not previously acknowledge: **the planner was built around one walk, and this user's goal spans dozens of them.** Visiting every stop from George Square is around a 100 km round trip. Nobody does that in an afternoon. The completionist's real task is a campaign, and every stage below is judged against the campaign, not against a single outing.

### Stage 1 — Arrive at the site

*"Right. How big is this, and where do I stand?"*

| | Before | Verdict |
| --- | --- | --- |
| Goal | The masthead offered "the most Scotties you can collect on **one walk**". The user's goal is *all of them*. | ⚠️ The stated purpose is a subset of the user's purpose. |
| Availability | — | ok |
| Association | — | ok |
| Feedback | Nothing on the first screen said how many Scotties exist, or how many the user has. `0 of 91 collected` was real but sat at the foot of the checklist, below the map — off-screen on load at every width. | ❌ The user cannot see the goal or their position in it. |

**Changed:** a trail progress bar directly under the masthead, present from first paint and updated after every action. It names the size of the task (`91`), the user's position in it, and — once a route exists — shows the planned walk as a second, lighter segment of the same bar, so a walk reads as a *bite out of the campaign* rather than an isolated result.

### Stage 2 — Decide how far to walk

*"What would it actually take to finish this?"*

| | Before | Verdict |
| --- | --- | --- |
| Goal | The user wants to ask "how long is the shortest walk that gets me everything I still need?". The controls only accepted "cap me at N km / N minutes". | ❌ The question cannot be expressed. |
| Availability | The distance box tops out at 60 km, which returns 84 of 91 — so even brute force through the control does not answer it. | ❌ |
| Association | — | — |
| Feedback | — | — |

**Changed:** a third limit mode, **"Everything I still need"**, which plans the shortest route through every remaining stop instead of the most stops within a budget. This is a different optimisation problem — a travelling-salesman tour rather than orienteering — so it is a separate `planCompleteRoute` in `route.js` that reuses the same distance model and 2-opt/or-opt local search. It is the only control that speaks to the completionist's actual goal, and it is most useful at both ends of the campaign: at the start ("what am I taking on?") and at the finish ("what's the shortest walk that closes it out?").

### Stage 3 — Read the plan

*"Eighteen. Out of what?"*

| | Before | Verdict |
| --- | --- | --- |
| Goal | ok | ok |
| Availability | ok | ok |
| Association | ok | ok |
| Feedback | The summary reported `18 Scotties`, an absolute number with no denominator. Progress toward 91 was not shown anywhere near it. | ❌ |

**Changed:** the progress bar's planned segment and its caption — "this walk would take you to 18 of 91" — answer the denominator question next to the map the user is about to walk.

### Stage 4 — Walk the route and record what you find

The decisive stage, and the one that failed hardest.

| | Before | Verdict |
| --- | --- | --- |
| Goal | ok — the user knows to tick things off; the checklist says so. | ok |
| Availability | The only place to record a find was a flat, alphabetical list of 91 checkboxes, in a panel below the map, with no search. Standing at Buchanan Galleries with seven Scotties in front of you, you must find seven names among ninety-one. On a phone that is a 320px scroll box. | ❌ |
| Association | The itinerary lists exactly the Scotties you are standing in front of, grouped by stop, in walking order — and none of them were actionable. The correct action was nowhere near the place the user was looking. | ❌ |
| Feedback | Ticking a box updated the count at the bottom of the page, out of view. | ⚠️ |

**Changed:**

- Every Scottie in the itinerary is now a checkbox, labelled by its own name so the name is the tap target, and each stop carries a **"Collect all N here"** button. The action is where the user is looking.
- The same checkboxes appear in the map popups, because on a phone the map is the interface.
- Ticking a stop's last Scottie turns its step number into a ✓ and its map pin into a collected pin — immediate, local feedback in addition to the progress bar moving.
- A **search box** on the checklist, filtering by sculpture *and* location name, for finds made off-route.
- Recording a find no longer greys out the itinerary the user is navigating by. Ticking while walking still marks the *plan* stale — the numbers really are out of date — but the walking directions stay legible.

### Stage 5 — Plan the next walk

*"I finished at Whiteinch. What's next from here?"*

| | Before | Verdict |
| --- | --- | --- |
| Goal | ok | ok |
| Availability | A one-way route ended with "You finish at X" and no way to act on it. Continuing meant reading the stop name, scrolling up, retyping it into the search box, and hoping Nominatim found the same place. | ❌ |
| Association | — | — |
| Feedback | ok — the route does correctly go stale, and collected stops drop out of the next plan. | ok |

**Changed:** the finish step carries a **"Start my next walk here"** button that sets the start point to that stop.

### Stage 6 — The endgame

*"Six left. Where are they and what's the shortest way round them?"*

Covered by the Stage 2 change: with six left, "Everything I still need" plans exactly that walk, and the progress bar shows it closing the campaign. On the last tick the trail progress bar reads 91 of 91.

### Stage 7 — Protecting what you have

Not a stage the user chooses to enter, but one they can fall into.

| | Before | Verdict |
| --- | --- | --- |
| Feedback | **Clear all** wiped a campaign's worth of progress on a single click, with no confirmation and no undo. It sits next to a search box and a scrolling list — exactly where a mis-tap lands. | ❌ |

**Changed:** the button arms first. The first press turns it into "Clear 47 — tap again", which reverts after a few seconds if ignored. No modal dialog, so it stays testable and stays usable one-handed outdoors.

### What was already right

Worth recording so it does not get "improved" away:

- Collected Scotties really are excluded from subsequent plans, and the stale notice makes it clear when a displayed route no longer reflects that.
- Map pins carry the count still to collect at each stop, so the map already reads as a to-do list.
- Finishing the trail is congratulated rather than reported as a failed search.
- Every stop is public; nothing implies a sculpture is out of reach.

### What was deliberately left alone

The completionist is one user among several, and the casual visitor planning a single afternoon is still the common case:

- **Distance remains the default mode**, and the distance and time controls are untouched. "Everything I still need" is a third option, not a replacement.
- **The one-walk answer is unchanged.** `planRoute` was not modified; finishing the trail is a separate function, so the orienteering search and the optimality test that guards it are exactly as they were.
- **The itinerary still lists only what is still wanted**, so a visitor who has collected nothing sees precisely what they saw before.
- The checklist keeps its alphabetical order; the search box is an addition, not a reordering.

## The teacher

**Persona:** a P6 teacher organising a class activity around the trail — twenty-eight nine- and ten-year-olds, four adults, out of school at 10:00 and back for the bell at 13:00. The plan is made days ahead at a desk; the walk itself is led by adults working from whatever the teacher hands them. Success is not how many Scotties were collected. Success is that everyone came back on time. Walked 2026-08-08.

The persona matters because it inverts two of the tool's assumptions. **The user planning the walk is not the user walking it**, so the plan has to survive being handed on. And **almost nothing about how this party moves matches the defaults**: a supervised class in a city crosses roads, regroups, does head counts, and stands at each sculpture long enough for twenty-eight children to see it.

### Stage 1 — Arrive at the site

*"Is this thing any use for a school trip?"*

| | Before | Verdict |
| --- | --- | --- |
| Goal | The masthead offers "collect all 91 … one walk at a time", and the first thing under it is a personal `0 of 91 collected`. Both are right for the collector and slightly wrong here: this teacher wants one bounded outing and is not collecting anything. | ⚠️ |
| Availability | "Plan your walk" is the first heading. | ok |
| Association | Nothing on the screen suggested the tool knew a group from a lone adult. | ⚠️ |
| Feedback | — | ok |

**Changed:** nothing in the masthead or the progress bar — the trail readout is the tool's primary one and stays. The doubt is answered instead by the Stage 3 change: **"A school or youth group" is now one of the visible choices on the first screen**, which says the tool has heard of this trip without re-pitching the whole page at one persona.

### Stage 2 — Set the start point

The school. Typed into "Start from", found, set. No issues — the search, "Use my location" and "Pick on map" all work, and "Return to my start" is the default, which is what a school trip is.

### Stage 3 — Say how much walking is possible

The decisive stage, and the one where the tool was confidently wrong.

| | Before | Verdict |
| --- | --- | --- |
| Goal | "We have three hours." Expressible: "Time available" takes 3h 0m. | ok |
| Availability | The pace and the time at each stop are what turn three hours into a distance, and both sat inside a collapsed disclosure headed "Walking pace and time at each stop" — shut in distance mode. | ❌ |
| Association | Even opened, the controls ask for `km/h` and `min per stop`. A teacher knows they have a class of nine-year-olds; they do not know that this is 2.5 km/h, and they have no reason to doubt a figure the tool has already filled in. | ❌ |
| Feedback | The hint told a class it had "about 13.5 km of walking" available, and planning it produced **ten stops and 10.9 km** — a route no class walks in a morning, presented with no sign that the two numbers behind it were assumptions about a lone adult. | ❌ |

**Changed:** a **"Who is walking?"** field on the first screen, above "How much walking?", offering *on my own or with adults* / *with young children* / *a school or youth group*. Choosing one sets the pace and the time at each stop together, and states what it set, so the estimate can be trusted or corrected. The same three-hour window then plans **three stops and 6.0 km** instead of ten and 10.9.

The numbers are rough starting points, not measurements, and the tool says so by showing them; both fields stay editable underneath, and typing a pace by hand drops the preset rather than leaving a claim on screen that no longer describes the walk. The presets are not carried as a new URL parameter — the pace and dwell already travel in the permalink, so the preset is re-derived from them, which also means a link cannot arrive claiming a party its numbers contradict.

Defaults are unchanged: "on my own, or with adults" is 4.5 km/h and 3 minutes, exactly what the fields held before.

### Stage 4 — Read the plan

*"Are we back by one?"*

| | Before | Verdict |
| --- | --- | --- |
| Goal | ok | ok |
| Availability | ok | ok |
| Association | ok | ok |
| Feedback | The stat read `2h 54m` over the label **"estimated"**, which does not say estimating what. Whether that figure already includes standing at each sculpture is the difference between making the bell and missing it. | ⚠️ |

**Changed:** the label now reads **"with stops"**, which both names what is in the figure and contrasts with the "walking" figure beside it.

### Stage 5 — Hand the plan to the other three adults

The stage the tool had not been built for at all, and the worst single failure found.

| | Before | Verdict |
| --- | --- | --- |
| Goal | Get the plan onto paper, or onto three other phones. | — |
| Availability | "Copy link to this route" covers the phones. For paper there was nothing but Ctrl+P. | ⚠️ |
| Association | No affordance on a panel that had just answered the question. | ❌ |
| Feedback | **The printed plan was wrong.** The itinerary sits under `max-height: 46vh; overflow-y: auto`, and a printer honours that: a three-stop class walk came out on paper with five of the seven sculptures at Buchanan Galleries missing, the fifth cut off mid-name. The other two of the three pages were a blank map and a truncated alphabetical list of all 91. | ❌ |

**Changed:**

- A **"Print this plan"** button beside the existing share actions.
- A print stylesheet. The itinerary's height cap and overflow are lifted, which is the actual defect; a stop and its sculptures are kept on one page; and the controls, the map, the legend and the 91-item checklist come off the paper. Three pages of mostly nothing became one sheet listing every sculpture on the route.
- The sheet has to stand on its own once the controls are off it, so `#route-origin` — print-only — carries **where the walk starts, whether it comes back, and the pace the times were worked out at**.
- Tick boxes print empty and names print unstruck, because ticking happens in pen on the walk; a sheet printed for the next group must not arrive pre-marked with the last one's finds.
- The print block re-declares the light palette. It is last in the file for that reason: the dark palette is set on `:root`, and a teacher printing from a dark-mode laptop would otherwise get pale grey ink on white paper.

The stale notice is deliberately *kept* on paper. If the settings have changed since the route was planned, a printout of it is wrong, and that is worth saying on the sheet a class is about to be walked round on.

### Stage 6 — The walk itself

Mostly served already by the completionist's changes: the itinerary and the map popups both carry tick boxes, and multi-Scottie stops carry "Collect all N here", which is what a stop like Buchanan Galleries needs.

One addition. Two of the three stops on the class route are libraries, and the notice said to "check opening hours" — right for one visitor, incomplete for twenty-eight. With the group party selected it now adds **"With a group, it is worth phoning ahead."** It still claims no knowledge of any venue's hours, and still says nothing about any stop being off limits.

### What was already right

- The time limit genuinely binds: charging the time at each stop per stop rather than correcting afterwards is exactly what makes a slow party come back with fewer stops instead of overrunning.
- "Return to my start" is the default, which is what a school trip is.
- The optimiser needs no persuading to favour dense clusters. A short budget with a long dwell naturally picks the places holding four, five and seven sculptures, which is the good class trip: less walking, more looking.
- Per-leg distances in the itinerary let a teacher spot the one long leg that would break the trip.
- Every stop is public, and nothing implies otherwise.

### What was deliberately left alone

- **Splitting the class across several routes** — four groups of seven, each with an adult, on different loops so twenty-eight children are not crowded round one sculpture. `route.js` already takes a `skip` list, so the search would support it. It was still declined: it needs an adult per group, it is not how a class of this age is usually taken round a city centre, and N parallel itineraries would complicate the results panel, the map, the permalink and the Google Maps link for every other user of the tool. The dense-cluster walk answers the common case.
- **The map on paper.** A map is the thing you would most want on a printed plan, but it printed as a blank box with pins — the tiles are raster images a printer will not reliably fetch, and the route is an SVG overlay on top of them. Rather than ship a page of grey, the sheet carries the numbered itinerary with per-leg distances, and the Google Maps link covers navigation.
- **Road crossings, toilets and step-free routes**, all of which a risk assessment wants and none of which are in the data. Inventing them would be worse than omitting them.
- **A clock-time field** ("we set off at 10:00, back by 13:00"). The window is already expressible as a duration, and the tool says when a route exceeds it.
- **The masthead, the progress bar and the checklist**, which belong to the collector and are untouched.
