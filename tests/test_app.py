"""End-to-end tests for the planner page."""

from __future__ import annotations

import json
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


def parse_km(text: str) -> float:
    text = text.strip()
    value = float(re.findall(r"[\d.]+", text)[0])
    return value / 1000 if text.endswith("m") and not text.endswith("km") else value


def distance_km(page) -> float:
    return parse_km(stat(page, "distance"))


CONTRAST_JS = """
(sel) => {
  const lum = (c) => { const [r,g,b]=c.map(v=>{v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4);});
    return 0.2126*r+0.7152*g+0.0722*b; };
  const parse = (s) => (s.match(/\\d+(\\.\\d+)?/g)||[0,0,0]).slice(0,3).map(Number);
  const bgOf = (el) => { let e=el; while(e){ const bg=getComputedStyle(e).backgroundColor;
      if(bg && !bg.includes('rgba(0, 0, 0, 0)')) return bg; e=e.parentElement; } return 'rgb(255,255,255)'; };
  const el=document.querySelector(sel); const cs=getComputedStyle(el);
  const l1=lum(parse(cs.color)), l2=lum(parse(bgOf(el)));
  const [hi,lo]=l1>l2?[l1,l2]:[l2,l1];
  return (hi+0.05)/(lo+0.05);
}
"""


def test_map_pins_have_meaningful_names_for_screen_readers(page):
    """Leaflet makes every pin a tab stop; bare numbers tell a user nothing."""
    labels = page.evaluate(
        """() => [...document.querySelectorAll('#map .leaflet-marker-icon')]
             .map(e => e.getAttribute('aria-label'))"""
    )
    assert labels, "expected map markers"
    assert all(label for label in labels), "every pin needs an accessible name"
    assert any("still to collect" in label for label in labels)
    assert any("Your starting point" == label for label in labels)


def test_a_skip_link_bypasses_the_map(page):
    link = page.locator(".skip-link")
    assert link.get_attribute("href") == "#collected-heading"
    # Off-screen until focused, then visible.
    assert link.bounding_box()["x"] < 0
    page.keyboard.press("Tab")
    assert page.evaluate("() => document.activeElement.classList.contains('skip-link')")
    assert link.bounding_box()["x"] >= 0


def test_route_pins_differ_by_shape_not_only_colour(page):
    set_budget(page, 6)
    plan(page)
    shapes = page.evaluate(
        """() => {
          const on = document.querySelector('#map .pin.on-route');
          const off = document.querySelector('#map .pin:not(.on-route):not(.start)');
          const g = e => getComputedStyle(e).borderRadius;
          return [g(on), g(off)];
        }"""
    )
    assert shapes[0] != shapes[1], f"route and off-route pins share a shape: {shapes}"


@pytest.mark.parametrize("selector", ["button.primary", ".masthead p", ".hint", ".stat-label"])
def test_dark_mode_text_meets_contrast(browser, server, selector):
    context = browser.new_context(viewport={"width": 1400, "height": 950}, color_scheme="dark")
    page = context.new_page()
    page.goto(f"{server}/index.html")
    page.wait_for_selector("body[data-ready='true']")
    try:
        ratio = page.evaluate(CONTRAST_JS, selector)
        assert ratio >= 4.5, f"{selector} contrast {ratio:.2f} in dark mode"
    finally:
        context.close()


def test_touch_targets_are_not_browser_default_size(page):
    sizes = page.evaluate(
        """() => [...document.querySelectorAll("input[type=checkbox], input[type=radio]")]
             .map(e => { const r = e.getBoundingClientRect(); return Math.min(r.width, r.height); })"""
    )
    assert sizes and min(sizes) >= 18, f"smallest control {min(sizes)}px"


def test_finishing_the_trail_congratulates_rather_than_reporting_failure(page, trail_data):
    page.evaluate(
        """(ids) => localStorage.setItem('glasgow-scotties.collected', JSON.stringify(ids))""",
        [s["id"] for s in trail_data["scotties"]],
    )
    page.reload()
    page.wait_for_selector("body[data-ready='true']")
    set_budget(page, 10)
    page.click("#plan-button")

    expect(page.locator("#itinerary")).to_contain_text("collected all", timeout=15000)
    expect(page.locator("#itinerary")).to_contain_text("well done")
    expect(page.locator("#status")).to_contain_text("Nothing left to plan")
    # Not framed as an error, and not telling them to walk further.
    expect(page.locator("#status")).not_to_have_class(re.compile("error"))
    expect(page.locator("#status")).not_to_contain_text("longer walk")


def test_an_out_of_range_distance_shows_the_value_actually_used(page):
    page.fill("#distance-exact", "999999")
    page.dispatch_event("#distance-exact", "input")
    page.dispatch_event("#distance-exact", "change")
    assert page.input_value("#distance-exact") == "60.0"
    expect(page.locator("#distance-output")).to_have_text("60.0 km")


def test_an_absurd_time_is_normalised(page):
    page.check("input[name='limit'][value='time']")
    page.fill("#time-hours", "99")
    page.dispatch_event("#time-hours", "input")
    page.dispatch_event("#time-hours", "change")
    assert page.input_value("#time-hours") == "24"
    expect(page.locator("#time-output")).to_have_text("24h 0m")


def test_denied_location_names_the_other_ways_to_set_a_start(page):
    """A refused permission is a dead end unless the way out is spelled out."""
    page.click("#locate-button")
    expect(page.locator("#status")).to_contain_text("Could not get your location", timeout=15000)
    expect(page.locator("#status")).to_contain_text("postcode")
    expect(page.locator("#status")).to_contain_text("Pick on map")


def set_time(page, hours: int, minutes: int = 0) -> None:
    page.check("input[name='limit'][value='time']")
    page.fill("#time-hours", str(hours))
    page.dispatch_event("#time-hours", "input")
    page.fill("#time-minutes", str(minutes))
    page.dispatch_event("#time-minutes", "input")


def minutes_shown(page) -> int:
    text = stat(page, "time")
    hours = re.search(r"(\d+)h", text)
    mins = re.search(r"(\d+)m", text)
    return (int(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)


def test_choosing_a_time_limit_swaps_the_controls(page):
    expect(page.locator("#distance-field")).to_be_visible()
    expect(page.locator("#time-field")).to_be_hidden()

    page.check("input[name='limit'][value='time']")
    expect(page.locator("#time-field")).to_be_visible()
    expect(page.locator("#distance-field")).to_be_hidden()
    # Pace decides the answer now, so it must not stay tucked away.
    assert page.evaluate("() => document.getElementById('pace-details').open")


@pytest.mark.parametrize("hours,minutes", [(1, 0), (2, 0), (3, 30)])
def test_route_fits_within_the_time_available(page, hours, minutes):
    set_time(page, hours, minutes)
    plan(page)
    assert minutes_shown(page) <= hours * 60 + minutes


def test_time_estimate_accounts_for_time_spent_at_each_stop(page):
    """The reported time must equal walking time plus dwell at every stop."""
    set_time(page, 3)
    plan(page)

    pace = float(page.input_value("#pace"))
    dwell = float(page.input_value("#dwell"))
    km = float(re.findall(r"[\d.]+", stat(page, "distance"))[0])
    stops = int(stat(page, "stops"))

    expected = (km / pace) * 60 + dwell * stops
    assert abs(minutes_shown(page) - expected) <= 1.5, (minutes_shown(page), expected)


def test_longer_dwell_leaves_time_for_fewer_stops(page):
    """Lingering longer at each stop must cost stops, not silently overrun."""
    set_time(page, 2)
    plan(page)
    quick_stops = int(stat(page, "stops"))
    assert minutes_shown(page) <= 120

    page.fill("#dwell", "20")
    page.dispatch_event("#dwell", "input")
    plan(page)
    assert minutes_shown(page) <= 120
    assert int(stat(page, "stops")) < quick_stops


def test_a_faster_walker_collects_more(page):
    set_time(page, 2)
    page.fill("#pace", "3")
    page.dispatch_event("#pace", "input")
    plan(page)
    slow = int(stat(page, "scotties"))

    page.fill("#pace", "6")
    page.dispatch_event("#pace", "input")
    plan(page)
    assert int(stat(page, "scotties")) >= slow


def test_more_time_finds_more_scotties(page):
    set_time(page, 1)
    plan(page)
    fewer = int(stat(page, "scotties"))
    set_time(page, 4)
    plan(page)
    assert int(stat(page, "scotties")) > fewer


def test_impossible_time_limit_reports_in_minutes_not_kilometres(page):
    set_time(page, 0, 5)
    page.click("#plan-button")
    expect(page.locator("#itinerary")).to_contain_text("within that time", timeout=15000)
    expect(page.locator("#status")).to_contain_text("Allow more time")
    expect(page.locator("#summary")).to_be_hidden()


def test_time_permalink_round_trips(page, server):
    page.goto(f"{server}/index.html#lat=55.86420&lon=-4.25180&mins=150&shape=loop&pace=5.0&dwell=4")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=20000)

    assert page.is_checked("input[name='limit'][value='time']")
    assert page.input_value("#time-hours") == "2"
    assert page.input_value("#time-minutes") == "30"
    assert page.input_value("#pace") == "5.0"
    assert minutes_shown(page) <= 150


def test_nothing_looks_like_a_result_before_planning(page):
    """The panel must not greet a first-time visitor with a route of zeroes."""
    expect(page.locator("#summary")).to_be_hidden()
    expect(page.locator("#result-actions")).to_be_hidden()
    expect(page.locator("#no-route-yet")).to_be_visible()
    expect(page.locator("#no-route-yet")).to_contain_text("Plan my route")


def test_unreachable_budget_explains_itself_and_clears_the_working_message(page):
    set_budget(page, 0.2)
    page.click("#plan-button")
    expect(page.locator("#itinerary")).to_contain_text("No Scotties are reachable", timeout=15000)

    # The status must resolve, not sit on "Working out the best route...".
    expect(page.locator("#status")).not_to_contain_text("Working out")
    expect(page.locator("#status")).to_contain_text("No route found")
    expect(page.locator("#itinerary")).to_contain_text("shortest trip from here")
    expect(page.locator("#summary")).to_be_hidden()
    expect(page.locator("#result-actions")).to_be_hidden()


def test_changing_the_distance_marks_the_route_out_of_date(page):
    set_budget(page, 4)
    plan(page)
    expect(page.locator("#stale-notice")).to_be_hidden()

    set_budget(page, 12)
    expect(page.locator("#stale-notice")).to_be_visible()
    expect(page.locator("#stale-notice")).to_contain_text("plan again")

    plan(page)
    expect(page.locator("#stale-notice")).to_be_hidden()


def test_ticking_off_a_scottie_marks_the_route_out_of_date(page):
    set_budget(page, 5)
    plan(page)
    expect(page.locator("#stale-notice")).to_be_hidden()
    page.locator("#checklist label").first.locator("input").check()
    expect(page.locator("#stale-notice")).to_be_visible()


def test_moving_the_start_marks_the_route_out_of_date(page):
    set_budget(page, 5)
    plan(page)
    page.fill("#start-search", "Glasgow")
    page.click("#search-button")
    expect(page.locator("#stale-notice")).to_be_visible()


def test_one_way_route_says_where_you_finish(page):
    page.check("input[name='shape'][value='oneway']")
    set_budget(page, 8)
    plan(page)
    last = page.locator("#itinerary li").last
    expect(last).to_contain_text("You finish at")
    expect(last).to_contain_text("back to your start point")


def test_repeated_street_names_are_numbered(page):
    """Two stops on one street must not read as doubling back."""
    set_budget(page, 6)
    plan(page)
    names = page.locator("#itinerary .step-name").all_inner_texts()
    stop_names = [n for n in names if not n.startswith(("Back to", "You finish"))]
    bases = [re.sub(r" \(\d+ of \d+\)$", "", n) for n in stop_names]
    for base in set(bases):
        if bases.count(base) > 1:
            repeated = [n for n in stop_names if n.startswith(base)]
            assert all(re.search(r"\(\d+ of \d+\)$", n) for n in repeated), repeated
            break


def test_timed_stops_are_flagged_in_the_itinerary(page):
    """Most of the trail sits somewhere that opens and closes."""
    set_budget(page, 6)
    plan(page)
    tags = page.locator("#itinerary .tag").all_inner_texts()
    assert tags, "expected at least one timed venue on a city-centre route"
    assert all("opening hours" in tag for tag in tags)


def test_a_route_through_venues_warns_about_opening_hours(page):
    set_budget(page, 6)
    plan(page)
    notice = page.locator("#access-notice")
    expect(notice).to_be_visible()
    expect(notice).to_contain_text("opening hours")


def test_the_opening_hours_warning_reads_as_english_for_one_stop(page, server, trail_data):
    """A one-stop route used to announce "1 of these 1 stops are at venues"."""
    matrix = trail_data["matrix"]
    venues = [i for i, s in enumerate(trail_data["stops"]) if s["access"] == "venue"]
    # The most isolated venue, so a minimal budget can reach nothing else.
    index = max(venues, key=lambda i: min(matrix[i][j] for j in range(len(matrix)) if j != i))
    venue = trail_data["stops"][index]

    page.goto(f"{server}/index.html#lat={venue['lat']:.5f}&lon={venue['lon']:.5f}&km=0.1&shape=loop")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=15000)

    assert stat(page, "stops") == "1"
    expect(page.locator("#access-notice")).to_contain_text(
        "This stop is at a venue with opening hours"
    )


def test_the_access_warning_clears_when_a_plan_finds_nothing(page):
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#access-notice")).to_be_visible()

    set_budget(page, 0.2)
    page.click("#plan-button")
    expect(page.locator("#itinerary")).to_contain_text("No Scotties are reachable", timeout=15000)
    expect(page.locator("#access-notice")).to_be_hidden()


def test_every_stop_is_open_to_the_public(trail_data):
    """The whole trail is publicly accessible; only the hours vary.

    An earlier version wrongly labelled two stops as private sites that might
    turn visitors away, which would put people off collecting them.
    """
    assert {stop["access"] for stop in trail_data["stops"]} == {"street", "venue"}


def test_nothing_in_the_interface_suggests_a_stop_is_off_limits(page):
    set_budget(page, 20)
    plan(page)
    text = page.inner_text("body").lower()
    for phrase in ["private site", "may not be open", "not open to visitors", "restricted"]:
        assert phrase not in text, f"interface implies a stop is off limits: {phrase!r}"


def test_the_staffed_campuses_are_treated_as_timed_venues(trail_data):
    """Open to visitors, but staffed sites rather than public thoroughfares."""
    campuses = [
        stop
        for stop in trail_data["stops"]
        if stop["name"] in {"Barclays Campus", "RBS Giffnock"}
    ]
    assert len(campuses) == 2
    assert all(stop["access"] == "venue" for stop in campuses)


def test_footer_reports_how_fresh_the_data_is(page, trail_data):
    expect(page.locator("#data-date")).to_contain_text("checked")
    expect(page.locator("#data-date")).to_contain_text(trail_data["generated"][:10])


def _route_measuring(page, metres: float) -> None:
    """Make the router report a specific real-world length for the drawn line."""

    def handler(route):
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": metres,
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[-4.2504, 55.8609], [-4.2535, 55.8620]],
                            },
                        }
                    ],
                }
            ),
        )

    page.route("**/router.project-osrm.org/route/**", handler)


def test_the_distance_shown_is_the_one_actually_walked(page):
    """The matrix costs the plan; the drawn route is what gets walked."""
    _route_measuring(page, 8200)
    set_budget(page, 9)
    plan(page)
    page.wait_for_timeout(1200)

    assert distance_km(page) == pytest.approx(8.2, abs=0.05)


def test_a_route_that_measures_over_the_limit_says_so(page):
    """A silent few percent over budget is how a 7 km walk becomes 7.3 km."""
    _route_measuring(page, 9800)
    set_budget(page, 7)
    plan(page)
    page.wait_for_timeout(1200)

    expect(page.locator("#status")).to_contain_text("over your limit")
    expect(page.locator("#status")).to_have_class(re.compile("error"))
    assert distance_km(page) == pytest.approx(9.8, abs=0.05)


def test_an_overrun_in_minutes_is_not_written_as_metres(page):
    """"about 17m over your limit" sat in a sentence that had just said
    "5.3 km", where it reads as seventeen metres."""
    _route_measuring(page, 12000)
    set_time(page, 2)
    plan(page)
    page.wait_for_timeout(1200)

    status = page.inner_text("#status")
    assert "over your limit" in status
    assert "min" in status, status
    assert not re.search(r"\d\s*m\b(?!in)", status.split("—")[-1]), status


def test_an_overrun_is_flagged_beside_the_estimate_it_breaks(page):
    """The warning used to live only under the button, a panel away from the
    figure it contradicts, which carried no sign anything was wrong."""
    _route_measuring(page, 12000)
    set_time(page, 2)
    plan(page)
    page.wait_for_timeout(1200)

    expect(page.locator("#limit-notice")).to_be_visible()
    expect(page.locator("#limit-notice")).to_contain_text("over the 2 hr you asked for")
    assert page.locator("#stat-time").evaluate("e => e.closest('.stat').classList.contains('over')")


def test_a_route_within_the_limit_carries_no_overrun_flag(page):
    set_time(page, 3)
    plan(page)
    page.wait_for_timeout(1200)

    expect(page.locator("#limit-notice")).to_be_hidden()
    assert page.locator(".stat.over").count() == 0


def _route_with_uniform_legs(page, metres_per_leg: float) -> None:
    """A through-route whose legs differ from the planned matrix costs, which
    is how the real service behaves — each matrix entry snaps its two ends
    independently, while a real walk has to join up."""

    def handler(route):
        coords = route.request.url.split("?")[0].rsplit("/", 1)[-1]
        points = [[float(v) for v in pair.split(",")] for pair in coords.split(";")]
        legs = [metres_per_leg] * (len(points) - 1)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": sum(legs),
                            "legs": [{"distance": leg} for leg in legs],
                            "geometry": {"type": "LineString", "coordinates": points},
                        }
                    ],
                }
            ),
        )

    page.route("**/router.project-osrm.org/route/**", handler)


def test_the_steps_add_up_to_the_distance_in_the_headline(page):
    """Rewriting the headline to the measured route but leaving the steps at
    their planned costs put "47 m" and "47 m" under a total of "432 m"."""
    _route_with_uniform_legs(page, 600)
    set_budget(page, 5)
    plan(page)
    page.wait_for_timeout(1200)

    shown = page.locator("#itinerary .leg-distance").all_inner_texts()
    assert shown, "expected per-step distances"
    legs = [parse_km(text) for text in shown]

    assert all(leg == pytest.approx(0.6, abs=0.01) for leg in legs), shown
    assert sum(legs) == pytest.approx(distance_km(page), abs=0.05)


def test_a_big_gap_from_the_plan_is_not_called_slight(page):
    """On a short there-and-back the streets can measure several times the
    plan, which "measures slightly longer" flatly misdescribed."""
    # Short legs keep the measured walk inside the budget, so this exercises
    # the gap-from-plan wording rather than the overrun warning.
    _route_with_uniform_legs(page, 400)
    set_budget(page, 9)
    plan(page)
    page.wait_for_timeout(1200)

    status = page.inner_text("#status")
    assert "over your limit" not in status, status
    assert "slightly" not in status, status
    assert re.search(r"\d+% (further|less)", status), status


def test_the_time_estimate_follows_the_measured_distance(page):
    _route_measuring(page, 9000)
    set_budget(page, 9)
    plan(page)
    page.wait_for_timeout(1200)

    pace = float(page.input_value("#pace"))
    dwell = float(page.input_value("#dwell"))
    stops = int(stat(page, "stops"))
    expected = (9.0 / pace) * 60 + dwell * stops
    assert abs(minutes_shown(page) - expected) <= 1.5


def test_footer_shows_which_build_is_running(page):
    build = page.locator("#build-version")
    expect(build).to_be_visible()
    # Unstamped locally; the deploy workflow replaces this with the commit.
    expect(build).to_contain_text("working copy")


def test_map_legend_explains_the_pins(page):
    legend = page.locator(".legend")
    expect(legend).to_be_visible()
    expect(legend).to_contain_text("starting point")
    expect(legend).to_contain_text("walking order")
    expect(legend).to_contain_text("Scotties waiting")


def test_page_loads_every_stop(page, trail_data):
    expect(page.locator("h1")).to_contain_text("Scottie Route Planner")
    # Scoped to the map: the legend also renders sample pins.
    assert page.locator("#map .pin:not(.start)").count() == len(trail_data["stops"])


def test_checklist_lists_every_sculpture(page, trail_data):
    assert page.locator("#checklist label").count() == len(trail_data["scotties"])
    expect(page.locator("#collected-count")).to_contain_text(
        f"0 of {len(trail_data['scotties'])} collected"
    )


REACHABLE_JS = """
(width) => {
  const box = document.querySelector('.checklist');
  const panel = box.parentElement;
  const previous = panel.style.width;
  if (width) panel.style.width = width + 'px';
  void box.offsetWidth;
  const bounds = box.getBoundingClientRect();
  const labels = [...box.querySelectorAll('label')];
  const within = labels.filter((l) => {
    const r = l.getBoundingClientRect();
    return r.left >= bounds.left - 1 && r.right <= bounds.right + 1;
  }).length;
  const result = {
    total: labels.length,
    within,
    scrollWidth: box.scrollWidth,
    clientWidth: box.clientWidth,
  };
  panel.style.width = previous;
  void box.offsetWidth;
  return result;
}
"""


@pytest.mark.parametrize("width", [None, 390])
def test_every_sculpture_can_be_reached_without_scrolling_sideways(page, width):
    """Counting the labels was not enough: a capped multi-column list flows into
    further columns off to the right, so 60 of the 91 sat behind a horizontal
    scrollbar macOS does not draw until you are already scrolling."""
    box = page.evaluate(REACHABLE_JS, width)

    assert box["within"] == box["total"], (
        f"only {box['within']} of {box['total']} sculptures are within the box"
    )
    assert box["scrollWidth"] <= box["clientWidth"] + 1, "the checklist scrolls sideways"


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
    # Stops on a repeated street name carry a "(1 of 2)" suffix.
    listed = [re.sub(r" \(\d+ of \d+\)$", "", name) for name in listed]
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
    # Clearing arms first -- a campaign's worth of ticks is not a one-tap loss.
    page.click("#clear-collected")
    expect(page.locator("#collected-count")).to_contain_text("1 of")
    page.click("#clear-collected")
    expect(page.locator("#collected-count")).to_contain_text("0 of")


def test_clearing_everything_takes_two_deliberate_taps(page):
    """"Clear all" sat next to a scrolling list, one mis-tap from wiping weeks
    of collecting, with no confirmation and no undo."""
    for index in range(3):
        page.locator("#checklist label").nth(index).locator("input").check()
    expect(page.locator("#collected-count")).to_contain_text("3 of")

    page.click("#clear-collected")
    expect(page.locator("#clear-collected")).to_contain_text("3")
    expect(page.locator("#clear-collected")).to_contain_text("tap again")
    expect(page.locator("#collected-count")).to_contain_text("3 of")

    # Doing anything else stands the button back down.
    page.locator("#checklist label").nth(4).locator("input").check()
    expect(page.locator("#clear-collected")).to_have_text("Clear all")
    expect(page.locator("#collected-count")).to_contain_text("4 of")


# ------------------------------------------------------------- the campaign
#
# Tests for the completionist: someone whose goal is all 91, over many walks,
# not the best single outing. See COGNITIVE-WALKTHROUGH.md.


def test_the_size_of_the_trail_is_stated_before_any_action(page, trail_data):
    """A first-time visitor could not see what "all of them" meant, nor where
    they stood: the only running total sat below the map."""
    total = len(trail_data["scotties"])
    expect(page.locator("#progress-count")).to_have_text(f"0 of {total} collected")
    expect(page.locator("#progress-note")).to_contain_text(f"{total} still to find")


def test_trail_progress_is_visible_without_scrolling(page):
    """It is no use as a goal readout if it starts off the bottom of the page."""
    box = page.locator("#trail-progress").bounding_box()
    height = page.evaluate("() => window.innerHeight")
    assert box["y"] + box["height"] <= height, box


def bar_percent(page, which: str) -> float:
    """The declared width of a progress segment. Measuring the rendered box
    instead catches the bar mid-transition and reads nearly zero."""
    width = page.evaluate(f"() => document.getElementById('progress-{which}').style.width")
    return float(width.rstrip("%")) if width else 0.0


def test_trail_progress_moves_when_a_scottie_is_ticked_off(page, trail_data):
    total = len(trail_data["scotties"])
    assert bar_percent(page, "done") == 0

    page.locator("#checklist label").first.locator("input").check()
    expect(page.locator("#progress-count")).to_have_text(f"1 of {total} collected")
    assert bar_percent(page, "done") == pytest.approx(100 / total, abs=0.01)


def test_a_planned_walk_reads_as_progress_toward_all_of_them(page, trail_data):
    """"18 Scotties" is not an answer to "out of how many?"."""
    set_budget(page, 6)
    plan(page)
    found = int(stat(page, "scotties"))
    total = len(trail_data["scotties"])

    expect(page.locator("#progress-note")).to_contain_text(f"take you to {found} of {total}")
    assert bar_percent(page, "plan") == pytest.approx(100 * found / total, abs=0.01)


def test_a_find_can_be_recorded_from_the_itinerary(page):
    """Standing at a stop, the itinerary is what is on screen -- not the
    alphabetical list of 91 below the map."""
    set_budget(page, 6)
    plan(page)

    first = page.locator("#itinerary li[data-stop]").first
    name = first.locator(".step-scotties label").first.inner_text()
    # Tapping the name, not the 18px square -- that is the target outdoors.
    first.locator(".step-scotties label").first.click()

    expect(page.locator("#progress-count")).to_contain_text("1 of")
    assert page.locator("#checklist label", has_text=name).first.locator("input").is_checked()
    # The entry stays put, struck through, rather than vanishing mid-walk.
    expect(first.locator(".step-scotties li").first).to_have_class(re.compile("found"))


def test_a_whole_stop_can_be_collected_in_one_tap(page):
    """Buchanan Galleries holds seven; ticking seven names out of ninety-one
    is not something anyone does standing in the street."""
    set_budget(page, 6)
    plan(page)

    stop = page.locator("#itinerary li[data-stop]", has=page.locator(".collect-stop")).first
    count = stop.locator("input[data-scottie]").count()
    assert count > 1
    stop.locator(".collect-stop").click()

    expect(page.locator("#progress-count")).to_contain_text(f"{count} of")
    expect(stop.locator(".step-progress")).to_contain_text(f"All {count} collected")
    expect(stop.locator(".step-number")).to_have_class(re.compile("done"))
    expect(stop.locator(".collect-stop")).to_be_disabled()


def test_a_find_can_be_recorded_from_the_map(page):
    """On a phone the map is the interface, and the popup must survive the tick
    so the rest of the stop can be ticked off too."""
    page.locator("#map .pin:not(.start)").nth(3).click()
    popup = page.locator(".leaflet-popup")
    expect(popup).to_be_visible()

    popup.locator("input[data-scottie]").first.check()
    expect(page.locator("#progress-count")).to_contain_text("1 of")
    expect(popup).to_be_visible()
    expect(popup.locator(".popup-scottie").first).to_have_class(re.compile("found"))


def test_recording_a_find_does_not_grey_out_the_walk_in_progress(page):
    """Ticking mid-walk does make the totals stale, but the directions the user
    is navigating by have to stay readable."""
    set_budget(page, 6)
    plan(page)
    page.locator("#itinerary input[data-scottie]").first.check()

    expect(page.locator("#stale-notice")).to_be_visible()
    opacity = page.evaluate(
        "() => getComputedStyle(document.getElementById('itinerary')).opacity"
    )
    assert float(opacity) == 1.0, opacity


def test_the_checklist_can_be_searched(page):
    page.fill("#checklist-search", "mitchell")
    visible = page.locator("#checklist label:visible")
    assert 0 < visible.count() < 10
    for text in visible.all_inner_texts():
        assert "mitchell" in text.lower()

    page.fill("#checklist-search", "zzzz")
    expect(page.locator("#checklist-empty")).to_be_visible()

    page.fill("#checklist-search", "")
    expect(page.locator("#checklist-empty")).to_be_hidden()


def test_the_next_walk_can_start_where_this_one_finished(page):
    """Finishing the trail takes many walks; the next begins where you stopped."""
    page.check("input[name='shape'][value='oneway']")
    set_budget(page, 8)
    plan(page)

    last = page.locator("#itinerary li").last
    finish = last.locator(".step-name").inner_text().replace("You finish at ", "")
    last.locator(".next-walk").click()

    expect(page.locator("#start-label")).to_contain_text(finish)
    expect(page.locator("#stale-notice")).to_be_visible()


def test_finishing_the_trail_is_something_the_user_can_ask_for(page, trail_data):
    """The completionist's actual question -- "what does finishing take?" --
    could not be expressed through a control that only caps them at N km."""
    page.check("input[name='limit'][value='complete']")
    expect(page.locator("#distance-field")).to_be_hidden()
    expect(page.locator("#time-field")).to_be_hidden()
    expect(page.locator("#complete-field")).to_be_visible()

    plan(page)
    assert int(stat(page, "scotties")) == len(trail_data["scotties"])
    assert int(stat(page, "stops")) == len(trail_data["stops"])
    expect(page.locator("#progress-note")).to_contain_text(
        f"take you to {len(trail_data['scotties'])} of {len(trail_data['scotties'])}"
    )
    # There is no limit in this mode, so nothing can be over one.
    expect(page.locator("#limit-notice")).to_be_hidden()
    expect(page.locator(".stat.over")).to_have_count(0)
    expect(page.locator("#status")).not_to_have_class(re.compile("error"))


def test_finishing_the_trail_is_not_described_as_overrunning_a_plan(page, trail_data):
    """Nothing "allowed" anything in this mode, so the measured-versus-planned
    wording is the wrong sentence: the number wanted is the walking left."""
    page.check("input[name='limit'][value='complete']")
    plan(page)
    page.wait_for_timeout(1500)

    status = page.inner_text("#status")
    assert "the plan allowed" not in status, status
    assert "over your limit" not in status, status
    assert f"{len(trail_data['scotties'])} Scotties you still need" in status, status
    assert "on the move" in status, status


def test_finishing_the_trail_covers_only_what_is_left(page, trail_data):
    first_stop = trail_data["stops"][0]
    page.evaluate(
        """(ids) => localStorage.setItem('glasgow-scotties.collected', JSON.stringify(ids))""",
        first_stop["scotties"],
    )
    page.reload()
    page.wait_for_selector("body[data-ready='true']")

    page.check("input[name='limit'][value='complete']")
    plan(page)

    remaining = len(trail_data["scotties"]) - len(first_stop["scotties"])
    assert int(stat(page, "scotties")) == remaining
    assert int(stat(page, "stops")) == len(trail_data["stops"]) - 1


def test_a_finish_the_trail_permalink_round_trips(page, server):
    page.goto(f"{server}/index.html#lat=55.86420&lon=-4.25180&all=1&shape=loop")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=30000)
    assert page.is_checked("input[name='limit'][value='complete']")


# --------------------------------------------------------- the group outing
#
# Tests for the teacher taking a class out: a fixed window, a pace nothing like
# an adult's, and a plan three other adults have to carry. See
# COGNITIVE-WALKTHROUGHS.md.


def choose_party(page, value: str) -> None:
    page.check(f"input[name='party'][value='{value}']")


def test_who_is_walking_is_asked_before_a_pace_in_kilometres_per_hour(page):
    """A teacher knows they have a class of nine-year-olds. They do not know
    that this is 2.5 km/h, and will not open a disclosure called "walking pace"
    to say so -- which in distance mode stays shut."""
    expect(page.locator("#party-field")).to_be_visible()
    for value in ("adults", "children", "group"):
        expect(page.locator(f"input[name='party'][value='{value}']")).to_be_visible()
    assert not page.evaluate("() => document.getElementById('pace-details').open")


def test_naming_the_party_sets_the_pace_and_the_time_at_each_stop(page):
    assert page.input_value("#pace") == "4.5"
    assert page.input_value("#dwell") == "3"

    choose_party(page, "group")
    assert float(page.input_value("#pace")) == 2.5
    assert float(page.input_value("#dwell")) == 10
    expect(page.locator("#party-hint")).to_contain_text("2.5 km/h")

    choose_party(page, "children")
    assert float(page.input_value("#pace")) == 3.5
    assert float(page.input_value("#dwell")) == 5


def test_a_school_group_is_planned_a_walk_a_class_could_actually_do(page):
    """The decisive failure. On the adult defaults a three-hour school window
    was planned as a ten-stop, 10.9 km march, and the tool said so with no hint
    that the two numbers behind it were guesses about a lone adult."""
    set_time(page, 3)
    plan(page)
    adult_stops = int(stat(page, "stops"))
    adult_km = distance_km(page)

    choose_party(page, "group")
    plan(page)
    assert int(stat(page, "stops")) < adult_stops, "a class is walked no further than an adult"
    assert distance_km(page) < adult_km
    # Still filling the window it was given, rather than quietly shrinking.
    assert minutes_shown(page) <= 180


def test_the_budget_hint_follows_the_party_before_anything_is_planned(page):
    """The hint is where the tool first commits to a number, and on the adult
    default it offered a class "about 13.5 km of walking"."""
    set_time(page, 3)
    adult = page.inner_text("#time-budget-hint")
    assert "13.5 km" in adult, adult

    choose_party(page, "group")
    hint = page.inner_text("#time-budget-hint")
    assert "7.5 km" in hint, hint
    assert "10 min at each stop" in hint, hint


def test_typing_a_pace_by_hand_stops_the_app_claiming_a_preset(page):
    """The presets are a way in, not a cage: someone who knows their group walks
    at 3.1 km/h can still say so, and must not be told they chose a preset."""
    choose_party(page, "group")
    page.click("#pace-details summary")
    page.fill("#pace", "3.1")
    page.dispatch_event("#pace", "input")

    checked = page.evaluate(
        "() => document.querySelector('input[name=party]:checked')?.value ?? null"
    )
    assert checked is None, f"still claiming the {checked!r} preset at 3.1 km/h"
    expect(page.locator("#party-hint")).to_contain_text("3.1 km/h")


def test_a_shared_link_reproduces_the_party_the_walk_was_planned_for(page, server):
    """The teacher plans it; three other adults open the link. If the preset did
    not follow the pace it travels with, they would read an adult's timings."""
    page.goto(f"{server}/index.html#lat=55.86420&lon=-4.25180&mins=180&pace=2.5&dwell=10&shape=loop")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=15000)
    assert page.is_checked("input[name='party'][value='group']")


def test_a_group_visiting_a_venue_is_told_to_phone_ahead(page):
    """A library that welcomes one visitor still wants warning that
    twenty-eight are coming at eleven."""
    choose_party(page, "group")
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#access-notice")).to_contain_text("phoning ahead")

    choose_party(page, "adults")
    plan(page)
    notice = page.inner_text("#access-notice")
    assert "opening hours" in notice
    assert "phoning ahead" not in notice


def test_the_time_estimate_says_it_includes_the_stops(page):
    """"estimated" did not say estimating what, and the answer decides whether a
    class is back for the bell."""
    set_budget(page, 6)
    plan(page)
    label = page.locator("#stat-time").locator("xpath=following-sibling::span").inner_text()
    assert "stops" in label.lower(), label


# ------------------------------------------------------------- on paper
#
# The walk is led by several adults from one plan, so it has to survive a
# printer. Untouched, it did not.


def printed(page):
    """The page as a printer sees it."""
    page.emulate_media(media="print")
    return page


def test_the_printed_plan_lists_every_sculpture_on_the_route(page):
    """The itinerary sits under `max-height: 46vh; overflow-y: auto`, and a
    printer honours it: a three-stop class walk came out on paper with five of
    the seven sculptures at Buchanan Galleries cut off mid-name."""
    choose_party(page, "group")
    set_time(page, 3)
    plan(page)
    wanted = page.locator("#itinerary .step-scotties label").all_inner_texts()
    assert len(wanted) >= 8, f"expected a multi-sculpture route, got {wanted}"

    printed(page)
    box = page.evaluate(
        """() => { const e = document.getElementById('itinerary');
                   return [e.scrollHeight, e.clientHeight]; }"""
    )
    assert box[0] <= box[1] + 1, f"the printed itinerary is clipped: {box}"

    for label in page.locator("#itinerary .step-scotties label").all():
        expect(label).to_be_visible()


def test_the_printed_plan_carries_what_the_controls_said(page):
    """On paper the controls are gone, so the sheet has to say where the walk
    starts, whether it comes back, and the pace the times assume."""
    choose_party(page, "group")
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#route-origin")).to_be_hidden()

    printed(page)
    origin = page.locator("#route-origin")
    expect(origin).to_be_visible()
    expect(origin).to_contain_text("George Square")
    expect(origin).to_contain_text("2.5 km/h")
    expect(origin).to_contain_text("Returns to the same place")


def test_the_printed_plan_drops_the_map_and_the_other_ninety_one(page):
    """Two of the three printed pages were a blank map and a truncated
    alphabetical list of all 91, neither of any use on the walk."""
    set_budget(page, 6)
    plan(page)
    printed(page)

    for selector in ("#map", "#checklist", "#distance-field", "#result-actions", ".legend"):
        expect(page.locator(selector)).to_be_hidden()
    expect(page.locator("#itinerary")).to_be_visible()
    expect(page.locator("#summary")).to_be_visible()


def test_a_printed_tick_sheet_starts_empty_even_after_a_walk(page):
    """Printing a fresh sheet for the next group must not carry over the ticks
    from the last one as struck-through names."""
    set_budget(page, 6)
    plan(page)
    page.locator("#itinerary .step-scotties input").first.check()
    printed(page)
    decoration = page.evaluate(
        """() => getComputedStyle(
             document.querySelector('#itinerary .step-scotties li.found label')
           ).textDecorationLine"""
    )
    assert decoration == "none", decoration


def test_the_printed_plan_is_readable_from_a_dark_mode_browser(browser, server):
    """The dark palette is set on :root, and a printer would otherwise put pale
    grey ink on white paper."""
    context = browser.new_context(viewport={"width": 1400, "height": 1000}, color_scheme="dark")
    page = context.new_page()
    page.goto(f"{server}/index.html")
    page.wait_for_selector("body[data-ready='true']")
    try:
        page.emulate_media(media="print")
        for selector in ("#results-heading", "#route-origin", ".stat-label"):
            ratio = page.evaluate(CONTRAST_JS, selector)
            assert ratio >= 4.5, f"{selector} prints at contrast {ratio:.2f}"
    finally:
        context.close()


# ------------------------------------------------------- places, not Scotties
#
# 91 sculptures at 50 stops, seven of them at Buchanan Galleries, so "the most
# Scotties" and "the most of Glasgow" are different walks. Only the prize handed
# to the optimiser changes between them.


def choose_aim(page, value: str) -> None:
    page.check(f"input[name='aim'][value='{value}']")


def test_the_aim_defaults_to_the_most_scotties(page):
    expect(page.locator("#aim-field")).to_be_visible()
    assert page.is_checked("input[name='aim'][value='scotties']")
    expect(page.locator("#aim-hint")).to_contain_text("five times")


def test_aiming_for_places_visits_more_of_them_and_collects_fewer(page):
    """The whole point of the option: four Scotties at one site are worth no
    more than one at another, so the walk spreads out instead of hoovering up
    the dense stops."""
    set_budget(page, 20)
    plan(page)
    by_scotties = (int(stat(page, "scotties")), int(stat(page, "stops")))

    choose_aim(page, "places")
    plan(page)
    by_places = (int(stat(page, "scotties")), int(stat(page, "stops")))

    assert by_places[1] > by_scotties[1], f"aiming at places visited no more: {by_places} vs {by_scotties}"
    assert by_places[0] < by_scotties[0], f"aiming at places cost no Scotties: {by_places} vs {by_scotties}"


def test_the_headline_count_is_scotties_even_when_aiming_for_places(page):
    """The optimiser returns the prize it maximised, which in this mode is a
    weighted place count. Leaking that into the summary would bill a walk as
    "8039 Scotties"."""
    choose_aim(page, "places")
    set_budget(page, 8)
    plan(page)

    listed = page.locator("#itinerary .step-scotties li").count()
    assert listed == int(stat(page, "scotties")), (
        f"summary says {stat(page, 'scotties')}, itinerary lists {listed}"
    )
    assert int(stat(page, "scotties")) <= 91


def test_the_status_names_the_places_when_that_is_the_aim(page):
    """Asking for the most places and being told only a Scottie count gives no
    sign the choice did anything."""
    set_budget(page, 8)
    plan(page)
    assert "place" not in page.inner_text("#status")

    choose_aim(page, "places")
    plan(page)
    status = page.inner_text("#status")
    assert f"at {stat(page, 'stops')} places" in status, status
    assert "Scotties" in status


def test_a_place_with_nothing_left_is_not_worth_visiting(page, trail_data):
    """A stop counts once, but only while something is still standing there."""
    richest = max(range(len(trail_data["stops"])), key=lambda i: trail_data["stops"][i]["count"])
    stop = trail_data["stops"][richest]
    page.evaluate(
        """(ids) => localStorage.setItem('glasgow-scotties.collected', JSON.stringify(ids))""",
        stop["scotties"],
    )
    page.reload()
    page.wait_for_selector("body[data-ready='true']")

    choose_aim(page, "places")
    set_budget(page, 8)
    plan(page)
    listed = [re.sub(r" \(\d+ of \d+\)$", "", n) for n in
              page.locator("#itinerary .step-name").all_inner_texts()]
    assert stop["name"] not in listed, f"routed to {stop['name']} with nothing left there"


def test_the_aim_does_not_apply_to_finishing_the_trail(page):
    """Visiting every remaining stop leaves no trade-off to express."""
    expect(page.locator("#aim-field")).to_be_visible()
    page.check("input[name='limit'][value='complete']")
    expect(page.locator("#aim-field")).to_be_hidden()
    page.check("input[name='limit'][value='distance']")
    expect(page.locator("#aim-field")).to_be_visible()


def test_changing_the_aim_marks_the_route_out_of_date(page):
    set_budget(page, 6)
    plan(page)
    expect(page.locator("#stale-notice")).to_be_hidden()
    choose_aim(page, "places")
    expect(page.locator("#stale-notice")).to_be_visible()


def test_an_aim_permalink_round_trips(page, server):
    page.goto(f"{server}/index.html#lat=55.86420&lon=-4.25180&km=8.0&aim=places&shape=loop")
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=15000)
    assert page.is_checked("input[name='aim'][value='places']")
    expect(page.locator("#aim-hint")).to_contain_text("street corner")


# ---------------------------------------------------------------- escaping
#
# Two of the three strings the page builds by interpolation carry text from
# outside it: the start label, which is whatever the `from` permalink parameter
# or the geocoder said, and the stop names, which come from a scrape. Leaflet
# assigns a string popup straight to innerHTML, and the itinerary steps are
# innerHTML too, so both have to go through escapeHtml.

XSS_PROBE = '<img src=x onerror="window.__xss = (window.__xss || 0) + 1">'


def xss_fired(page) -> int:
    return page.evaluate("() => window.__xss || 0")


def test_a_crafted_permalink_cannot_inject_markup_into_the_start_popup(page, server):
    """The app teaches people to share permalinks, so `from` is attacker-reachable
    with one link. It was the only popup string that skipped escapeHtml."""
    from urllib.parse import quote

    page.goto(
        f"{server}/index.html#lat=55.86090&lon=-4.25040&km=5.0&shape=loop"
        f"&from={quote(XSS_PROBE)}"
    )
    page.wait_for_selector("body[data-ready='true']")
    expect(page.locator("#summary")).to_be_visible(timeout=15000)

    page.click("#map .pin.start")
    expect(page.locator(".leaflet-popup-content")).to_be_visible()

    assert page.locator(".leaflet-popup-content img").count() == 0, "payload parsed as markup"
    assert xss_fired(page) == 0, "injected handler ran"
    # Shown, but as the text it is.
    expect(page.locator(".leaflet-popup-content")).to_contain_text("<img")


def test_a_stop_name_carrying_markup_is_shown_as_text(page, trail_data):
    """Stop names come from a scraped third-party site, so the renderer treats
    them as untrusted. The map popup already escaped them; the itinerary did not."""
    poisoned = json.loads(json.dumps(trail_data))
    for stop in poisoned["stops"]:
        stop["name"] = f"{XSS_PROBE}{stop['name']}"

    page.route(
        "**/data/trail.json",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(poisoned)
        ),
    )
    page.reload()
    page.wait_for_selector("body[data-ready='true']")

    set_budget(page, 6)
    plan(page)

    assert page.locator("#itinerary img").count() == 0, "payload parsed as markup in the itinerary"
    assert xss_fired(page) == 0, "injected handler ran"
    expect(page.locator("#itinerary .step-name").first).to_contain_text("<img")

    # The same name reaches the map popup and the "no route" suggestion.
    # Dispatched rather than clicked: fifty pins overlap at this zoom, so a real
    # click lands on whichever one is on top.
    page.locator("#map .leaflet-marker-icon:has(.pin.on-route)").first.dispatch_event("click")
    expect(page.locator(".leaflet-popup-content")).to_be_visible()
    assert page.locator(".leaflet-popup-content img").count() == 0

    set_budget(page, 0.1)
    page.click("#plan-button")
    expect(page.locator("#itinerary")).to_contain_text("No Scotties are reachable", timeout=15000)
    assert page.locator("#itinerary img").count() == 0
    assert xss_fired(page) == 0


def test_a_one_way_finish_line_escapes_the_stop_name(page, trail_data):
    """A separate innerHTML path: "You finish at X"."""
    poisoned = json.loads(json.dumps(trail_data))
    for stop in poisoned["stops"]:
        stop["name"] = f"{XSS_PROBE}{stop['name']}"

    page.route(
        "**/data/trail.json",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(poisoned)
        ),
    )
    page.reload()
    page.wait_for_selector("body[data-ready='true']")

    page.check("input[name='shape'][value='oneway']")
    set_budget(page, 6)
    plan(page)

    last = page.locator("#itinerary li").last
    expect(last).to_contain_text("You finish at")
    assert last.locator("img").count() == 0, "payload parsed as markup in the finish line"
    assert xss_fired(page) == 0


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
