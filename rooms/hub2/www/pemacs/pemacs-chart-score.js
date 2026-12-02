// rooms/hub2/www/pemacs/pemacs-chart-score.js — the pure rules of a chart box's answer: typed values, the frame in the aspect space, the score.
// parse(text, previous) reads a typed value: a leading = forces the raw value; +N% / -N% / N% scale the previous value,
// +N / -N add to it, a bare N is N; , and . read as decimal or grouping marks; null when unreadable or beyond 1e12.
// ofBase(text, base), readAs(text), format(value) ("120 000" grouped with U+202F, at most two decimals, a dash for null).
// frame(chart, aspect): pie {cx, cy, r, inner, start, turnAt(x, y)}; bars {valueAt(x, y), along(value)}; lines {xs,
// indexAt(x), valueAt(y), yOf(value)}; null for an incomplete frame. slotAt(x, y, primitives) -> {category, series}.
// answerData(chart, answer) a chart for hubChartDraw.shapes; keyShares, equalShares, shares, resample,
// resampleStrokes; score(chart, answer, options) per kind (pie 100 - sum|d|/2 and the ranks; bars the ranks, Spearman,
// the mean relative error; lines the directions per step and the mean distance); resultLine, band, unitWord.
// API window.hubChartScore (frozen): the functions above and the constants. No page elements; posts nothing; stores nothing. ES2017.

(function () {
  "use strict";

  var FLAT = 0.02, GUARD = 0.05, REACH = 0.02, BASE_MAX = 200, SECTORS_MAX = 20;
  var VALUE_MAX = 1e12, WHOLE = 9007199254740992;   // chart.py's VALUE_MAX; 2^53, from where every number is whole
  var GROUP = "\u202f", DASH = "\u2014", STRIP = /[ \t\u00a0\u202f']/g, BODY = /^[0-9][0-9.,]*$/, MARKS = /[.,]/g;

  function isNumber(v) { return typeof v === "number" && isFinite(v); }
  function round4(v) { return Math.round(v * 10000) / 10000; }
  function at(point, aspect) { return [point[0] * aspect, point[1]]; }
  function isPoint(p) { return Array.isArray(p) && p.length === 2 && isNumber(p[0]) && isNumber(p[1]); }

  function roundTo(value, decimals) {
    if (!isNumber(value)) { return null; }
    if (Math.abs(value) >= WHOLE) { return value; }
    var d = decimals || 0, sign = value < 0 ? -1 : 1, a = Math.abs(value), text = String(a), scale = Math.pow(10, d);
    if (text.indexOf("e") >= 0) { return sign * Math.round(a * scale) / scale; }
    var dot = text.indexOf(".");
    if (dot < 0) { return sign * a; }
    var whole = text.slice(0, dot), frac = text.slice(dot + 1);
    if (frac.length <= d) { return sign * a; }
    var kept = Number(whole + frac.slice(0, d)) + (frac.charAt(d) >= "5" ? 1 : 0);
    return sign * kept / scale;
  }

  // --- the typed grammar ----------------------------------------------

  function read(text) {
    if (typeof text !== "string") { return null; }
    var clean = text.replace(STRIP, ""), raw = clean.charAt(0) === "=";
    var rest = raw ? clean.slice(1) : clean, sign = "";
    if (rest && "+-\u2212".indexOf(rest.charAt(0)) >= 0) { sign = rest.charAt(0) === "+" ? "+" : "-"; rest = rest.slice(1); }
    var percent = rest.slice(-1) === "%";
    if (percent) { rest = rest.slice(0, -1); }
    if ((raw && percent) || !BODY.test(rest)) { return null; }
    var parts = rest.split(/[.,]/), marks = rest.match(MARKS) || [];
    if (parts.some(function (part) { return part === ""; })) { return null; }
    var integer = parts[0], fraction = "";
    var commas = marks.filter(function (m) { return m === ","; }).length, dots = marks.length - commas;
    var three = function (part) { return part.length !== 3; };
    if (marks.length && integer === "0") {
      if (marks.length !== 1) { return null; }
      fraction = parts[1];
    } else if (commas && dots) {
      var last = marks[marks.length - 1];
      if (marks.slice(0, -1).some(function (m) { return m === last; }) || parts.slice(1, -1).some(three)) { return null; }
      integer = parts.slice(0, -1).join(""); fraction = parts[parts.length - 1];
    } else if (commas === 1) {
      fraction = parts[1];
    } else if (commas > 1 || dots > 1) {
      if (parts.slice(1).some(three)) { return null; }
      integer = parts.join("");
    } else if (dots === 1) {
      if (parts[1].length === 3 && /[1-9]/.test(integer)) { integer = integer + parts[1]; } else { fraction = parts[1]; }
    }
    return { raw: raw, sign: sign, integer: integer, fraction: fraction, percent: percent };
  }

  function numberOf(parts) {
    var value = Number(parts.integer + (parts.fraction ? "." + parts.fraction : ""));
    return isFinite(value) ? value : null;
  }

  function parse(text, previous) {
    var parts = read(text), n = parts && numberOf(parts), value;
    if (parts === null || n === null) { return null; }
    if (parts.raw || !isNumber(previous)) { value = parts.sign === "-" ? -n : n; }
    else if (parts.percent) { value = parts.sign === "-" ? previous * (1 - n / 100) : previous * (1 + n / 100); }
    else if (parts.sign) { value = parts.sign === "+" ? previous + n : previous - n; }
    else { value = n; }
    return isFinite(value) && Math.abs(value) <= VALUE_MAX ? value : null;
  }

  function ofBase(text, base) {
    var parts = read(text);
    if (parts === null) { return null; }
    if (parts.percent) {
      var n = numberOf(parts);
      if (n === null || !isNumber(base)) { return null; }
      var value = base * (parts.sign === "-" ? -n : n) / 100;
      return isFinite(value) && Math.abs(value) <= VALUE_MAX ? value : null;
    }
    return parse(text, null);
  }

  function grouped(digits) {
    var out = [];
    while (digits.length > 3) { out.unshift(digits.slice(-3)); digits = digits.slice(0, -3); }
    out.unshift(digits);
    return out.join(GROUP);
  }

  function readAs(text) {
    var parts = read(text);
    if (parts === null || parse(text, 1) === null) { return null; }
    var out = (parts.raw ? "=" : "") + parts.sign + grouped(parts.integer.replace(/^0+(?=\d)/, ""));
    var fraction = parts.fraction.replace(/0+$/, "");
    if (fraction) { out += "." + fraction; }
    return out + (parts.percent ? " %" : "");
  }

  function format(value) {
    var rounded = roundTo(value, 2);
    if (rounded === null || Math.abs(rounded) > VALUE_MAX) { return DASH; }
    var a = Math.abs(rounded), text = String(a), dot = text.indexOf(".");
    var whole = dot < 0 ? text : text.slice(0, dot), fraction = dot < 0 ? "" : text.slice(dot + 1);
    var out = grouped(whole) + (fraction ? "." + fraction : "");
    return rounded < 0 && a > 0 ? "-" + out : out;
  }

  // --- the shares of a pie --------------------------------------

  function valuesOf(series, count) {
    var values = (series && series.values) || [], out = [];
    for (var i = 0; i < count; i += 1) { out.push(isNumber(values[i]) ? values[i] : null); }
    return out;
  }

  function totalOf(values) {
    var total = 0;
    values.forEach(function (v) { if (v !== null) { total = total + v; } });
    return total;
  }

  function keyShares(chart) {
    var count = (chart.categories || []).length, series = (chart.series || [])[0];
    var values = valuesOf(series, count).map(function (v) { return v === null || v <= 0 ? null : v; });
    var out = [], before = 0, total = totalOf(values);
    if (chart.unit !== "percent") { return values.map(function (v) { return v === null || total <= 0 ? 0 : v / total * 100; }); }
    values.forEach(function (v) {
      var share = v === null ? 0 : v;
      if (before >= 100) { share = 0; } else if (before + share > 100) { share = 100 - before; }
      out.push(share);
      before = before + share;
    });
    return out;
  }

  function shares(values) {
    var kept = (values || []).map(function (v) { return isNumber(v) ? v : null; }), total = totalOf(kept);
    if (total <= 100) { return kept; }
    return kept.map(function (v) { return v === null ? null : v * 100 / total; });
  }

  function equalShares(values, touched) {
    values = (values || []).slice(); touched = touched || [];
    var byIndex = touched.length && typeof touched[0] === "number";
    var flags = values.map(function (_, i) { return byIndex ? touched.indexOf(i) >= 0 : touched[i] === true; });
    var used = 0, free = 0;
    values.forEach(function (v, i) { if (flags[i]) { if (isNumber(v)) { used = used + v; } } else { free += 1; } });
    var left = Math.max(0, 100 - used);
    return values.map(function (v, i) { return flags[i] ? (isNumber(v) ? v : 0) : left / free; });
  }

  // --- a drawn line read at the points --------------------------------

  function resample(points, xs) {
    return xs.map(function (x) {
      var found = null;
      for (var k = 1; k < points.length; k += 1) {
        var x0 = points[k - 1][0], y0 = points[k - 1][1], x1 = points[k][0], y1 = points[k][1];
        if (Math.min(x0, x1) <= x && x <= Math.max(x0, x1)) {
          found = x1 === x0 ? y1 : y0 + (x - x0) * (y1 - y0) / (x1 - x0);
        }
      }
      if (found === null && points.length === 1 && points[0][0] === x) { found = points[0][1]; }
      return found;
    });
  }

  function resampleStrokes(strokes, area, xs) {
    var reach = REACH * area.w, runs = [];
    var mapped = (strokes || []).map(function (s) {
      return { eraser: !!s.eraser, points: (s.points || []).map(function (p) {
        return [area.l + p[0] * area.w, area.t + p[1] * area.h];
      }) };
    });
    mapped.forEach(function (stroke, k) {
      if (stroke.eraser) { return; }
      var erasers = [], run = [];
      mapped.slice(k + 1).forEach(function (later) { if (later.eraser) { erasers = erasers.concat(later.points); } });
      stroke.points.forEach(function (p) {
        var gone = erasers.some(function (e) { return Math.hypot(p[0] - e[0], p[1] - e[1]) <= reach; });
        if (gone) { if (run.length) { runs.push(run); } run = []; } else { run.push(p); }
      });
      if (run.length) { runs.push(run); }
    });
    var out = xs.map(function () { return null; });
    runs.forEach(function (run) {
      resample(run, xs).forEach(function (y, i) { if (y !== null) { out[i] = y; } });
    });
    return out;
  }

  // --- the frame and the bars' slots  -----

  function pieFrame(chart, f, aspect) {
    if (!isPoint(f.centre) || !isPoint(f.rim) || !isPoint(f.start)) { return null; }
    var c = at(f.centre, aspect), rim = at(f.rim, aspect), start = at(f.start, aspect);
    var r = Math.hypot(rim[0] - c[0], rim[1] - c[1]), theta = Math.atan2(start[1] - c[1], start[0] - c[0]);
    return { kind: "pie", cx: round4(c[0]), cy: round4(c[1]), r: round4(r),
      inner: round4(r * (Number(chart.inner) || 0)), start: round4(theta * 180 / Math.PI),
      turnAt: function (x, y) {
        var dx = x - c[0], dy = y - c[1];
        if (Math.hypot(dx, dy) > r) { return null; }
        var turn = (Math.atan2(dy, dx) - theta) / (2 * Math.PI);
        return turn - Math.floor(turn);
      } };
  }

  function barsFrame(chart, f, aspect) {
    var known = f.known && typeof f.known === "object" ? f.known : {};
    if (!isPoint(f.origin) || !isPoint(known.at) || !isNumber(known.value) || !known.value) { return null; }
    var o = at(f.origin, aspect), u = chart.orientation === "horizontal" ? [1, 0] : [0, -1], k = at(known.at, aspect);
    var along = (k[0] - o[0]) * u[0] + (k[1] - o[1]) * u[1];
    if (!along) { return null; }
    var scale = along / known.value;
    return { kind: "bars",
      valueAt: function (x, y) { return ((x - o[0]) * u[0] + (y - o[1]) * u[1]) / scale; },
      along: function (value) { return value * scale; } };
  }

  function linesFrame(chart, f, aspect) {
    var xs = f.x, ys = f.y;
    var refOk = function (ref) { return ref && typeof ref === "object" && isPoint(ref.at) && isNumber(ref.value); };
    if (!Array.isArray(xs) || xs.length !== 2 || !xs.every(isPoint) ||
        !Array.isArray(ys) || ys.length !== 2 || !ys.every(refOk)) { return null; }
    var v1 = ys[0].value, v2 = ys[1].value, y1 = ys[0].at[1], y2 = ys[1].at[1];
    if (v1 === v2 || y1 === y2) { return null; }
    var x0 = at(xs[0], aspect)[0], x1 = at(xs[1], aspect)[0], n = (chart.categories || []).length, places = [];
    for (var i = 0; i < n; i += 1) { places.push(round4(n > 1 ? x0 + (x1 - x0) * i / (n - 1) : x0)); }
    return { kind: "lines", xs: Object.freeze(places),
      indexAt: function (x) {
        var best = null;
        places.forEach(function (px, j) { if (best === null || Math.abs(px - x) < Math.abs(places[best] - x)) { best = j; } });
        return best;
      },
      valueAt: function (y) { return v1 + (y - y1) * (v2 - v1) / (y2 - y1); },
      yOf: function (value) { return y1 + (value - v1) * (y2 - y1) / (v2 - v1); } };
  }

  function frame(chart, aspect) {
    var a = Number(aspect);
    if (!chart || typeof chart !== "object" || !chart.frame || typeof chart.frame !== "object" || !a) { return null; }
    var make = { pie: pieFrame, bars: barsFrame, lines: linesFrame }[chart.kind];
    var made = make ? make(chart, chart.frame, a) : null;
    return made ? Object.freeze(made) : null;
  }

  function slotAt(x, y, primitives) {
    var found = null;
    (primitives || []).some(function (shape) {
      if (shape.type !== "bar" || !Array.isArray(shape.points) || shape.points.length < 2) { return false; }
      var a = shape.points[0], b = shape.points[1], ex = b[0] - a[0], ey = b[1] - a[1], len = ex * ex + ey * ey;
      var t = len ? ((x - a[0]) * ex + (y - a[1]) * ey) / len : -1;
      if (t < 0 || t > 1) { return false; }
      found = { category: shape.index, series: shape.series };
      return true;
    });
    return found;
  }

  function sectorName(chart, i) {
    var categories = chart.categories || [];
    return i < categories.length ? categories[i] : "Sector " + (i + 1);
  }

  function answerData(chart, answer) {
    var out = JSON.parse(JSON.stringify(chart || {})), values = (answer && answer.values) || [];
    if (out.kind === "pie") {
      var mine = shares(values[0] || []), first = (chart.series || [])[0] || {};
      out.unit = "percent"; out.unit_text = "";
      out.categories = mine.map(function (_, i) { return sectorName(chart, i); });
      out.series = [{ name: "", colour: first.colour || 1, values: mine }];
      return out;
    }
    var n = (out.categories || []).length;
    out.series = (out.series || []).map(function (s, j) {
      return { name: s.name, colour: s.colour, values: valuesOf({ values: values[j] || [] }, n) };
    });
    return out;
  }

  function unitWord(chart) {
    if (!chart) { return ""; }
    if (chart.unit === "percent") { return "%"; }
    return chart.unit === "other" ? (chart.unit_text || "") : "";
  }

  // --- the score ----------------------------------------------

  function ranksOf(values) {
    var order = values.map(function (v, i) { return i; }).sort(function (p, q) {
      var a = values[p], b = values[q];
      if ((a === null) !== (b === null)) { return a === null ? 1 : -1; }
      return (b || 0) - (a || 0) || p - q;
    });
    var ranks = [];
    order.forEach(function (i, place) { ranks[i] = place + 1; });
    return ranks;
  }

  function answerValues(answer, j, count) {
    var series = (answer && answer.values) || [];
    return valuesOf({ values: series[j] || [] }, count);
  }

  function scorePie(chart, answer) {
    var key = keyShares(chart), values = (answer && answer.values) || [], yours = shares(values[0] || []);
    var count = yours.filter(function (v) { return v !== null; }).length;
    if (count === 0) { return { kind: "pie", empty: true }; }
    var n = Math.max(key.length, yours.length), total = 0, keyN = key.slice(), yoursN = yours.slice();
    while (keyN.length < n) { keyN.push(0); } while (yoursN.length < n) { yoursN.push(null); }
    keyN.forEach(function (k, i) { total = total + Math.abs((yoursN[i] === null ? 0 : yoursN[i]) - k); });
    var share = Math.max(0, roundTo(100 - total / 2, 0)), keyRanks = ranksOf(key), yourRanks = ranksOf(yours), right = 0;
    key.forEach(function (_, i) { if (i < yours.length && yours[i] !== null && yourRanks[i] === keyRanks[i]) { right += 1; } });
    return { kind: "pie", count: count, keyCount: key.length, shares: share, ranksRight: right,
      ranksOf: { yours: yourRanks, key: keyRanks }, error: 100 - share,
      items: keyN.map(function (k, i) { return { name: sectorName(chart, i), yours: yoursN[i], key: k }; }) };
  }

  function spearman(a, b) {
    var n = a.length;
    if (n < 3) { return null; }
    var ra = ranksOf(a), rb = ranksOf(b), total = 0;
    ra.forEach(function (x, i) { total = total + (x - rb[i]) * (x - rb[i]); });
    return roundTo(1 - 6 * total / (n * (n * n - 1)), 2);
  }

  function signOf(value) { return value === 0 ? 0 : (value < 0 ? -1 : 1); }

  function scoreBars(chart, answer, ranksOnly) {
    var categories = chart.categories || [], series = chart.series || [], many = series.length > 1, bars = [];
    series.forEach(function (one, j) {
      var keys = valuesOf(one, categories.length), yours = answerValues(answer, j, categories.length);
      keys.forEach(function (k, i) {
        if (k === null) { return; }
        bars.push({ name: categories[i] + (many ? " \u00b7 " + (one.name || "") : ""), key: k, yours: yours[i] });
      });
    });
    var both = bars.filter(function (bar) { return bar.yours !== null; });
    if (!bars.length || !both.length) { return { kind: "bars", empty: true }; }
    var keyRanks = ranksOf(bars.map(function (bar) { return bar.key; }));
    var yourRanks = ranksOf(bars.map(function (bar) { return bar.yours; })), right = 0;
    bars.forEach(function (bar, i) { if (bar.yours !== null && keyRanks[i] === yourRanks[i]) { right += 1; } });
    var rho = spearman(both.map(function (b) { return b.key; }), both.map(function (b) { return b.yours; }));
    var error = null, signs = null, largest = 0, total = 0;
    bars.forEach(function (bar) { largest = Math.max(largest, Math.abs(bar.key)); });
    if (!ranksOnly && largest > 0) {             // a key of zeros: no divisor
      both.forEach(function (b) { total = total + Math.abs(b.yours - b.key) / Math.max(Math.abs(b.key), GUARD * largest) * 100; });
      error = roundTo(total / both.length, 0);
    }
    if (chart.signed) { signs = both.filter(function (b) { return signOf(b.yours) === signOf(b.key); }).length; }
    return { kind: "bars", set: both.length, count: bars.length, ranksRight: right,
      ranksOf: { yours: yourRanks, key: keyRanks }, rho: rho, error: error, signsRight: signs,
      items: bars.map(function (bar) { return { name: bar.name, yours: bar.yours, key: bar.key }; }) };
  }

  function direction(change, span) { return Math.abs(change) <= FLAT * span ? "flat" : (change > 0 ? "up" : "down"); }

  function scoreLines(chart, answer) {
    var categories = chart.categories || [], n = categories.length, items = [];
    var steps = 0, right = 0, drawn = 0, points = 0, weighted = 0, weights = 0;
    (chart.series || []).forEach(function (one, j) {
      var keys = valuesOf(one, n), yours = answerValues(answer, j, n);
      var setKeys = keys.filter(function (k) { return k !== null; }), span = 0, i;
      points += setKeys.length;
      drawn += yours.filter(function (a) { return a !== null; }).length;
      var top = setKeys.length ? Math.max.apply(null, setKeys) : 0;
      span = setKeys.length ? top - Math.min.apply(null, setKeys) : 0;
      if (setKeys.length && span === 0) { span = Math.max(Math.abs(top), 1); }
      var ownSteps = 0, ownRight = 0, total = 0, both = [], error = null;
      for (i = 0; i + 1 < n; i += 1) {
        if (keys[i] === null || keys[i + 1] === null || yours[i] === null || yours[i + 1] === null) { continue; }
        ownSteps += 1;
        if (direction(yours[i + 1] - yours[i], span) === direction(keys[i + 1] - keys[i], span)) { ownRight += 1; }
        total = total + (Math.abs(yours[i] - keys[i]) + Math.abs(yours[i + 1] - keys[i + 1])) / 2 / span * 100;
      }
      for (i = 0; i < n; i += 1) { if (yours[i] !== null && keys[i] !== null) { both.push([yours[i], keys[i]]); } }
      if (!ownSteps) { both.forEach(function (pair) { total = total + Math.abs(pair[0] - pair[1]) / span * 100; }); }
      if (ownSteps || both.length) { error = total / (ownSteps || both.length); }
      if (error !== null) { weighted = weighted + error * Math.max(ownSteps, 1); weights += Math.max(ownSteps, 1); }
      steps += ownSteps; right += ownRight;
      items.push({ name: one.name || "", directions: ownRight, steps: ownSteps, error: roundTo(error, 0),
        points: categories.map(function (name, k) { return { name: name, yours: yours[k], key: keys[k] }; }) });
    });
    if (drawn === 0) { return { kind: "lines", empty: true }; }
    return { kind: "lines", steps: steps, directionsRight: right,
      error: weights ? roundTo(weighted / weights, 0) : null, drawn: drawn, points: points, items: items };
  }

  function score(chart, answer, options) {
    var kind = chart && chart.kind;
    if (kind === "pie") { return scorePie(chart, answer); }
    if (kind === "bars") { return scoreBars(chart, answer, !!(options && options.ranksOnly)); }
    if (kind === "lines") { return scoreLines(chart, answer); }
    return { kind: kind, empty: true };
  }

  function has(value) { return value !== null && value !== undefined; }
  function whole(value) { return has(value) ? String(Math.trunc(value)) : DASH; }

  function resultLine(r) {
    if (!r || r.empty) { return ""; }
    var head, line;
    if (r.kind === "pie") {
      head = r.count === r.keyCount ? "" : r.count + " sectors, the key has " + r.keyCount + "; ";
      return head + "Ranks: " + r.ranksRight + " of " + r.keyCount + " right; shares " + whole(r.shares) + " of 100.";
    }
    if (r.kind === "bars") {
      head = r.set === r.count ? "" : r.set + " of " + r.count + " bars set; ";
      line = "Ranks: " + r.ranksRight + " of " + r.count + " right" + (has(r.error) ? "; sizes within " + whole(r.error) + " % on average" : "");
      return head + line + (has(r.signsRight) ? "; signs " + r.signsRight + " of " + r.set + " right" : "") + ".";
    }
    head = r.drawn >= r.points ? "" : "Drawn: " + r.drawn + " of " + r.points + " points; ";
    line = "Directions: " + r.directionsRight + " of " + r.steps + " right";
    return head + line + (has(r.error) ? "; the lines within " + whole(r.error) + " % on average" : "") + ".";
  }

  function band(result) {
    if (!result || result.empty) { return "far"; }
    var error = isNumber(result.error) ? result.error : null;
    if (error === null && result.count) { error = (result.count - result.ranksRight) * 100 / result.count; }
    if (error === null) { return "far"; }
    return error <= 5 ? "5" : (error <= 10 ? "10" : (error <= 20 ? "20" : "far"));
  }

  window.hubChartScore = Object.freeze({
    FLAT: FLAT, GUARD: GUARD, REACH: REACH, BASE_MAX: BASE_MAX, SECTORS_MAX: SECTORS_MAX,
    parse: parse, ofBase: ofBase, readAs: readAs, format: format, frame: frame, slotAt: slotAt,
    answerData: answerData, keyShares: keyShares, equalShares: equalShares, shares: shares,
    resample: resample, resampleStrokes: resampleStrokes, score: score, resultLine: resultLine,
    band: band, unitWord: unitWord
  });
})();
