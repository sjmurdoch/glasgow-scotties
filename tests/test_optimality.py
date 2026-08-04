"""Check the heuristic against the exact optimum.

The planner uses a randomised heuristic because orienteering is NP-hard. For
small budgets, though, few enough stops are in range that the true optimum can
be found by exhaustive search, so the claim that the heuristic lands on it is
testable rather than merely asserted.

The exact answer comes from a Held-Karp style bitmask search: the cheapest way
to visit each subset of reachable stops ending at each stop, then the best
prize among the subsets that fit the budget.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
START = {"lat": 55.8609, "lon": -4.2504}  # George Square
MAX_BRUTE_FORCE_STOPS = 16


def haversine(a: dict, b: dict) -> float:
    radius = 6371000.0
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    dlat = lat2 - lat1
    dlon = math.radians(b["lon"] - a["lon"])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(h))


@pytest.fixture(scope="module")
def problem(trail_data):
    stops = trail_data["stops"]
    return {
        "matrix": trail_data["matrix"],
        "prizes": [stop["count"] for stop in stops],
        "start": [round(haversine(START, stop) * 1.45) for stop in stops],
    }


def exact_optimum(problem, budget: float, stop_cost: float) -> tuple[int, float]:
    """Best collectable prize within budget, by exhaustive search."""
    start, matrix, prizes = problem["start"], problem["matrix"], problem["prizes"]
    reachable = [
        i for i in range(len(prizes)) if 2 * start[i] + stop_cost <= budget and prizes[i] > 0
    ]
    if len(reachable) > MAX_BRUTE_FORCE_STOPS:
        pytest.skip(f"{len(reachable)} stops in range is too many to brute force")

    n = len(reachable)
    infinity = float("inf")
    # best[mask][last] = least distance visiting exactly mask, ending at last.
    best = [[infinity] * n for _ in range(1 << n)]
    for k, stop in enumerate(reachable):
        best[1 << k][k] = start[stop] + stop_cost

    for mask in range(1 << n):
        row = best[mask]
        for last in range(n):
            travelled = row[last]
            if travelled == infinity:
                continue
            for nxt in range(n):
                if mask >> nxt & 1:
                    continue
                extended = travelled + matrix[reachable[last]][reachable[nxt]] + stop_cost
                if extended < best[mask | 1 << nxt][nxt]:
                    best[mask | 1 << nxt][nxt] = extended

    top_prize, top_distance = 0, 0.0
    for mask in range(1 << n):
        prize = sum(prizes[reachable[k]] for k in range(n) if mask >> k & 1)
        if prize < top_prize:
            continue
        for last in range(n):
            total = best[mask][last]
            if total == infinity:
                continue
            total += start[reachable[last]]
            if total <= budget and (prize > top_prize or total < top_distance):
                top_prize, top_distance = prize, total
    return top_prize, top_distance


PLAN = """
async ({ args }) => {
  const module = await import('./route.js');
  return module.planRoute(args);
}
"""


def heuristic(page, problem, budget: float, stop_cost: float) -> dict:
    return page.evaluate(
        PLAN,
        {
            "args": {
                "matrix": problem["matrix"],
                "prizes": problem["prizes"],
                "startToStop": problem["start"],
                "stopToStart": problem["start"],
                "budget": budget,
                "stopCost": stop_cost,
                "roundTrip": True,
            }
        },
    )


@pytest.mark.parametrize("budget_km", [1.0, 1.5, 2.0, 2.5, 3.0, 3.5])
def test_matches_the_exact_optimum(page, problem, budget_km):
    budget = budget_km * 1000
    best_prize, _ = exact_optimum(problem, budget, 0)
    found = heuristic(page, problem, budget, 0)
    assert found["scotties"] == best_prize
    assert found["distance"] <= budget + 1e-6


@pytest.mark.parametrize("budget_km", [2.0, 3.0, 4.0])
def test_matches_the_exact_optimum_with_a_per_stop_cost(page, problem, budget_km):
    """Time mode charges for each stop, which changes which route is best."""
    budget, stop_cost = budget_km * 1000, 225  # 3 minutes at 4.5 km/h
    best_prize, _ = exact_optimum(problem, budget, stop_cost)
    found = heuristic(page, problem, budget, stop_cost)
    assert found["scotties"] == best_prize
    assert found["cost"] <= budget + 1e-6


def test_the_exact_search_agrees_with_a_hand_checked_case(problem):
    """Guards the reference implementation itself against silent breakage."""
    prize, distance = exact_optimum(problem, 1000, 0)
    assert prize == 7
    assert 900 < distance <= 1000
