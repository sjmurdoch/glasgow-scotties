"""End-to-end tests for the planner page."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect


def set_budget(page, km: float) -> None:
    page.fill("#distance-exact", str(km))
    page.dispatch_event("#distance-exact", "input")


def plan(page) -> None:
    page.click("#plan-button")
    expect(page.locator("#summary")).to_be_visible(timeout=15000)
    expect(page.locator("#plan-button")).to_be_enabled(timeout=15000)


def stat(page, name: str) -> str:
    return page.inner_text(f"#stat-{name}")


def distance_km(page) -> float:
    text = stat(page, "distance")
    value = float(re.findall(r"[\d.]+", text)[0])
    return value / 1000 if text.endswith("m") and not text.endswith("km") else value


def test_page_loads_every_stop(page, trail_data):
    expect(page.locator("h1")).to_contain_text("Scottie Route Planner")
    assert page.locator(".pin:not(.start)").count() == len(trail_data["stops"])


def test_checklist_lists_every_sculpture(page, trail_data):
    assert page.locator("#checklist label").count() == len(trail_data["scotties"])
    expect(page.locator("#collected-count")).to_contain_text(
        f"0 of {len(trail_data['scotties'])} collected"
    )


def test_plans_a_route_within_the_budget(page):
    set_budget(page, 5)
    plan(page)

    assert int(stat(page, "scotties")) > 0
    assert int(stat(page, "stops")) > 0
    assert distance_km(page) <= 5.0
    assert page.locator("#itinerary li").count() > 0


@pytest.mark.parametrize("budget_km", [1, 3, 8])
def test_route_respects_a_range_of_budgets(page, budget_km):
    set_budget(page, budget_km)
    plan(page)
    assert distance_km(page) <= budget_km + 1e-9


def test_a_longer_walk_finds_more_scotties(page):
    set_budget(page, 2)
    plan(page)
    fewer = int(stat(page, "scotties"))

    set_budget(page, 12)
    plan(page)
    more = int(stat(page, "scotties"))

    assert more > fewer


def test_itinerary_matches_the_summary(page, trail_data):
    set_budget(page, 6)
    plan(page)

    stop_names = {stop["name"] for stop in trail_data["stops"]}
    listed = page.locator("#itinerary .step-name").all_inner_texts()
    walking_stops = [name for name in listed if name in stop_names]

    assert len(walking_stops) == int(stat(page, "stops"))
    scotties_listed = page.locator("#itinerary .step-scotties li").count()
    assert scotties_listed == int(stat(page, "scotties"))


def test_round_trip_returns_to_the_start(page):
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#itinerary li").last).to_contain_text("Back to your start")


def test_finishing_anywhere_omits_the_return_leg(page):
    page.check("input[name='shape'][value='oneway']")
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#itinerary li").last).not_to_contain_text("Back to your start")


def test_collected_scotties_are_left_out(page, trail_data):
    set_budget(page, 5)
    plan(page)

    first_stop = page.locator("#itinerary .step-name").first.inner_text()
    names_at_stop = [
        scottie["name"]
        for stop in trail_data["stops"]
        if stop["name"] == first_stop
        for scottie in trail_data["scotties"]
        if scottie["id"] in stop["scotties"]
    ]
    assert names_at_stop

    for name in names_at_stop:
        page.locator("#checklist label", has_text=name).first.locator("input").check()

    plan(page)
    listed = page.locator("#itinerary .step-scotties a").all_inner_texts()
    assert not set(listed) & set(names_at_stop)


def test_collected_state_survives_a_reload(page, server):
    label = page.locator("#checklist label").first
    name = label.inner_text().split("—")[0].strip()
    label.locator("input").check()
    expect(page.locator("#collected-count")).to_contain_text("1 of")

    page.goto(f"{server}/index.html")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#collected-count")).to_contain_text("1 of")
    assert page.locator("#checklist label", has_text=name).first.locator("input").is_checked()


def test_clearing_collected_resets_the_checklist(page):
    page.locator("#checklist label").first.locator("input").check()
    expect(page.locator("#collected-count")).to_contain_text("1 of")
    page.click("#clear-collected")
    expect(page.locator("#collected-count")).to_contain_text("0 of")


def test_search_moves_the_starting_point(page):
    page.fill("#start-search", "Glasgow")
    page.click("#search-button")
    expect(page.locator("#start-label")).to_contain_text("Glasgow")


def test_picking_on_the_map_sets_the_start(page):
    page.click("#pick-button")
    expect(page.locator("#pick-button")).to_have_attribute("aria-pressed", "true")
    page.locator("#map").click(position={"x": 300, "y": 260})
    expect(page.locator("#pick-button")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#start-label")).to_contain_text("Start point:")


def test_a_permalink_restores_and_replans(page, server):
    page.goto(f"{server}/index.html#lat=55.86420&lon=-4.25180&km=4.0&shape=oneway")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=15000)

    assert page.input_value("#distance-exact") == "4.0"
    assert page.is_checked("input[name='shape'][value='oneway']")
    assert distance_km(page) <= 4.0


def test_route_is_drawn_on_the_map(page):
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#map path.leaflet-interactive")).to_have_count(1)


def test_impossible_budget_reports_no_route(page):
    set_budget(page, 0.1)
    page.click("#plan-button")
    expect(page.locator("#itinerary")).to_contain_text("No Scotties are reachable", timeout=15000)


def test_no_console_errors_during_a_normal_plan(page):
    set_budget(page, 5)
    plan(page)
    assert page.console_errors == []


def test_falls_back_to_estimates_when_the_router_is_down(offline_page):
    page = offline_page
    page.fill("#distance-exact", "5")
    page.dispatch_event("#distance-exact", "input")
    page.click("#plan-button")
    expect(page.locator("#summary")).to_be_visible(timeout=20000)
    expect(page.locator("#status")).to_contain_text("estimated")
    assert int(page.inner_text("#stat-scotties")) > 0
