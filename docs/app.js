// Scottie Route Planner -- ties the trail data, the map, and the optimiser together.

import { planRoute, planCompleteRoute } from './route.js';

const OSRM = 'https://router.project-osrm.org';
const NOMINATIM = 'https://nominatim.openstreetmap.org/search';
const STORAGE_KEY = 'glasgow-scotties.collected';

// Measured median ratio of real walking distance to straight-line distance
// across the trail, used only when OSRM cannot be reached.
const DETOUR_FACTOR = 1.45;

const DEFAULT_START = { lat: 55.8609, lon: -4.2504, label: 'George Square, Glasgow' };

const $ = (id) => document.getElementById(id);

const state = {
  trail: null,
  start: { ...DEFAULT_START },
  collected: new Set(),
  picking: false,
  ignoreHashChange: false,
  result: null,
  legs: null,
  // One Leaflet marker per stop, kept and updated rather than rebuilt, so
  // ticking a Scottie off inside an open popup does not close it.
  markers: [],
  clearArmedUntil: 0,
};

const map = L.map('map', { scrollWheelZoom: true });
const stopLayer = L.layerGroup().addTo(map);
const routeLayer = L.layerGroup().addTo(map);
let startMarker = null;

L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
}).addTo(map);
map.setView([55.8642, -4.2518], 12);

// ---------------------------------------------------------------- utilities

function haversine(a, b) {
  const radius = 6371000;
  const toRad = (deg) => (deg * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLon = toRad(b.lon - a.lon);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * radius * Math.asin(Math.sqrt(h));
}

function formatDistance(metres) {
  return metres < 1000 ? `${Math.round(metres)} m` : `${(metres / 1000).toFixed(1)} km`;
}

function countScotties(total) {
  return `${total} Scottie${total === 1 ? '' : 's'}`;
}

/** Sculpture names come from a scrape, and end up inside attributes. */
function escapeHtml(text) {
  return String(text).replace(
    /[&<>"']/g,
    (character) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character],
  );
}

function formatDuration(minutes) {
  const total = Math.round(minutes);
  const hours = Math.floor(total / 60);
  return hours ? `${hours}h ${total % 60}m` : `${total}m`;
}

/**
 * The same duration for prose. `formatDuration` renders seventeen minutes as
 * "17m", which in a sentence that also carries a distance ("comes to 5.3 km —
 * about 17m over your limit") reads as seventeen metres. Wherever a duration
 * shares a sentence with a distance, spell the unit out.
 */
function formatDurationWords(minutes) {
  const total = Math.round(minutes);
  const hours = Math.floor(total / 60);
  const rest = total % 60;
  if (!hours) return `${total} min`;
  return rest ? `${hours} hr ${rest} min` : `${hours} hr`;
}

/**
 * Flag a displayed route as out of date. Changing the distance, the start
 * point, or which Scotties are collected does not re-plan on its own, so
 * without this the panel would keep presenting a stale answer as current.
 */
function markStale() {
  if (!state.result) return;
  $('stale-notice').hidden = false;
  document.querySelector('.results').classList.add('stale');
}

function clearStale() {
  $('stale-notice').hidden = true;
  document.querySelector('.results').classList.remove('stale');
}

function setStatus(message, isError = false) {
  const element = $('status');
  element.textContent = message;
  element.classList.toggle('error', isError);
}

// ------------------------------------------------------------- trail data

async function loadTrail() {
  const response = await fetch('data/trail.json');
  if (!response.ok) throw new Error(`Could not load trail data (${response.status})`);
  state.trail = await response.json();

  // Sculptures do get moved, so say how old this copy of the data is.
  const generated = state.trail.generated?.slice(0, 10);
  if (generated) $('data-date').textContent = `checked ${generated}`;

  state.trail.byId = new Map(state.trail.scotties.map((s) => [s.id, s]));
  for (const stop of state.trail.stops) {
    stop.latlng = [stop.lat, stop.lon];
  }
}

/** Scotties still to collect at each stop. */
function currentPrizes() {
  return state.trail.stops.map(
    (stop) => stop.scotties.filter((id) => !state.collected.has(id)).length,
  );
}

// ------------------------------------------------------------- persistence

function loadCollected() {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
    if (Array.isArray(stored)) state.collected = new Set(stored);
  } catch {
    state.collected = new Set();
  }
}

function saveCollected() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...state.collected]));
  } catch {
    // A full or blocked local store only costs us the memory of past finds.
  }
}

// -------------------------------------------------------------- distances

/**
 * Walking distances between the start point and every stop.
 *
 * Stop-to-stop distances are precomputed and shipped with the site, but the
 * start point is wherever the user happens to be, so this one row and column
 * has to be looked up live. If the router is unreachable we fall back to
 * straight-line distance inflated by the trail's median detour factor, which
 * is rough but keeps the planner usable offline.
 */
async function startDistances() {
  const stops = state.trail.stops;
  const coords = [state.start, ...stops].map((p) => `${p.lon},${p.lat}`).join(';');
  const url = `${OSRM}/table/v1/foot/${coords}?annotations=distance`;

  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`router returned ${response.status}`);
    const payload = await response.json();
    if (payload.code !== 'Ok') throw new Error(payload.code);

    const outbound = payload.distances[0].slice(1);
    const inbound = payload.distances.slice(1).map((row) => row[0]);
    if (outbound.some((d) => d === null) || inbound.some((d) => d === null)) {
      throw new Error('router could not reach every stop');
    }
    return { outbound, inbound, estimated: false };
  } catch (error) {
    const straight = stops.map((stop) => haversine(state.start, stop) * DETOUR_FACTOR);
    return { outbound: straight, inbound: straight.slice(), estimated: true, error };
  }
}

/** Real street geometry for the planned route, for drawing on the map. */
async function routeGeometry(points) {
  const coords = points.map((p) => `${p.lon},${p.lat}`).join(';');
  const url = `${OSRM}/route/v1/foot/${coords}?overview=full&geometries=geojson`;
  try {
    const response = await fetch(url);
    if (!response.ok) return null;
    const payload = await response.json();
    if (payload.code !== 'Ok' || !payload.routes?.length) return null;
    return {
      line: payload.routes[0].geometry.coordinates.map(([lon, lat]) => [lat, lon]),
      distance: payload.routes[0].distance,
      // One entry per hop between the points asked for, so the itinerary can
      // report the same walk the headline totals.
      legs: (payload.routes[0].legs || []).map((leg) => leg.distance),
    };
  } catch {
    return null;
  }
}

// ------------------------------------------------------------------ inputs

const MIN_KM = 0.1;
const MAX_KM = 60;

// Clamped the same way the label is, so what the planner uses and what the
// user is told can never drift apart.
function readBudgetKm() {
  return Math.min(MAX_KM, Math.max(MIN_KM, Number($('distance-exact').value) || 0));
}

function setBudgetKm(km, source) {
  const clamped = Math.min(MAX_KM, Math.max(MIN_KM, km));
  if (source !== 'range') $('distance').value = Math.min(30, Math.max(0.5, clamped));
  if (source !== 'number') $('distance-exact').value = clamped.toFixed(1);
  $('distance-output').textContent = `${clamped.toFixed(1)} km`;
}

function isRoundTrip() {
  return document.querySelector('input[name="shape"]:checked').value === 'loop';
}

function aimMode() {
  return document.querySelector('input[name="aim"]:checked').value;
}

/**
 * What one more place is worth against one more Scottie.
 *
 * Set so that visiting an extra place always beats collecting extra Scotties,
 * however many: no route can hold more than the 91 on the whole trail, which is
 * comfortably under the weight, so the ordering is strictly lexicographic --
 * places first, Scotties only as the tie-break between routes reaching the same
 * number of places. Without that tie-break the search would happily take a
 * corner holding one over a library holding five for the same walk.
 */
const PLACE_WEIGHT = 1000;

/**
 * The prize the optimiser is told to maximise.
 *
 * Seven Scotties stand at Buchanan Galleries and one on a street corner, so
 * counting sculptures sends every route to the same few dense stops. Counting
 * places instead spreads a walk across the city. This is the only thing that
 * changes between the two aims -- `planRoute` is handed different numbers and
 * is otherwise untouched.
 */
function planPrizes() {
  const remaining = currentPrizes();
  if (aimMode() !== 'places') return remaining;
  return remaining.map((count) => (count > 0 ? PLACE_WEIGHT + count : 0));
}

function updateAimHint() {
  $('aim-hint').textContent =
    aimMode() === 'places'
      ? 'Every stop counts the same, however many Scotties stand there — a library ' +
        'holding five is worth no more than one on a street corner. More of the city, ' +
        'usually fewer Scotties.'
      : 'A stop holding five Scotties is worth five times one holding a single Scottie.';
}

function limitMode() {
  return document.querySelector('input[name="limit"]:checked').value;
}

/**
 * Who the walk is for, as a pace and a time at each stop.
 *
 * A user knows they are taking a class of twenty-eight nine-year-olds out. They
 * do not know that this is 2.5 km/h, and they will not go looking for a control
 * called "walking pace" to say so. Left on the adult defaults, a three-hour
 * window planned a ten-stop, 10.9 km march; answering this question turns the
 * same window into three stops and 6 km, which is a walk a class can do.
 *
 * Rough figures, not measurements: they are starting points, and both numbers
 * stay editable underneath.
 */
const PARTY_PRESETS = {
  adults: {
    pace: 4.5,
    dwell: 3,
    hint: 'About 4.5 km/h, with 3 minutes at each sculpture.',
  },
  children: {
    pace: 3.5,
    dwell: 5,
    hint: 'A gentler 3.5 km/h, with 5 minutes at each sculpture.',
  },
  group: {
    pace: 2.5,
    dwell: 10,
    hint:
      '2.5 km/h and 10 minutes at each sculpture, allowing for crossings, ' +
      'head counts and everyone getting a proper look. Fewer stops, closer together.',
  },
};

function partyChoice() {
  return document.querySelector('input[name="party"]:checked')?.value || null;
}

/** Apply a preset to the pace and dwell controls the estimate is built from. */
function applyParty(value) {
  const preset = PARTY_PRESETS[value];
  if (!preset) return;
  $('pace').value = String(preset.pace);
  $('dwell').value = String(preset.dwell);
  updatePartyHint();
  updateTimeOutputs();
}

/**
 * Keep the presets honest about the numbers actually in force. Editing the pace
 * by hand, or arriving on a permalink carrying someone else's, must not leave a
 * preset selected that no longer describes the walk.
 */
function syncPartyToValues() {
  const pace = readPace();
  const dwell = readDwell();
  const match = Object.entries(PARTY_PRESETS).find(
    ([, preset]) => preset.pace === pace && preset.dwell === dwell,
  );
  for (const radio of document.querySelectorAll('input[name="aim"]')) {
    radio.addEventListener('change', () => {
      updateAimHint();
      markStale();
    });
  }
  for (const radio of document.querySelectorAll('input[name="party"]')) {
    radio.checked = Boolean(match) && radio.value === match[0];
  }
  updatePartyHint();
}

function updatePartyHint() {
  const preset = PARTY_PRESETS[partyChoice()];
  $('party-hint').textContent = preset
    ? preset.hint
    : `Your own settings: ${readPace()} km/h, ${readDwell()} min at each sculpture.`;
}

function readPace() {
  return Math.min(8, Math.max(1, Number($('pace').value) || 4.5));
}

function readDwell() {
  return Math.min(30, Math.max(0, Number($('dwell').value) || 0));
}

function readTimeMinutes() {
  const hours = Math.max(0, Number($('time-hours').value) || 0);
  const minutes = Math.max(0, Number($('time-minutes').value) || 0);
  return Math.min(24 * 60, Math.max(1, hours * 60 + minutes));
}

/**
 * The budget to plan against, always in metres.
 *
 * A time limit becomes a distance by way of the walking pace, and the minutes
 * spent at each stop become a per-stop charge in the same currency. That way
 * the optimiser trades off "one more stop" against "further to walk" correctly
 * -- which matters, because how much lingering time a route needs depends on
 * how many stops it ends up choosing.
 */
function planBudget() {
  // Finishing the trail is not a budget at all -- the walk is however long it
  // has to be -- so nothing can overrun and nothing gets flagged as over.
  if (limitMode() === 'complete') return { budget: Infinity, stopCost: 0 };
  if (limitMode() === 'distance') {
    return { budget: readBudgetKm() * 1000, stopCost: 0 };
  }
  const metresPerMinute = (readPace() * 1000) / 60;
  return {
    budget: readTimeMinutes() * metresPerMinute,
    stopCost: readDwell() * metresPerMinute,
  };
}

/**
 * The haul, phrased as what the user asked to maximise. Choosing "the most
 * different places" and being told only a Scottie count gives no sign the
 * choice did anything.
 */
function describeHaul() {
  const scotties = countScotties(state.result.scotties);
  if (aimMode() !== 'places' || limitMode() === 'complete') return scotties;
  const places = state.result.stops.length;
  return `${scotties} at ${places} place${places === 1 ? '' : 's'}`;
}

/** Express a cost the way the user asked for it: as distance, or as time. */
function describeCost(metres) {
  if (limitMode() === 'time') return formatDurationWords(metres / ((readPace() * 1000) / 60));
  return formatDistance(metres);
}

function updateTimeOutputs() {
  const minutes = readTimeMinutes();
  $('time-output').textContent = formatDuration(minutes);
  const km = (minutes * readPace()) / 60;
  $('time-budget-hint').textContent =
    `Up to about ${km.toFixed(1)} km of walking, less ${readDwell()} min at each stop you visit.`;
}

function applyLimitMode() {
  const mode = limitMode();
  $('distance-field').hidden = mode !== 'distance';
  $('time-field').hidden = mode !== 'time';
  $('complete-field').hidden = mode !== 'complete';
  // Finishing the trail visits every remaining stop, so there is no trade-off
  // between places and Scotties left to express.
  $('aim-field').hidden = mode === 'complete';
  // The pace drives the answer in time mode, so stop hiding it away.
  if (mode === 'time') $('pace-details').open = true;
  updateTimeOutputs();
}

function setStart(lat, lon, label) {
  state.start = { lat, lon, label: label || `${lat.toFixed(5)}, ${lon.toFixed(5)}` };
  $('start-label').textContent = `Start point: ${state.start.label}`;

  const position = [lat, lon];
  if (startMarker) {
    startMarker.setLatLng(position);
  } else {
    startMarker = L.marker(position, {
      icon: L.divIcon({
        className: '',
        html: '<div class="pin start" title="Start">▲</div>',
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      }),
      zIndexOffset: 1000,
      title: 'Your starting point',
      alt: 'Your starting point',
    }).addTo(map);
    startMarker.getElement()?.setAttribute('aria-label', 'Your starting point');
  }
  // The label is whatever the `from` permalink parameter said, or whatever the
  // geocoder returned, and Leaflet assigns a string popup straight to innerHTML.
  startMarker.bindPopup(`<h3>Start</h3>${escapeHtml(state.start.label)}`);
  markStale();
}

// --------------------------------------------------------------- progress

/** Scotties the route on screen would still add, given what is ticked off. */
function plannedGain() {
  if (!state.result) return 0;
  let total = 0;
  for (const index of state.result.stops) {
    total += state.trail.stops[index].scotties.filter((id) => !state.collected.has(id)).length;
  }
  return total;
}

/**
 * The campaign readout: how much of the trail is done.
 *
 * This tool exists to finish a trail of 91, but every number it used to show
 * was about one walk, and the only running total sat at the foot of the
 * checklist below the map -- off-screen on arrival at every width. The bar
 * carries a second, hatched segment for the walk currently planned, so a route
 * reads as a bite out of the 91 rather than an unrelated score.
 */
function updateProgress() {
  const total = state.trail.scotties.length;
  const done = state.collected.size;
  const planned = Math.min(plannedGain(), total - done);

  $('progress-done').style.width = `${(done / total) * 100}%`;
  $('progress-plan').style.width = `${(planned / total) * 100}%`;

  const count = done === total ? `All ${total} collected` : `${done} of ${total} collected`;
  let note;
  if (done === total) note = 'the trail is complete';
  else if (planned) note = `this walk would take you to ${done + planned} of ${total}`;
  else note = `${total - done} still to find`;

  $('progress-count').textContent = count;
  $('progress-note').textContent = note;
  $('trail-progress').setAttribute('aria-label', `${count} — ${note}`);
  document.querySelector('.progress-panel').classList.toggle('complete', done === total);
}

/**
 * Record a find, from wherever the user happened to be looking when they made
 * it -- the itinerary, a map popup, or the checklist. All three views have to
 * agree afterwards, and the progress bar has to move, or the action gives no
 * sign it worked.
 */
function setCollected(id, collected) {
  if (collected === state.collected.has(id)) return;
  if (collected) state.collected.add(id);
  else state.collected.delete(id);
  saveCollected();

  const box = state.checklistBoxes?.get(id);
  if (box) box.checked = collected;
  refreshItinerarySteps();
  updateCollectedCount();
  updateProgress();
  drawStops();
  markStale();
}

// ------------------------------------------------------------------ render

/** How one stop should look on the map right now, pin and popup alike. */
function stopPresentation(index) {
  const stop = state.trail.stops[index];
  const remaining = stop.scotties.filter((id) => !state.collected.has(id)).length;
  const order = state.result ? state.result.stops.indexOf(index) : -1;
  const classes = ['pin'];
  if (order >= 0) classes.push('on-route');
  const badge = order >= 0 ? order + 1 : remaining || '✓';

  const names = stop.scotties
    .map((id) => {
      const scottie = state.trail.byId.get(id);
      const done = state.collected.has(id);
      const name = escapeHtml(scottie.name);
      const box = `pin-${escapeHtml(id)}`;
      return (
        `<li class="popup-scottie${done ? ' found' : ''}">` +
        `<input type="checkbox" id="${box}" data-scottie="${escapeHtml(id)}"${
          done ? ' checked' : ''
        }><label for="${box}">${name}</label>` +
        `<a href="${escapeHtml(scottie.url)}" target="_blank" rel="noopener"` +
        ` aria-label="Read about ${name}">↗</a></li>`
      );
    })
    .join('');

  return {
    html: `<div class="${classes.join(' ')}">${badge}</div>`,
    label: `${stop.name}: ${
      order >= 0 ? `stop ${order + 1} on your route, ` : ''
    }${remaining} of ${stop.count} still to collect`,
    popup:
      `<h3>${escapeHtml(stop.name)}</h3>${remaining} of ${stop.count} still to collect` +
      `<ul class="popup-scotties">${names}</ul>` +
      `<p class="popup-hint">Tick each one off as you find it.</p>`,
  };
}

/**
 * Markers are created once and updated in place. Rebuilding the layer would
 * close whatever popup is open -- including the one the user is standing in
 * the street ticking their way down.
 */
function drawStops() {
  state.trail.stops.forEach((stop, index) => {
    const view = stopPresentation(index);
    const icon = L.divIcon({
      className: '',
      html: view.html,
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    });

    let marker = state.markers[index];
    if (marker) {
      marker.setIcon(icon);
      marker.setPopupContent(view.popup);
    } else {
      marker = L.marker(stop.latlng, { icon }).bindPopup(view.popup).addTo(stopLayer);
      state.markers[index] = marker;
    }

    // Leaflet makes every marker a tab stop. Without this a keyboard or
    // screen reader user meets fifty pins announced only as bare numbers.
    const element = marker.getElement();
    if (element) {
      element.setAttribute('aria-label', view.label);
      element.setAttribute('role', 'button');
    }
  });
}

async function drawRoute() {
  routeLayer.clearLayers();
  if (!state.result || state.result.stops.length === 0) return;

  const points = [state.start, ...state.result.stops.map((i) => state.trail.stops[i])];
  if (isRoundTrip()) points.push(state.start);

  const routed = await routeGeometry(points);
  const latlngs = routed ? routed.line : points.map((p) => [p.lat, p.lon]);

  L.polyline(latlngs, {
    color: '#2b6c4f',
    weight: 5,
    opacity: 0.75,
    dashArray: routed ? null : '7 7',
  }).addTo(routeLayer);

  map.fitBounds(L.latLngBounds(latlngs).pad(0.12));

  // The plan is costed from the precomputed matrix, but the line just drawn is
  // OSRM's actual through-route and runs a few percent longer, because each
  // matrix entry snaps its two ends independently while a real walk has to
  // join up. Show the measured figure rather than let the map and the number
  // disagree.
  if (routed && state.result) {
    reportMeasuredDistance(routed.distance, routed.legs);
  }
}

/**
 * Replace every planned figure on screen with the measured one. Rewriting the
 * headline but leaving the legs as the matrix costed them left the two
 * disagreeing in the same panel — a walk billed as 432 m whose steps read
 * 47 m and 47 m — so the legs move together with the total or not at all.
 */
function reportMeasuredDistance(metres, legs) {
  const planned = state.result.distance;
  state.result.measured = metres;
  $('stat-distance').textContent = formatDistance(metres);

  const spans = $('itinerary').querySelectorAll('.leg-distance');
  if (legs && legs.length === spans.length) {
    state.legs = legs.slice();
    legs.forEach((leg, index) => {
      spans[index].textContent = formatDistance(leg);
    });
  }

  const minutes = (metres / 1000 / readPace()) * 60 + readDwell() * state.result.stops.length;
  $('stat-time').textContent = formatDuration(minutes);

  const { budget, stopCost } = planBudget();
  const overspend = metres + stopCost * state.result.stops.length - budget;
  showOverLimit(overspend > 0 ? overspend : null);

  if (limitMode() === 'complete') {
    setStatus(completeStatus(metres, minutes));
  } else if (overspend > 0) {
    const over =
      limitMode() === 'time'
        ? formatDurationWords(overspend / ((readPace() * 1000) / 60))
        : formatDistance(overspend);
    setStatus(
      `Found ${describeHaul()}. Measured against the streets the ` +
        `walk comes to ${formatDistance(metres)} — about ${over} over your limit.`,
      true,
    );
  } else if (Math.abs(metres - planned) > planned * 0.02) {
    // How far the streets diverge from the plan varies with the route; on a
    // short there-and-back it can be several times over, so say by how much
    // rather than call any of it "slight".
    const percent = Math.round((Math.abs(metres - planned) / planned) * 100);
    setStatus(
      `Found ${describeHaul()} in ${formatDistance(metres)} — about ` +
        `${percent}% ${metres > planned ? 'further' : 'less'} than the ` +
        `${formatDistance(planned)} the plan allowed, now the route is measured street by street.`,
    );
  }
}

/**
 * How a finish-the-trail plan reads. There is no budget in this mode, so the
 * usual "N% further than the plan allowed" is the wrong sentence entirely --
 * nothing allowed anything, and the number the user wants is simply how much
 * walking is left in the whole trail.
 */
function completeStatus(metres, minutes) {
  return (
    `Every one of the ${countScotties(state.result.scotties)} you still need, in ` +
    `${formatDistance(metres)} — about ${formatDurationWords(minutes)} on the move. ` +
    `Walk as much of it as you like and tick off what you find; plan again and what ` +
    `is left will still be here.`
  );
}

/**
 * The overrun used to be announced only in the status line under the button,
 * a panel away from the estimate it contradicts. Mark the figure itself too.
 */
function showOverLimit(overspend) {
  const byTime = limitMode() === 'time';
  const stat = (byTime ? $('stat-time') : $('stat-distance')).closest('.stat');
  const notice = $('limit-notice');

  for (const other of document.querySelectorAll('.stat.over')) other.classList.remove('over');
  if (overspend === null) {
    notice.hidden = true;
    return;
  }

  stat.classList.add('over');
  const over = byTime
    ? formatDurationWords(overspend / ((readPace() * 1000) / 60))
    : formatDistance(overspend);
  const limit = byTime
    ? formatDurationWords(readTimeMinutes())
    : `${readBudgetKm().toFixed(1)} km`;
  notice.textContent =
    `That is about ${over} over the ${limit} you asked for. Drop the last stop, ` +
    `or allow ${byTime ? 'more time' : 'a longer walk'}.`;
  notice.hidden = false;
}

/**
 * The shortest trip that would collect anything at all, so a failed plan can
 * say how much further the user would need to walk. For a loop that means
 * there and back again.
 */
function nearestStopDistance() {
  if (!state.outbound) return null;
  const prizes = currentPrizes();
  const roundTrip = isRoundTrip();
  const { stopCost } = planBudget();

  let best = null;
  state.trail.stops.forEach((stop, index) => {
    if (prizes[index] <= 0) return;
    const distance = state.outbound[index] + (roundTrip ? state.inbound[index] : 0) + stopCost;
    if (!best || distance < best.distance) best = { distance, name: stop.name };
  });
  return best;
}

function renderItinerary(estimated) {
  const list = $('itinerary');
  list.innerHTML = '';
  clearStale();
  $('no-route-yet').hidden = true;
  $('access-notice').hidden = true;
  // The planner never overspends; only the measured route can, so every fresh
  // render starts clear and drawRoute puts the flag back if it is still true.
  showOverLimit(null);
  updateProgress();

  if (!state.result || state.result.stops.length === 0) {
    // Having found every Scottie is a finished trail, not a failed search.
    const left = currentPrizes().reduce((total, prize) => total + prize, 0);
    if (left === 0) {
      const all = state.trail.scotties.length;
      list.innerHTML = `<li class="empty">You have collected all ${all} Scotties. The trail is complete — well done.</li>`;
      $('summary').hidden = true;
      $('result-actions').hidden = true;
      setStatus(`All ${all} Scotties collected. Nothing left to plan.`);
      return;
    }

    const byTime = limitMode() === 'time';
    const nearest = nearestStopDistance();
    const suggestion = nearest
      ? ` The shortest trip from here would take about ${describeCost(nearest.distance)}, to ${escapeHtml(nearest.name)}.`
      : '';
    const limit = byTime
      ? formatDurationWords(readTimeMinutes())
      : `${readBudgetKm().toFixed(1)} km`;
    list.innerHTML = `<li class="empty">No Scotties are reachable within that ${
      byTime ? 'time' : 'distance'
    }.${suggestion}</li>`;
    $('summary').hidden = true;
    $('result-actions').hidden = true;
    setStatus(
      `No route found within ${limit}. Allow ${
        byTime ? 'more time' : 'a longer walk'
      }, or start closer to the trail.`,
      true,
    );
    return;
  }

  const stops = state.result.stops;
  const minutes = (state.result.distance / 1000 / readPace()) * 60 + readDwell() * stops.length;

  $('stat-scotties').textContent = state.result.scotties;
  $('stat-distance').textContent = formatDistance(state.result.distance);
  $('stat-time').textContent = formatDuration(minutes);
  $('stat-stops').textContent = stops.length;
  $('summary').hidden = false;

  // Some streets hold sculptures at more than one point, so a name can appear
  // twice in a route. Number those so it does not read as doubling back.
  const nameTotals = new Map();
  for (const index of stops) {
    const { name } = state.trail.stops[index];
    nameTotals.set(name, (nameTotals.get(name) || 0) + 1);
  }
  const nameSeen = new Map();

  stops.forEach((stopIndex, order) => {
    const stop = state.trail.stops[stopIndex];
    const remaining = stop.scotties.filter((id) => !state.collected.has(id));
    const leg = state.legs ? state.legs[order] : null;

    const access =
      stop.access === 'venue' ? ' <span class="tag">check opening hours</span>' : '';

    let displayName = stop.name;
    if (nameTotals.get(stop.name) > 1) {
      const seen = (nameSeen.get(stop.name) || 0) + 1;
      nameSeen.set(stop.name, seen);
      displayName = `${stop.name} (${seen} of ${nameTotals.get(stop.name)})`;
    }

    const item = document.createElement('li');
    item.dataset.stop = String(stopIndex);
    // Each Scottie is a checkbox here, not only in the alphabetical list of 91
    // below the map. This is the view the user has open while standing in front
    // of the sculpture, so this is where recording a find has to be possible.
    const names = remaining
      .map((id) => {
        const scottie = state.trail.byId.get(id);
        const name = escapeHtml(scottie.name);
        // The name is the label, so tapping it toggles the box -- a target you
        // can hit walking, rather than an 18px square.
        const box = `step-${escapeHtml(id)}`;
        return (
          `<li><input type="checkbox" id="${box}" data-scottie="${escapeHtml(id)}">` +
          `<label for="${box}">${name}</label>` +
          `<a href="${escapeHtml(scottie.url)}" target="_blank" rel="noopener"` +
          ` aria-label="Read about ${name}">↗</a></li>`
        );
      })
      .join('');

    item.innerHTML = `
      <span class="step-number">${order + 1}</span>
      <div class="step-body">
        <div class="step-name">${escapeHtml(displayName)}</div>
        <div class="step-meta"><span class="step-progress">${remaining.length} Scottie${
          remaining.length === 1 ? '' : 's'
        }</span>${
          leg !== null
            ? ` &middot; <span class="leg-distance">${formatDistance(leg)}</span> from previous`
            : ''
        }${access}</div>
        <ul class="step-scotties">${names}</ul>${
          remaining.length > 1
            ? `<button type="button" class="collect-stop" data-stop="${stopIndex}">Collect all ${remaining.length} here</button>`
            : ''
        }
      </div>`;
    list.appendChild(item);
  });

  const item = document.createElement('li');
  if (isRoundTrip() && state.legs) {
    item.innerHTML = `
      <span class="step-number">⌂</span>
      <div class="step-body">
        <div class="step-name">Back to your start</div>
        <div class="step-meta"><span class="leg-distance">${formatDistance(
          state.legs[state.legs.length - 1],
        )}</span></div>
      </div>`;
    list.appendChild(item);
  } else if (!isRoundTrip()) {
    // Finishing anywhere means the walk simply ends, so say where that is and
    // how far it leaves the user from where they began.
    const last = stops[stops.length - 1];
    const home = state.inbound ? state.inbound[last] : null;
    // Finishing the trail takes many walks, and the next one starts where this
    // one stopped. Reading the name off the screen and retyping it into the
    // search box was the only way to say so.
    item.innerHTML = `
      <span class="step-number">⚑</span>
      <div class="step-body">
        <div class="step-name">You finish at ${escapeHtml(state.trail.stops[last].name)}</div>
        <div class="step-meta">${
          home !== null ? `${formatDistance(home)} back to your start point` : 'Walk ends here'
        }</div>
        <button type="button" class="next-walk" data-stop="${last}">Start my next walk here</button>
      </div>`;
    list.appendChild(item);
  }

  // Every sculpture is open to the public, but most sit somewhere with
  // opening hours, so say so before someone sets off at 9pm on a Sunday.
  const timed = stops.filter((i) => state.trail.stops[i].access === 'venue');
  const notice = $('access-notice');
  if (timed.length) {
    const scottiesInside = timed.reduce(
      (total, i) =>
        total + state.trail.stops[i].scotties.filter((id) => !state.collected.has(id)).length,
      0,
    );
    const several = timed.length > 1;
    notice.textContent =
      (stops.length === 1
        ? 'This stop is at a venue with opening hours'
        : `${timed.length} of these ${stops.length} stops ${several ? 'are' : 'is'} at ` +
          `${several ? 'venues' : 'a venue'} with opening hours`) +
      `, holding ${countScotties(scottiesInside)}. Check before you set off.` +
      // A library that welcomes a visitor may still want warning that
      // twenty-eight of them are coming at eleven o'clock.
      (partyChoice() === 'group' ? ' With a group, it is worth phoning ahead.' : '');
    notice.hidden = false;
  } else {
    notice.hidden = true;
  }

  $('result-actions').hidden = false;
  updateRouteOrigin();
  updateLinks();
  refreshItinerarySteps();
  updateProgress();

  if (estimated) {
    setStatus(
      `Found ${describeHaul()}. Routing service unavailable, so distances from your start point are estimated.`,
      true,
    );
  } else if (limitMode() === 'complete') {
    setStatus(
      `Every one of the ${countScotties(state.result.scotties)} you still need, in ` +
        `${formatDistance(state.result.distance)} — about ${formatDurationWords(minutes)} ` +
        `on the move. Walk as much of it as you like and tick off what you find; plan ` +
        `again and what is left will still be here.`,
    );
  } else if (limitMode() === 'time') {
    setStatus(
      `Found ${describeHaul()} in ${formatDurationWords(minutes)} of your ` +
        `${formatDurationWords(readTimeMinutes())}, walking ${formatDistance(state.result.distance)}.`,
    );
  } else {
    setStatus(`Found ${describeHaul()} in ${formatDistance(state.result.distance)}.`);
  }
}

/**
 * Bring each step of the itinerary into line with what has been ticked off.
 *
 * Deliberately not a re-render: the steps list only the Scotties still wanted,
 * so redrawing it would make each one vanish the moment it was found, which
 * is the opposite of the feedback the user is after. They stay, struck
 * through, and the step turns over to a tick when the stop is cleared out.
 */
function refreshItinerarySteps() {
  for (const item of $('itinerary').querySelectorAll('li[data-stop]')) {
    const boxes = [...item.querySelectorAll('input[data-scottie]')];
    let found = 0;
    for (const box of boxes) {
      const done = state.collected.has(box.dataset.scottie);
      box.checked = done;
      box.closest('li').classList.toggle('found', done);
      if (done) found += 1;
    }

    const total = boxes.length;
    const progress = item.querySelector('.step-progress');
    if (progress) {
      if (found === 0) progress.textContent = countScotties(total);
      else if (found === total) progress.textContent = `All ${total} collected`;
      else progress.textContent = `${found} of ${total} collected`;
    }
    item.querySelector('.step-number').classList.toggle('done', total > 0 && found === total);

    const button = item.querySelector('.collect-stop');
    if (button) {
      button.disabled = found === total;
      button.textContent = found === total ? 'All collected ✓' : `Collect all ${total} here`;
    }
  }
}

/**
 * The heading of the printed sheet.
 *
 * A walk led by several adults gets planned once and carried by all of them, so
 * the paper has to stand on its own. Everything the controls said is off the
 * page by then: which start point the route was measured from, whether it comes
 * back there, and the pace the times assume.
 */
function updateRouteOrigin() {
  const preset = PARTY_PRESETS[partyChoice()];
  const party = {
    adults: 'adults',
    children: 'young children',
    group: 'a school or youth group',
  }[partyChoice()];
  const assumed = preset
    ? ` Timed for ${party} — ${preset.pace} km/h, ${preset.dwell} min at each sculpture.`
    : ` Timed at ${readPace()} km/h, with ${readDwell()} min at each sculpture.`;

  $('route-origin').textContent =
    `From ${state.start.label}. ` +
    (isRoundTrip() ? 'Returns to the same place.' : 'Finishes at the last stop.') +
    assumed;
}

function updateLinks() {
  const stops = state.result.stops.map((i) => state.trail.stops[i]);
  const origin = `${state.start.lat},${state.start.lon}`;
  const destination = isRoundTrip()
    ? origin
    : `${stops[stops.length - 1].lat},${stops[stops.length - 1].lon}`;
  const middle = isRoundTrip() ? stops : stops.slice(0, -1);

  // Google Maps' URL API accepts at most nine intermediate waypoints.
  const waypoints = middle.slice(0, 9);
  const link = $('gmaps-link');
  link.href =
    `https://www.google.com/maps/dir/?api=1&travelmode=walking` +
    `&origin=${origin}&destination=${destination}` +
    (waypoints.length
      ? `&waypoints=${waypoints.map((s) => `${s.lat},${s.lon}`).join('|')}`
      : '');
  link.textContent =
    middle.length > 9
      ? `Open first ${waypoints.length} stops in Google Maps`
      : 'Open in Google Maps';
}

function permalink() {
  const params = new URLSearchParams({
    lat: state.start.lat.toFixed(5),
    lon: state.start.lon.toFixed(5),
    shape: isRoundTrip() ? 'loop' : 'oneway',
    pace: readPace().toFixed(1),
    dwell: String(readDwell()),
  });
  if (limitMode() === 'time') {
    params.set('mins', String(readTimeMinutes()));
  } else if (limitMode() === 'complete') {
    params.set('all', '1');
  } else {
    params.set('km', readBudgetKm().toFixed(1));
  }
  if (aimMode() === 'places') params.set('aim', 'places');
  if (state.start.label && !state.start.label.includes(',')) params.set('from', state.start.label);
  return `${location.origin}${location.pathname}#${params}`;
}

function applyPermalink() {
  const params = new URLSearchParams(location.hash.slice(1));
  const lat = Number(params.get('lat'));
  const lon = Number(params.get('lon'));
  if (Number.isFinite(lat) && Number.isFinite(lon) && (lat || lon)) {
    setStart(lat, lon, params.get('from') || undefined);
  } else {
    setStart(DEFAULT_START.lat, DEFAULT_START.lon, DEFAULT_START.label);
  }
  if (params.get('km')) setBudgetKm(Number(params.get('km')));
  if (params.get('pace')) $('pace').value = params.get('pace');
  if (params.get('dwell')) $('dwell').value = params.get('dwell');
  if (params.get('mins')) {
    const minutes = Math.max(1, Number(params.get('mins')) || 0);
    $('time-hours').value = String(Math.floor(minutes / 60));
    $('time-minutes').value = String(minutes % 60);
    document.querySelector('input[name="limit"][value="time"]').checked = true;
  }
  if (params.get('aim') === 'places') {
    document.querySelector('input[name="aim"][value="places"]').checked = true;
  }
  if (params.get('all')) {
    document.querySelector('input[name="limit"][value="complete"]').checked = true;
  }
  if (params.get('shape') === 'oneway') {
    document.querySelector('input[name="shape"][value="oneway"]').checked = true;
  }
  // The pace and dwell travel in the link already, so the preset follows from
  // them rather than needing a parameter of its own.
  syncPartyToValues();
  updateAimHint();
  applyLimitMode();
  return params.has('lat');
}

// ------------------------------------------------------------------- plan

async function plan() {
  const button = $('plan-button');
  button.disabled = true;
  setStatus('Working out the best route…');

  try {
    const { outbound, inbound, estimated } = await startDistances();
    state.outbound = outbound;
    state.inbound = inbound;
    const prizes = planPrizes();
    const { budget, stopCost } = planBudget();
    const roundTrip = isRoundTrip();

    // Yield once so the browser paints the "working" message before the
    // search takes over the main thread.
    await new Promise((resolve) => setTimeout(resolve, 0));

    const common = {
      matrix: state.trail.matrix,
      prizes,
      startToStop: outbound,
      stopToStart: inbound,
      roundTrip,
    };
    state.result =
      limitMode() === 'complete'
        ? planCompleteRoute(common)
        : planRoute({ ...common, budget, stopCost });

    // The search returns the prize it maximised, which is only a Scottie count
    // when that is what it was aiming at. Everything downstream says "found N
    // Scotties", so recount what the chosen stops actually hold.
    state.result.scotties = plannedGain();

    // Per-leg distances, recomputed from the same numbers the plan used.
    const legs = [];
    let previous = null;
    for (const stopIndex of state.result.stops) {
      legs.push(previous === null ? outbound[stopIndex] : state.trail.matrix[previous][stopIndex]);
      previous = stopIndex;
    }
    if (roundTrip && previous !== null) legs.push(inbound[previous]);
    state.legs = legs;

    renderItinerary(estimated);
    drawStops();
    await drawRoute();
  } catch (error) {
    console.error(error);
    setStatus(`Could not plan a route: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
}

// --------------------------------------------------------------- checklist

function renderChecklist() {
  const container = $('checklist');
  container.innerHTML = '';
  state.checklistBoxes = new Map();

  for (const scottie of state.trail.scotties) {
    const label = document.createElement('label');
    label.dataset.search = `${scottie.name} ${scottie.location}`.toLowerCase();
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = state.collected.has(scottie.id);
    input.addEventListener('change', () => setCollected(scottie.id, input.checked));
    label.append(input, ` ${scottie.name} `);
    const place = document.createElement('span');
    place.className = 'place';
    place.textContent = `— ${scottie.location}`;
    label.append(place);
    container.appendChild(label);
    state.checklistBoxes.set(scottie.id, input);
  }
  filterChecklist();
  updateCollectedCount();
}

/** Ninety-one names in one alphabetical list is not something you scan. */
function filterChecklist() {
  const query = $('checklist-search').value.trim().toLowerCase();
  let shown = 0;
  for (const label of $('checklist').querySelectorAll('label')) {
    const matches = !query || label.dataset.search.includes(query);
    label.hidden = !matches;
    if (matches) shown += 1;
  }
  $('checklist-empty').hidden = shown > 0;
}

function updateCollectedCount() {
  const total = state.trail.scotties.length;
  $('collected-count').textContent = `${state.collected.size} of ${total} collected`;
  disarmClear();
}

// ------------------------------------------------------------------ events

const CLEAR_ARM_MS = 6000;

function disarmClear() {
  clearTimeout(state.clearTimer);
  const button = $('clear-collected');
  button.classList.remove('armed');
  button.textContent = 'Clear all';
}

function wireEvents() {
  $('distance').addEventListener('input', (event) => {
    setBudgetKm(Number(event.target.value), 'range');
    markStale();
  });
  $('distance-exact').addEventListener('input', (event) => {
    setBudgetKm(Number(event.target.value), 'number');
    markStale();
  });
  // Once typing stops, rewrite an out-of-range figure to the value actually used.
  $('distance-exact').addEventListener('change', () => setBudgetKm(readBudgetKm()));
  // Clamp each box against its own limits only. Rewriting the neighbouring
  // box would shift it under the user as they tab between the two.
  for (const id of ['time-hours', 'time-minutes']) {
    $(id).addEventListener('change', () => {
      const field = $(id);
      const value = Math.round(Number(field.value) || 0);
      field.value = String(
        Math.min(Number(field.max), Math.max(Number(field.min), value)),
      );
      updateTimeOutputs();
    });
  }

  for (const radio of document.querySelectorAll('input[name="shape"]')) {
    radio.addEventListener('change', markStale);
  }
  for (const radio of document.querySelectorAll('input[name="limit"]')) {
    radio.addEventListener('change', () => {
      applyLimitMode();
      markStale();
    });
  }
  for (const id of ['time-hours', 'time-minutes']) {
    $(id).addEventListener('input', () => {
      updateTimeOutputs();
      markStale();
    });
  }
  for (const radio of document.querySelectorAll('input[name="party"]')) {
    radio.addEventListener('change', () => {
      applyParty(radio.value);
      markStale();
    });
  }
  for (const id of ['pace', 'dwell']) {
    $(id).addEventListener('input', () => {
      // Typing a pace is a preset the list does not offer, so stop claiming one.
      syncPartyToValues();
      updateTimeOutputs();
      markStale();
    });
  }

  $('plan-button').addEventListener('click', plan);

  // Ticking off from the itinerary and from the map popups. Both are delegated,
  // because the popup's contents are rebuilt whenever a stop changes.
  const tickHandler = (event) => {
    const box = event.target.closest('input[data-scottie]');
    if (box) setCollected(box.dataset.scottie, box.checked);
  };
  $('itinerary').addEventListener('change', tickHandler);
  $('map').addEventListener('change', tickHandler);

  $('itinerary').addEventListener('click', (event) => {
    const collectAll = event.target.closest('.collect-stop');
    if (collectAll) {
      const stop = state.trail.stops[Number(collectAll.dataset.stop)];
      for (const id of stop.scotties) setCollected(id, true);
      return;
    }

    const next = event.target.closest('.next-walk');
    if (next) {
      const stop = state.trail.stops[Number(next.dataset.stop)];
      setStart(stop.lat, stop.lon, stop.name);
      map.setView([stop.lat, stop.lon], 15);
      setStatus(`Starting point moved to ${stop.name}. Plan again for the next leg.`);
    }
  });

  $('checklist-search').addEventListener('input', filterChecklist);

  $('locate-button').addEventListener('click', () => {
    if (!navigator.geolocation) {
      setStatus('This browser cannot share your location.', true);
      return;
    }
    setStatus('Finding your location…');
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setStart(position.coords.latitude, position.coords.longitude, 'my location');
        map.setView([position.coords.latitude, position.coords.longitude], 14);
        setStatus('Location found.');
      },
      // A refused or failed lookup is a dead end unless we name the way out.
      (error) =>
        setStatus(
          `Could not get your location (${error.message}). Search for a postcode or landmark above, or choose Pick on map instead.`,
          true,
        ),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  });

  $('pick-button').addEventListener('click', (event) => {
    state.picking = !state.picking;
    event.target.setAttribute('aria-pressed', String(state.picking));
    setStatus(state.picking ? 'Click the map to set your starting point.' : '');
  });

  map.on('click', (event) => {
    if (!state.picking) return;
    setStart(event.latlng.lat, event.latlng.lng);
    state.picking = false;
    $('pick-button').setAttribute('aria-pressed', 'false');
    setStatus('Starting point set.');
  });

  const search = async () => {
    const query = $('start-search').value.trim();
    if (!query) return;
    setStatus('Searching…');
    try {
      const params = new URLSearchParams({
        q: query,
        format: 'json',
        limit: '1',
        countrycodes: 'gb',
        viewbox: '-4.75,56.05,-4.00,55.70',
      });
      const response = await fetch(`${NOMINATIM}?${params}`);
      const results = await response.json();
      if (!results.length) {
        setStatus('No match found. Try a postcode or a nearby landmark.', true);
        return;
      }
      const hit = results[0];
      setStart(Number(hit.lat), Number(hit.lon), hit.display_name.split(',').slice(0, 2).join(','));
      map.setView([Number(hit.lat), Number(hit.lon)], 14);
      setStatus('Starting point set.');
    } catch (error) {
      setStatus(`Search failed: ${error.message}`, true);
    }
  };

  $('search-button').addEventListener('click', search);
  $('start-search').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      search();
    }
  });

  // Following a link, or going back, should re-plan rather than silently
  // leaving the old route on screen.
  window.addEventListener('hashchange', () => {
    if (state.ignoreHashChange) {
      state.ignoreHashChange = false;
      return;
    }
    if (applyPermalink()) plan();
  });

  // Three other adults leading groups need the plan on paper, and Ctrl+P is not
  // an affordance anyone looks for on a page that has just answered a question.
  $('print-plan').addEventListener('click', () => window.print());

  $('copy-link').addEventListener('click', async () => {
    const url = permalink();
    const fragment = url.split('#')[1];
    if (location.hash.slice(1) !== fragment) {
      // We are only recording the current state, so do not re-plan on it.
      state.ignoreHashChange = true;
      location.hash = fragment;
    }
    try {
      await navigator.clipboard.writeText(url);
      setStatus('Link copied.');
    } catch {
      setStatus(`Link: ${url}`);
    }
  });

  // A campaign's worth of ticks, next to a search box and a scrolling list, one
  // mis-tap from gone. The button arms first; a modal dialog would block the
  // page and is no easier to hit correctly one-handed outdoors.
  $('clear-collected').addEventListener('click', () => {
    const button = $('clear-collected');
    if (state.collected.size === 0) return;

    if (!button.classList.contains('armed')) {
      button.classList.add('armed');
      button.textContent = `Clear ${state.collected.size} — tap again`;
      clearTimeout(state.clearTimer);
      state.clearTimer = setTimeout(disarmClear, CLEAR_ARM_MS);
      return;
    }

    state.collected.clear();
    saveCollected();
    renderChecklist();
    updateProgress();
    refreshItinerarySteps();
    drawStops();
    markStale();
  });
}

// -------------------------------------------------------------------- boot

async function init() {
  try {
    await loadTrail();
  } catch (error) {
    setStatus(error.message, true);
    return;
  }

  loadCollected();
  const fromLink = applyPermalink();
  setBudgetKm(readBudgetKm());
  applyLimitMode();
  renderChecklist();
  updateProgress();
  drawStops();
  wireEvents();

  map.fitBounds(L.latLngBounds(state.trail.stops.map((s) => s.latlng)).pad(0.05));
  document.body.dataset.ready = 'true';

  if (fromLink) plan();
}

init();
