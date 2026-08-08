"""Tests for the route optimiser itself, driven through the browser so the
shipped module is the thing under test.
"""

from __future__ import annotations

import pytest

PLAN = """
async ({ args }) => {
  const module = await import('./route.js');
  const plan = module.planRoute(args);
  const check = module.measureRoute(plan.stops, args);
  return { ...plan, verifiedDistance: check.distance, verifiedScotties: check.scotties };
}
"""


COMPLETE = """
async ({ args }) => {
  const module = await import('./route.js');
  const plan = module.planCompleteRoute(args);
  const check = module.measureRoute(plan.stops, args);
  return { ...plan, verifiedDistance: check.distance, verifiedScotties: check.scotties };
}
"""


def build_args(trail_data: dict, overrides: dict) -> dict:
    """Planner arguments for the real trail, from a start point in the centre."""
    stops = trail_data["stops"]
    start = overrides.pop("start", {"lat": 55.8609, "lon": -4.2504})

    # Straight-line start distances keep these tests independent of any router.
    import math

    def straight(stop):
        radius = 6371000.0
        lat1, lat2 = math.radians(start["lat"]), math.radians(stop["lat"])
        dlat = lat2 - lat1
        dlon = math.radians(stop["lon"] - start["lon"])
        h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return round(2 * radius * math.asin(math.sqrt(h)) * 1.45)

    distances = [straight(stop) for stop in stops]
    args = {
        "matrix": trail_data["matrix"],
        "prizes": [stop["count"] for stop in stops],
        "startToStop": distances,
        "stopToStart": list(distances),
        "budget": 5000,
        "roundTrip": True,
    }
    args.update(overrides)
    return args


@pytest.fixture
def plan(page, trail_data):
    """Run planRoute in the page, defaulting to the real trail data."""

    def run(**overrides):
        return page.evaluate(PLAN, {"args": build_args(trail_data, overrides)})

    return run


@pytest.fixture
def complete(page, trail_data):
    """Run planCompleteRoute in the page, over the same trail data."""

    def run(**overrides):
        return page.evaluate(COMPLETE, {"args": build_args(trail_data, overrides)})

    return run


@pytest.mark.parametrize("budget_km", [0.5, 1, 2, 5, 10, 20])
def test_never_exceeds_the_budget(plan, budget_km):
    result = plan(budget=budget_km * 1000)
    assert result["distance"] <= budget_km * 1000 + 1e-6


@pytest.mark.parametrize("budget_km", [1, 5, 10])
def test_reported_totals_match_an_independent_measurement(plan, budget_km):
    result = plan(budget=budget_km * 1000)
    assert result["verifiedScotties"] == result["scotties"]
    assert result["verifiedDistance"] == pytest.approx(result["distance"], abs=1.0)


def test_no_route_when_nothing_is_within_reach(plan):
    result = plan(budget=10)
    assert result["stops"] == []
    assert result["scotties"] == 0


def test_a_bigger_budget_never_collects_fewer(plan):
    counts = [plan(budget=km * 1000)["scotties"] for km in (1, 2, 4, 8, 16)]
    assert counts == sorted(counts), counts


def test_finishing_anywhere_beats_returning_home(plan):
    loop = plan(budget=6000, roundTrip=True)
    oneway = plan(budget=6000, roundTrip=False)
    assert oneway["scotties"] >= loop["scotties"]


def test_visits_no_stop_twice(plan):
    result = plan(budget=15000)
    assert len(set(result["stops"])) == len(result["stops"])


def test_skipped_stops_are_left_out(plan, trail_data):
    baseline = plan(budget=6000)
    assert baseline["stops"], "expected a non-empty baseline route"

    skipped = baseline["stops"][:2]
    result = plan(budget=6000, skip=skipped)
    assert not set(result["stops"]) & set(skipped)


def test_stops_with_nothing_left_are_ignored(plan, trail_data):
    prizes = [stop["count"] for stop in trail_data["stops"]]
    emptied = list(prizes)
    emptied[0] = 0
    result = plan(budget=20000, prizes=emptied)
    assert 0 not in result["stops"]


def test_per_stop_cost_counts_against_the_budget(plan):
    """With a per-stop charge, travel plus charges must stay within budget."""
    result = plan(budget=10000, stopCost=750)
    assert result["cost"] <= 10000 + 1e-6
    assert result["cost"] == pytest.approx(
        result["distance"] + 750 * len(result["stops"]), abs=1.0
    )
    assert result["verifiedDistance"] == pytest.approx(result["distance"], abs=1.0)


def test_a_costlier_stop_buys_fewer_of_them(plan):
    """Charging more per stop must trade stops away, not overrun the budget."""
    cheap = plan(budget=10000, stopCost=0)
    dear = plan(budget=10000, stopCost=1500)
    assert len(dear["stops"]) < len(cheap["stops"])
    assert dear["cost"] <= 10000 + 1e-6


def test_per_stop_cost_can_rule_every_stop_out(plan):
    result = plan(budget=3000, stopCost=99999)
    assert result["stops"] == []
    assert result["scotties"] == 0


def test_same_inputs_give_the_same_route(plan):
    first = plan(budget=7000)
    second = plan(budget=7000)
    assert first["stops"] == second["stops"]
    assert first["scotties"] == second["scotties"]


def test_collects_the_clustered_stops_first(plan, trail_data):
    """A short walk from the city centre should pick up a multi-Scottie stop."""
    result = plan(budget=3000)
    chosen = [trail_data["stops"][index] for index in result["stops"]]
    assert any(stop["count"] > 1 for stop in chosen), [stop["name"] for stop in chosen]


def test_finishing_the_trail_visits_every_remaining_stop(complete, trail_data):
    """The completionist's question: leave nothing behind."""
    result = complete()
    assert sorted(result["stops"]) == list(range(len(trail_data["stops"])))
    assert result["scotties"] == len(trail_data["scotties"])
    assert result["verifiedDistance"] == pytest.approx(result["distance"], abs=1.0)


def test_finishing_the_trail_skips_what_is_already_collected(complete, trail_data):
    prizes = [stop["count"] for stop in trail_data["stops"]]
    done = list(prizes)
    for index in (0, 1, 2):
        done[index] = 0

    result = complete(prizes=done)
    assert not set(result["stops"]) & {0, 1, 2}
    assert len(result["stops"]) == len(prizes) - 3


def test_finishing_the_trail_is_shorter_than_walking_them_in_listed_order(
    complete, trail_data
):
    """The tour has to be optimised, not merely complete."""
    result = complete()
    matrix = trail_data["matrix"]
    order = list(range(len(trail_data["stops"])))
    in_order = sum(matrix[a][b] for a, b in zip(order, order[1:]))
    tour = sum(
        matrix[a][b] for a, b in zip(result["stops"], result["stops"][1:])
    )
    assert tour < in_order, f"{tour} vs {in_order} walking them in listed order"


def test_finishing_the_trail_reports_nothing_when_nothing_is_left(complete, trail_data):
    result = complete(prizes=[0] * len(trail_data["stops"]))
    assert result["stops"] == []
    assert result["scotties"] == 0


def test_beats_a_purely_greedy_nearest_first_walk(plan, trail_data):
    """The optimiser should do at least as well as naive nearest-neighbour."""
    result = plan(budget=8000)
    # Nearest-first: repeatedly walk to the closest unvisited stop that still
    # leaves enough budget to get home.
    matrix = trail_data["matrix"]
    stops = trail_data["stops"]
    import math

    start = {"lat": 55.8609, "lon": -4.2504}

    def straight(stop):
        radius = 6371000.0
        lat1, lat2 = math.radians(start["lat"]), math.radians(stop["lat"])
        dlat = lat2 - lat1
        dlon = math.radians(stop["lon"] - start["lon"])
        h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return round(2 * radius * math.asin(math.sqrt(h)) * 1.45)

    to_start = [straight(stop) for stop in stops]
    budget, used, current, visited, collected = 8000, 0, None, set(), 0
    while True:
        best = None
        for index in range(len(stops)):
            if index in visited:
                continue
            leg = to_start[index] if current is None else matrix[current][index]
            if used + leg + to_start[index] > budget:
                continue
            if best is None or leg < best[1]:
                best = (index, leg)
        if best is None:
            break
        used += best[1]
        current = best[0]
        visited.add(current)
        collected += stops[current]["count"]

    assert result["scotties"] >= collected, f"optimiser {result['scotties']} vs greedy {collected}"


def test_a_weighted_prize_breaks_ties_toward_the_richer_stop(plan):
    """How app.js expresses "the most different places".

    Each stop is given `PLACE_WEIGHT + its Scotties`, so place count dominates
    absolutely -- no route can hold more than the 91 on the trail, far under the
    weight -- while the Scottie count still decides between stops that are worth
    the same number of places. Without the second term the search would take a
    corner holding one over a library holding five for exactly the same walk.
    """
    args = {
        "matrix": [[0, 100], [100, 0]],
        "prizes": [1001, 1005],
        "startToStop": [50, 50],
        "stopToStart": [50, 50],
        # Room for exactly one of them: either costs 50 out and 50 back, and
        # taking both would cost 200.
        "budget": 120,
    }
    result = plan(**args)
    assert result["stops"] == [1], f"took the poorer stop: {result['stops']}"

    # One place still beats any number of Scotties at fewer places.
    lopsided = plan(**{**args, "prizes": [1001, 91], "budget": 120})
    assert lopsided["stops"] == [0], f"a bare Scottie count outranked a place: {lopsided['stops']}"
