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
