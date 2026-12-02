// rooms/hub2/www/pemacs/pemacs-textlines.js — the text engine of the page: pdf.js text items grouped into lines, words, paragraphs; cursor moves over that model.
// Input items: {str, x, y, w, h, size} in PDF points, y up (getTextContent read by the caller); the caller's objects are kept as they are.
// Rules: a small item (<= SMALL of the median size) attaches to the body line it overlaps by ATTACH of its size, else the
// baseline within ATTACH_REACH, else it is an orphan; a gap past GAP is a space (ATTACH_GAP beside an attached item);
// a gap past `segment` sizes cuts a row into segments; moves go by row and pass entries flagged `skip`; `furniture`
// names lines repeated at one y on FURNITURE_PAGES models.
// API window.hubTextLines (frozen): lines(items, options) -> [{y, h, size, column, row, segment, top, bottom, orphan,
// items, attached}] (options.split, options.segment, options.attach); words(entry) -> [{text, items, from, to}];
// paragraphs(entries) -> [{from, to}]; page(data) -> {width, height, lines, paragraphs}; move(model, position, step);
// runs(model, a, b) -> [{line, from, to}]; furniture(models) -> [[entry index]]; median(numbers); the constants.
// Reads nothing; posts nothing; no page elements. ES2017.

(function () {
  "use strict";

  var BASELINE = 0.3;        // items whose baselines differ by at most this share of the taller height are one line
  var GAP = 0.15;            // a horizontal gap past this share of the entry's size is a space between two items
  var PITCH = 1.5;           // a pitch past this share of the page's median pitch starts a paragraph
  var INDENT = 1.2;          // a left edge this many median sizes right of the paragraph's left edge starts one
  var SMALL = 0.8;           // an item at most this share of the page's median size is small (a super- or subscript)
  var ATTACH = 0.5;          // a small item attaches to a body line overlapping it by this share of its own size
  var ATTACH_REACH = 1.0;    // else to the nearest baseline within this many of the line's size (a deep index)
  var ATTACH_GAP = 0.5;      // the gap on an attached item's nearer side is a space only past this share of the size
  var SEGMENT = 3;           // a gap past this many sizes cuts a row into segments (a far label); 0 never cuts
  var FURNITURE_PAGES = 3;   // a line at one place on this many models is furniture (a running head, a page number)
  var FURNITURE_Y = 0.01;    // one place: the same digit-masked text within this share of the page's height
  var SPACE = /\s/;

  // --- small helpers ------------------------------------------------------

  function text(value) { return String(value == null ? "" : value); }
  function blank(item) { return !item || text(item.str).trim() === ""; }
  function heightOf(item) { return item.h || item.size || 1; }
  function sizeOf(item) { return item.size || item.h || 1; }
  function byNumber(a, b) { return a - b; }
  function reading(a, b) { return b.y - a.y || a.x - b.x; }
  function byX(a, b) { return a.x - b.x; }
  // The median of a list of numbers; 0 for an empty list.
  function median(numbers) {
    var sorted = (numbers || []).slice().sort(byNumber), n = sorted.length, m = Math.floor(n / 2);
    return !n ? 0 : (n % 2 ? sorted[m] : (sorted[m - 1] + sorted[m]) / 2);
  }
  function leftOf(entry) { return entry.items.length ? entry.items[0].x : 0; }
  function rightOf(entry) { var last = entry.items[entry.items.length - 1]; return last ? last.x + (last.w || 0) : 0; }
  // The gap before the item at k, from the largest right edge of the items 0..k-1 (a wide superscript over a narrow
  // subscript at one x: the letter after them is measured from the wide one, so the prescripts join it).
  function gapAt(items, k) {
    var right = -Infinity, j;
    for (j = 0; j < k; j += 1) { right = Math.max(right, items[j].x + (items[j].w || 0)); }
    return items[k].x - right;
  }
  // The left x of a word: its first item's x, moved along the item for a word that starts inside it.
  function wordX(entry, word) {
    var item = entry.items[word.items[0]], length = text(item.str).length;
    return word.from === 0 || !length ? item.x : item.x + (item.w || 0) * word.from / length;
  }
  // An entry the moves and the runs may land on: it has words and the caller did not flag it.
  function usable(entry) { return !!entry && !!entry.words && entry.words.length > 0 && entry.skip !== true; }

  // --- the lines (the baseline rule, the attached items, the orphans) -----------------

  // The baseline rule: the items top to bottom, then left to right; an item joins the current line when its baseline
  // lies within BASELINE × the taller height of the line's; the line's height grows to the taller item. A line here
  // is {y, h, size, column, items, attached (the attached objects until `entry` indexes them), orphan}.
  function group(list, column, orphan) {
    var current = null, out = [];
    list.slice().sort(reading).forEach(function (item) {
      var h = heightOf(item);
      if (!current || Math.abs(current.y - item.y) > BASELINE * Math.max(h, current.h)) {
        current = { y: item.y, h: h, size: 0, column: column, items: [], attached: [], orphan: orphan };
        out.push(current);
      }
      current.items.push(item);
      current.h = Math.max(current.h, h);
    });
    out.forEach(function (line) { line.size = median(line.items.map(sizeOf)); });
    return out;
  }
  // The body line a small item attaches to: the one nearest by baseline whose extent [y, y + h] overlaps the item's
  // [y, y + size] by at least ATTACH × the item's size; else the nearest baseline when it lies within ATTACH_REACH ×
  // that line's size; else null (the item is an orphan).
  function home(body, item) {
    var size = sizeOf(item), best = null, near = null;
    body.forEach(function (line) {
      var overlap = Math.min(line.y + line.h, item.y + size) - Math.max(line.y, item.y), d = Math.abs(line.y - item.y);
      if (overlap >= ATTACH * size && (!best || d < best.d)) { best = { line: line, d: d }; }
      if (!near || d < near.d) { near = { line: line, d: d }; }
    });
    if (best) { return best.line; }
    return near && near.d <= ATTACH_REACH * near.line.size ? near.line : null;
  }
  // One entry over a run of a line's items (left to right): `attached` re-indexed, `size` the median of the body
  // items' sizes (else of every item), `top` the highest edge (an attached item's by its size), `bottom` the lowest y.
  function entry(line, items) {
    var attached = [], body = [], top = -Infinity, bottom = Infinity;
    items.forEach(function (item, k) {
      var on = line.attached.indexOf(item) >= 0;
      if (on) { attached.push(k); } else { body.push(item); }
      top = Math.max(top, item.y + (on ? sizeOf(item) : heightOf(item)));
      bottom = Math.min(bottom, item.y);
    });
    return { y: line.y, h: line.h, size: median((body.length ? body : items).map(sizeOf)), column: line.column, row: 0,
      segment: 0, top: top, bottom: bottom, orphan: line.orphan, items: items, attached: attached };
  }
  // The segments of a line: its items left to right, cut where the gap passes `segment` × the line's size.
  function segments(line, segment) {
    var items = line.items.sort(byX), out = [], start = 0, k;
    for (k = 1; k <= items.length; k += 1) {
      if (k === items.length || (segment > 0 && gapAt(items, k) > segment * line.size)) {
        out.push(entry(line, items.slice(start, k)));
        start = k;
      }
    }
    return out;
  }
  // Items with a blank `str` are left out; `options.split` (an x) puts items left of it in column 0, the rest in
  // column 1, column 0 first. Within a column the body items (not small, or every item with `options.attach` false)
  // are grouped by the baseline rule; every small item, top to bottom, attaches through `home` or joins the column's
  // orphans, which are grouped among themselves. The lines of a column come top to bottom (orphans in their place),
  // each cut into segments; `row` counts the lines across the page, `segment` the pieces within a row.
  function lines(items, options) {
    var given = options || {}, row = 0, out = [];
    var split = typeof given.split === "number" && isFinite(given.split) ? given.split : null;
    var segment = typeof given.segment === "number" && isFinite(given.segment) && given.segment >= 0 ? given.segment : SEGMENT;
    var kept = (items || []).filter(function (item) { return !blank(item); });
    var attach = given.attach !== false, limit = SMALL * median(kept.map(sizeOf));
    function small(item) { return attach && sizeOf(item) <= limit; }
    [0, 1].slice(0, split === null ? 1 : 2).forEach(function (column) {
      var mine = kept.filter(function (item) { return split === null || (item.x < split) === (column === 0); });
      var body = group(mine.filter(function (item) { return !small(item); }), column, false), orphans = [];
      mine.filter(small).sort(reading).forEach(function (item) {
        var line = home(body, item);
        if (line) { line.items.push(item); line.attached.push(item); } else { orphans.push(item); }
      });
      body.concat(group(orphans, column, true)).sort(function (a, b) { return b.y - a.y; }).forEach(function (line) {
        segments(line, segment).forEach(function (piece, k) {
          piece.row = row;
          piece.segment = k;
          out.push(piece);
        });
        row += 1;
      });
    });
    return out;
  }

  // --- the words ---------------------------------------------------------------------

  // The entry's items read left to right; a space is inserted where the gap between two items passes GAP × the
  // entry's size, or ATTACH_GAP × the size when that gap is the nearer side of an attached item (the gap to the item
  // before it against the gap to the item after it; a tie, or no item after, is the side before); the text is split
  // on white space (also inside an item); each word keeps the indexes (into the entry's items) of the items it spans,
  // `from` the character offset in its first item, `to` the exclusive offset in its last. A hyphen at a line's end
  // stays part of its word.
  function words(line) {
    var items = line.items, tight = [], out = [], current = null;
    (line.attached || []).forEach(function (k) {
      var before = k > 0 ? gapAt(items, k) : Infinity, after = k + 1 < items.length ? gapAt(items, k + 1) : Infinity;
      tight[after < before ? k + 1 : k] = true;
    });
    items.forEach(function (item, k) {
      var str = text(item.str), limit = tight[k] ? ATTACH_GAP * line.size : GAP * line.size, j, ch;
      if (k && gapAt(items, k) > limit) { current = null; }
      for (j = 0; j < str.length; j += 1) {
        ch = str.charAt(j);
        if (SPACE.test(ch)) { current = null; continue; }
        if (!current) {
          current = { text: "", items: [k], from: j, to: j + 1 };
          out.push(current);
        } else if (current.items[current.items.length - 1] !== k) {
          current.items.push(k);
        }
        current.text += ch;
        current.to = j + 1;
      }
    });
    return out;
  }

  // --- the paragraphs ----------------------------------------------------------------

  // Over entry indexes, `to` exclusive, read over the first segment of each row (a later segment never contributes a
  // pitch and never starts a paragraph). A new paragraph starts at a row whose column differs from the row before,
  // whose pitch from the row before passes PITCH × the page's median pitch (the median over consecutive rows of one
  // column), or whose left edge lies more than INDENT × the median size right of the paragraph's left edge so far
  // (the minimum left edge of its rows). The first row always starts one.
  function paragraphs(list) {
    var all = list || [], heads = [], pitches = [], out = [], start = 0, left, pitch, size, j, i, p, cut;
    all.forEach(function (one, k) { if (!(one.segment > 0)) { heads.push(k); } });
    if (!heads.length) { return out; }
    for (j = 1; j < heads.length; j += 1) {
      i = heads[j]; p = heads[j - 1];
      if (all[i].column === all[p].column) { pitches.push(all[p].y - all[i].y); }
    }
    pitch = median(pitches);
    size = median(heads.map(function (k) { return all[k].size; }));
    left = leftOf(all[heads[0]]);
    for (j = 1; j < heads.length; j += 1) {
      i = heads[j]; p = heads[j - 1];
      cut = all[i].column !== all[p].column ||
        (pitches.length > 0 && all[p].y - all[i].y > PITCH * pitch) ||
        leftOf(all[i]) - left > INDENT * size;
      if (cut) {
        out.push({ from: start, to: i });
        start = i;
        left = leftOf(all[i]);
      } else {
        left = Math.min(left, leftOf(all[i]));
      }
    }
    out.push({ from: start, to: all.length });
    return out;
  }

  // --- the page ---------------------------------------------------------------------------

  // `data` is one page, {width, height, items} (items as in `lines` above); `data.split` (an x) may name two columns and
  // `data.segment` the cut in sizes. Each entry gains its `words`; a page without text gives `lines: []` and
  // `paragraphs: []`.
  function page(data) {
    var given = data || {}, found = lines(given.items || [], { split: given.split, segment: given.segment });
    found.forEach(function (one) { one.words = words(one); });
    return { width: given.width, height: given.height, lines: found, paragraphs: paragraphs(found) };
  }

  // --- the cursor's moves -----------------------------------------------------------

  function at(model, line, word, goal) {
    var found = model.lines[line];
    return { line: line, word: word, goal: typeof goal === "number" ? goal : wordX(found, found.words[word]) };
  }
  // The position on the row's usable entries whose word's left x is nearest `goal`; null for a row without one.
  function nearestOnRow(model, row, goal) {
    var best = null, distance = Infinity;
    model.lines.forEach(function (one, l) {
      if (one.row !== row || !usable(one)) { return; }
      one.words.forEach(function (word, k) {
        var d = Math.abs(wordX(one, word) - goal);
        if (d < distance) { distance = d; best = { line: l, word: k, goal: goal }; }
      });
    });
    return best;
  }
  // The nearest row in the direction (1 down, -1 up) of `row` that holds a usable entry; null without one.
  function nextRow(model, row, direction) {
    var best = null;
    model.lines.forEach(function (one) {
      if (!usable(one) || (direction > 0 ? one.row <= row : one.row >= row)) { return; }
      if (best === null || (direction > 0 ? one.row < best : one.row > best)) { best = one.row; }
    });
    return best;
  }
  // The index of the first usable entry at or after `from` and before `to` (exclusive), stepping by `direction`.
  function firstUsable(model, from, to, direction) {
    var k;
    for (k = from; direction > 0 ? k < to : k > to; k += direction) {
      if (usable(model.lines[k])) { return k; }
    }
    return -1;
  }
  // The index of the paragraph that holds the entry.
  function paragraphOf(model, line) {
    var k;
    for (k = 0; k < model.paragraphs.length; k += 1) {
      if (line >= model.paragraphs[k].from && line < model.paragraphs[k].to) { return k; }
    }
    return -1;
  }
  // The first usable entry of the first paragraph at or after index k (stepping by `direction`), as [paragraph, entry].
  function paragraphStart(model, k, direction) {
    var found;
    for (; k >= 0 && k < model.paragraphs.length; k += direction) {
      found = firstUsable(model, model.paragraphs[k].from, model.paragraphs[k].to, 1);
      if (found >= 0) { return found; }
    }
    return -1;
  }
  // The position after one step, or null past the model's ends (the caller moves to another page). A position is
  // {line, word, goal}; the goal (the word's left x) is kept across rows by next-line and previous-line, which take
  // the word nearest it over the row's usable entries, and set to the new word's x by every other step. `forward`
  // and `back` cross the segments of a row, then the rows; a paragraph step lands on the first usable entry.
  function move(model, position, step) {
    var all = model && model.lines ? model.lines : [], l = position ? position.line : -1, w = position ? position.word : -1;
    var line = all[l], goal, n, k, first;
    if (!line || !line.words[w]) { return null; }
    goal = position && typeof position.goal === "number" ? position.goal : wordX(line, line.words[w]);
    switch (step) {
    case "next-line":
    case "previous-line":
      n = nextRow(model, line.row, step === "next-line" ? 1 : -1);
      return n === null ? null : nearestOnRow(model, n, goal);
    case "forward":
      if (w + 1 < line.words.length) { return at(model, l, w + 1); }
      n = firstUsable(model, l + 1, all.length, 1);
      return n >= 0 ? at(model, n, 0) : null;
    case "back":
      if (w > 0) { return at(model, l, w - 1); }
      n = firstUsable(model, l - 1, -1, -1);
      return n >= 0 ? at(model, n, all[n].words.length - 1) : null;
    case "start":
      return at(model, l, 0);
    case "end":
      return at(model, l, line.words.length - 1);
    case "paragraph-next":
      k = paragraphOf(model, l);
      n = k >= 0 ? paragraphStart(model, k + 1, 1) : -1;
      return n >= 0 ? at(model, n, 0) : null;
    case "paragraph-previous":
      k = paragraphOf(model, l);
      if (k < 0) { return null; }
      first = firstUsable(model, model.paragraphs[k].from, model.paragraphs[k].to, 1);
      if (first >= 0 && (l !== first || w !== 0)) { return at(model, first, 0); }
      n = paragraphStart(model, k - 1, -1);
      return n >= 0 ? at(model, n, 0) : null;
    default:
      return null;
    }
  }

  // --- the runs ----------------------------------------------------------------------

  // The word runs from the earlier of two positions to the later (by entry, then word), one per entry, `to` the
  // inclusive index of the run's last word: the two end entries whole (from a's word, to b's); an entry sharing its
  // row with an end entry is never taken (an end row gives only its end segment); of the rows strictly between only
  // usable entries whose x range overlaps the union of the end entries' x ranges (the column the ends span).
  function runs(model, a, b) {
    var first = a, last = b, out = [], l, one, head, tail, spanL, spanR;
    if (b.line < a.line || (b.line === a.line && b.word < a.word)) { first = b; last = a; }
    head = model.lines[first.line]; tail = model.lines[last.line];
    if (!head || !tail) { return out; }
    spanL = Math.min(leftOf(head), leftOf(tail)); spanR = Math.max(rightOf(head), rightOf(tail));
    for (l = first.line; l <= last.line; l += 1) {
      one = model.lines[l];
      if (!one || !one.words.length) { continue; }
      if (l === first.line || l === last.line) {
        out.push({ line: l, from: l === first.line ? first.word : 0, to: l === last.line ? last.word : one.words.length - 1 });
      } else if (one.row !== head.row && one.row !== tail.row && usable(one) && leftOf(one) < spanR && rightOf(one) > spanL) {
        out.push({ line: l, from: 0, to: one.words.length - 1 });
      }
    }
    return out;
  }

  // --- the furniture -----------------------------------------------------------------

  // `models` are page models [{height, lines}]; the answer lists, per model, the indexes of the entries that stand at
  // one place on at least FURNITURE_PAGES distinct models: an entry's key is its words' texts joined with one space,
  // every digit masked as "#"; two entries of one key share a place when their y lie within FURNITURE_Y × the page's
  // height (a chain from the place's first y, the models' entries sorted by y). Under FURNITURE_PAGES models every
  // list is empty; an entry without words is never furniture. Pure: nothing is written on the entries.
  function furniture(models) {
    var list = models || [], out = list.map(function () { return []; }), keyed = new Map();
    if (list.length < FURNITURE_PAGES) { return out; }
    list.forEach(function (model, m) {
      var height = model && model.height > 0 ? model.height : 0;
      (model && model.lines ? model.lines : []).forEach(function (one, e) {
        if (!one.words || !one.words.length) { return; }
        var key = one.words.map(function (word) { return word.text; }).join(" ").replace(/\d/g, "#");
        if (!keyed.has(key)) { keyed.set(key, []); }
        keyed.get(key).push({ m: m, e: e, y: one.y, h: height });
      });
    });
    keyed.forEach(function (members) {
      var places = [], place = null;
      members.sort(function (a, b) { return a.y - b.y; }).forEach(function (member) {
        if (!place || member.y - place[0].y > FURNITURE_Y * place[0].h) { place = []; places.push(place); }
        place.push(member);
      });
      places.forEach(function (found) {
        var pages = new Set(found.map(function (member) { return member.m; }));
        if (pages.size >= FURNITURE_PAGES) { found.forEach(function (member) { out[member.m].push(member.e); }); }
      });
    });
    return out.map(function (found) {
      return found.sort(byNumber).filter(function (e, k) { return k === 0 || e !== found[k - 1]; });
    });
  }

  window.hubTextLines = Object.freeze({ lines: lines, words: words, paragraphs: paragraphs, page: page, move: move,
    runs: runs, furniture: furniture, median: median, BASELINE: BASELINE, GAP: GAP, PITCH: PITCH, INDENT: INDENT,
    SMALL: SMALL, ATTACH: ATTACH, ATTACH_REACH: ATTACH_REACH, ATTACH_GAP: ATTACH_GAP, SEGMENT: SEGMENT,
    FURNITURE_PAGES: FURNITURE_PAGES, FURNITURE_Y: FURNITURE_Y });
}());
