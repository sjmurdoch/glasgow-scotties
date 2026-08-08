// Route optimisation for the Scottie trail.
//
// This is an orienteering problem: every stop carries a prize (the number of
// Scotties standing there), each leg costs a walking distance, and we want the
// most Scotties reachable without exceeding a distance budget. It is NP-hard,
// so we use a randomised greedy construction (GRASP) followed by local search,
// repeated from several starting points and keeping the best result.
//
// Fifty stops is small enough that a few hundred restarts finish in well under
// a second, which in practice lands on or very near the true optimum.

// Sentinels for the two virtual endpoints of a route.
export const START = -1;
export const END = -2;

// Deterministic RNG so a given set of inputs always yields the same route --
// it keeps tests meaningful and stops the answer flickering between clicks.
function makeRandom(seed) {
  let state = seed >>> 0 || 1;
  return function random() {
    state ^= state << 13;
    state ^= state >>> 17;
    state ^= state << 5;
    state >>>= 0;
    return state / 4294967296;
  };
}

// A distance lookup that understands the virtual start and end nodes.
function makeDistance({ matrix, startToStop, stopToStart, roundTrip }) {
  return function distance(from, to) {
    if (from === START) return to === END ? 0 : startToStop[to];
    if (to === END) return roundTrip ? stopToStart[from] : 0;
    return matrix[from][to];
  };
}

function travelDistance(sequence, distance) {
  let total = 0;
  let previous = START;
  for (const stop of sequence) {
    total += distance(previous, stop);
    previous = stop;
  }
  return total + distance(previous, END);
}

// What a route spends against the budget. Visiting a stop can cost more than
// the walk to it -- when the budget is a time limit, every stop also consumes
// however long the user lingers there. Charging that per stop is what keeps
// the optimiser honest: otherwise it packs in stops that cannot be afforded.
function routeCost(sequence, distance, stopCost) {
  return travelDistance(sequence, distance) + stopCost * sequence.length;
}

function routePrize(sequence, prizes) {
  let total = 0;
  for (const stop of sequence) total += prizes[stop];
  return total;
}

// Prefer more Scotties; break ties by the shorter walk.
function isBetter(candidate, incumbent) {
  if (!incumbent) return true;
  if (candidate.scotties !== incumbent.scotties) {
    return candidate.scotties > incumbent.scotties;
  }
  return candidate.distance < incumbent.distance - 1e-6;
}

// Greedily insert whichever stop gives the best Scotties-per-extra-metre,
// choosing at random among the top few so that restarts explore differently.
function construct({
  sequence,
  used,
  candidates,
  prizes,
  distance,
  budget,
  stopCost,
  random,
  greediness,
}) {
  let length = routeCost(sequence, distance, stopCost);

  for (;;) {
    const options = [];

    for (const stop of candidates) {
      if (used.has(stop)) continue;
      for (let position = 0; position <= sequence.length; position += 1) {
        const before = position === 0 ? START : sequence[position - 1];
        const after = position === sequence.length ? END : sequence[position];
        const delta =
          distance(before, stop) + distance(stop, after) - distance(before, after) + stopCost;
        if (length + delta > budget) continue;
        // A stop sharing a snapped point with its neighbour costs nothing to
        // add, so floor the denominator rather than dividing by zero.
        options.push({ stop, position, delta, score: prizes[stop] / Math.max(delta, 1) });
      }
    }

    if (options.length === 0) return { sequence, length };

    options.sort((a, b) => b.score - a.score);
    const shortlist = Math.max(1, Math.ceil(options.length * greediness));
    const chosen = options[Math.floor(random() * shortlist)];

    sequence.splice(chosen.position, 0, chosen.stop);
    used.add(chosen.stop);
    length += chosen.delta;
  }
}

// Shorten the walk without dropping any stop, freeing budget for more.
// The matrix is asymmetric, so a reversed segment has to be re-measured
// rather than compared edge by edge. Reordering never changes how many stops
// are visited, so the per-stop cost stays constant throughout.
function improve(sequence, distance, stopCost) {
  let length = routeCost(sequence, distance, stopCost);
  if (sequence.length < 3) return { sequence, length };

  let improved = true;
  while (improved) {
    improved = false;

    // 2-opt: reverse a segment.
    for (let i = 0; i < sequence.length - 1 && !improved; i += 1) {
      for (let j = i + 1; j < sequence.length && !improved; j += 1) {
        const candidate = sequence.slice();
        const segment = candidate.slice(i, j + 1);
        segment.reverse();
        candidate.splice(i, segment.length, ...segment);
        const candidateLength = routeCost(candidate, distance, stopCost);
        if (candidateLength < length - 1e-6) {
          sequence = candidate;
          length = candidateLength;
          improved = true;
        }
      }
    }

    // Or-opt: relocate a run of one to three stops elsewhere in the route.
    for (let size = 1; size <= 3 && !improved; size += 1) {
      for (let i = 0; i + size <= sequence.length && !improved; i += 1) {
        const remainder = sequence.slice();
        const segment = remainder.splice(i, size);
        for (let position = 0; position <= remainder.length && !improved; position += 1) {
          if (position === i) continue;
          const candidate = remainder.slice();
          candidate.splice(position, 0, ...segment);
          const candidateLength = routeCost(candidate, distance, stopCost);
          if (candidateLength < length - 1e-6) {
            sequence = candidate;
            length = candidateLength;
            improved = true;
          }
        }
      }
    }
  }

  return { sequence, length };
}

/**
 * Plan the best route we can find within the budget.
 *
 * Costs are in metres. A time limit is expressed in the same currency by the
 * caller: multiply the available minutes by the walking pace to get `budget`,
 * and the minutes spent at each stop by that same pace to get `stopCost`.
 *
 * @param {object} options
 * @param {number[][]} options.matrix     Stop-to-stop walking distances, metres.
 * @param {number[]} options.prizes       Scotties collectable at each stop.
 * @param {number[]} options.startToStop  Distance from the user's start to each stop.
 * @param {number[]} options.stopToStart  Distance from each stop back to the start.
 * @param {number} options.budget         Maximum total cost, metres.
 * @param {number} [options.stopCost]     Cost charged for each stop visited, metres.
 * @param {boolean} [options.roundTrip]   Whether the walk must return to the start.
 * @param {number[]} [options.skip]       Stop indices to leave out entirely.
 * @param {number} [options.restarts]     Maximum randomised attempts to make.
 * @param {number} [options.timeLimitMs]  Stop restarting once this long has passed.
 * @param {number} [options.seed]         RNG seed, for reproducibility.
 * @returns {{stops: number[], scotties: number, distance: number, cost: number}}
 *          `distance` is walking only; `cost` also includes the per-stop charge.
 */
export function planRoute(options) {
  const {
    matrix,
    prizes,
    startToStop,
    stopToStart,
    budget,
    stopCost = 0,
    roundTrip = true,
    skip = [],
    restarts = 200,
    timeLimitMs = 800,
    seed = 20260804,
  } = options;

  const distance = makeDistance({ matrix, startToStop, stopToStart, roundTrip });
  const random = makeRandom(seed);
  const excluded = new Set(skip);

  // Drop stops with nothing to collect, and those that cannot be reached and
  // left within the budget even on their own.
  const candidates = [];
  for (let stop = 0; stop < prizes.length; stop += 1) {
    if (excluded.has(stop) || prizes[stop] <= 0) continue;
    if (distance(START, stop) + distance(stop, END) + stopCost <= budget) candidates.push(stop);
  }

  let best = { stops: [], scotties: 0, distance: 0, cost: 0 };
  if (candidates.length === 0) return best;

  // Long routes make each restart costly, so cap the total search time. The
  // first, purely greedy attempt always runs, so there is always an answer.
  const deadline = Date.now() + timeLimitMs;

  for (let attempt = 0; attempt < restarts; attempt += 1) {
    if (attempt > 0 && Date.now() > deadline) break;
    // The first attempt is purely greedy; later ones widen the shortlist so
    // the search escapes the greedy route's blind spots.
    const greediness = attempt === 0 ? 0 : Math.min(0.5, 0.05 + (attempt % 10) * 0.05);

    let { sequence } = construct({
      sequence: [],
      used: new Set(),
      candidates,
      prizes,
      distance,
      budget,
      stopCost,
      random,
      greediness,
    });

    // Tighten the route, then spend whatever budget that freed up.
    let length;
    for (;;) {
      ({ sequence, length } = improve(sequence, distance, stopCost));
      const before = sequence.length;
      ({ sequence, length } = construct({
        sequence,
        used: new Set(sequence),
        candidates,
        prizes,
        distance,
        budget,
        stopCost,
        random,
        greediness,
      }));
      if (sequence.length === before) break;
    }

    const candidateResult = {
      stops: sequence,
      scotties: routePrize(sequence, prizes),
      distance: length - stopCost * sequence.length,
      cost: length,
    };
    if (isBetter(candidateResult, best)) best = candidateResult;
  }

  return best;
}

/**
 * Plan the shortest walk that visits every stop with something left on it.
 *
 * A different question from `planRoute`, and a different problem: there is no
 * budget to spend and no prize to choose between, only a tour to shorten. It
 * exists because the collector out to finish the trail cannot ask "how much
 * walking is left?" through a control that only caps them at N kilometres --
 * the answer is around 90 km from the city centre, well past any cap they
 * would think to type.
 *
 * Nearest-neighbour from several starting stops, each tightened by the same
 * 2-opt/or-opt search `planRoute` uses. Fifty stops is small; the work is over
 * in a few tens of milliseconds.
 *
 * @param {object} options
 * @param {number[][]} options.matrix     Stop-to-stop walking distances, metres.
 * @param {number[]} options.prizes       Scotties collectable at each stop.
 * @param {number[]} options.startToStop  Distance from the user's start to each stop.
 * @param {number[]} options.stopToStart  Distance from each stop back to the start.
 * @param {boolean} [options.roundTrip]   Whether the walk must return to the start.
 * @param {number[]} [options.skip]       Stop indices to leave out entirely.
 * @param {number} [options.timeLimitMs]  Stop trying further openings after this long.
 * @returns {{stops: number[], scotties: number, distance: number, cost: number}}
 */
export function planCompleteRoute(options) {
  const {
    matrix,
    prizes,
    startToStop,
    stopToStart,
    roundTrip = true,
    skip = [],
    timeLimitMs = 1500,
  } = options;

  const distance = makeDistance({ matrix, startToStop, stopToStart, roundTrip });
  const excluded = new Set(skip);

  const candidates = [];
  for (let stop = 0; stop < prizes.length; stop += 1) {
    if (!excluded.has(stop) && prizes[stop] > 0) candidates.push(stop);
  }
  if (candidates.length === 0) return { stops: [], scotties: 0, distance: 0, cost: 0 };

  // Nearest-neighbour, but seeded from each stop in turn as well as from the
  // start point: the greedy walk out of the start can commit early to a bad
  // first leg, and a different opening often unpicks it.
  const openings = [null, ...candidates];
  let best = null;
  // The opening seeded from the start point always runs, so a slow device gets
  // a complete tour rather than none.
  const deadline = Date.now() + timeLimitMs;

  for (const opening of openings) {
    if (best && Date.now() > deadline) break;
    const remaining = new Set(candidates);
    const sequence = [];
    if (opening !== null) {
      sequence.push(opening);
      remaining.delete(opening);
    }

    while (remaining.size) {
      const from = sequence.length ? sequence[sequence.length - 1] : START;
      let nearest = null;
      for (const stop of remaining) {
        const leg = distance(from, stop);
        if (nearest === null || leg < nearest.leg) nearest = { stop, leg };
      }
      sequence.push(nearest.stop);
      remaining.delete(nearest.stop);
    }

    const tightened = improve(sequence, distance, 0);
    if (!best || tightened.length < best.length - 1e-6) best = tightened;
  }

  return {
    stops: best.sequence,
    scotties: routePrize(best.sequence, prizes),
    distance: best.length,
    cost: best.length,
  };
}

/**
 * Recompute a route's totals, used to verify a plan independently of the
 * search that produced it.
 */
export function measureRoute(sequence, options) {
  const { matrix, prizes, startToStop, stopToStart, roundTrip = true, stopCost = 0 } = options;
  const distance = makeDistance({ matrix, startToStop, stopToStart, roundTrip });
  return {
    distance: travelDistance(sequence, distance),
    cost: routeCost(sequence, distance, stopCost),
    scotties: routePrize(sequence, prizes),
  };
}
