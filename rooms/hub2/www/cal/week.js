// rooms/hub2/www/cal/week.js — the Week's script, loaded with <script src>
// only. The page works without it: every entry is a link to its form,
// every day has its "+", and the calendars are a page of forms.
//   Drag to add    a day column of the grid (.g-day) carries data-date,
//                  data-first (the window's first hour, "HH:00"), data-rows
//                  (its quarter-hour rows) and data-new (the day's add
//                  address with `back`). With a mouse or a pen, a press on
//                  empty space that moves at least one row is a drag; on a
//                  phone, holding a finger still for a moment starts it (a
//                  quick swipe still scrolls). One div.g-sel shows the span
//                  and on release the add page opens for it with t and end.
//                  A click or a quick tap on empty space opens it at that
//                  quarter (the server adds the default length).
//   Drag to move   an entry (a.g-item) carries data-move (the address a
//                  move is posted to), data-day (its date in its series),
//                  data-start and data-end ("HH:MM"). Dragged by its body
//                  it moves, to another time or another day; dragged by
//                  its grip (.g-grip, at its foot) its end changes. The
//                  same rules start the drag: a mouse moves at least a row
//                  (or across a column), a finger holds still first, so a
//                  swipe over an entry still scrolls and a tap opens it.
//                  On release the new date and times are posted (fetch,
//                  JSON answer) and the page reloads; a refusal is shown
//                  in p#week-problem. One date of a series moves alone.
//   Phone scroll   the week scrolls sideways inside .week (never the page)
//                  so today's column, or the column of the entry the
//                  address names, starts right of the sticky hour column.
// Text reaches the page only through className and textContent.
"use strict";

(function () {
  var QUARTER = 15;
  var DAY = 24 * 60;
  var TAP_PIXELS = 10;
  var HOLD_MS = 450;
  var press = null;
  var selection = null;

  function two(number) {
    return (number < 10 ? "0" : "") + String(number);
  }

  function clock(minutes) {
    return two(Math.floor(minutes / 60)) + ":" + two(minutes % 60);
  }

  function minutesOf(text) {
    var match = /^([01][0-9]|2[0-3]):([0-5][0-9])$/.exec(String(text || ""));
    return match ? Number(match[1]) * 60 + Number(match[2]) : null;
  }

  function nextDay(iso) {
    var date = new Date(iso + "T00:00:00Z");
    date.setUTCDate(date.getUTCDate() + 1);
    return date.toISOString().slice(0, 10);
  }

  function isGrid(day) {
    return day && day.getAttribute("data-date") &&
      window.getComputedStyle(day).display === "grid";
  }

  function pressedDay(target) {
    var day = target && target.closest ? target.closest(".g-day") : null;
    return isGrid(day) ? day : null;
  }

  // The day column under a pointer's x (for a move across days).
  function dayAt(clientX, fallback) {
    var days = document.querySelectorAll(".g-day");
    for (var i = 0; i < days.length; i += 1) {
      var box = days[i].getBoundingClientRect();
      if (clientX >= box.left && clientX < box.right && isGrid(days[i])) {
        return days[i];
      }
    }
    return fallback;
  }

  function rowsOf(day) {
    return Number(day.getAttribute("data-rows"));
  }

  function firstMinute(day) {
    return Number(String(day.getAttribute("data-first")).slice(0, 2)) * 60;
  }

  function rowOf(day, clientY) {
    var rows = rowsOf(day);
    var box = day.getBoundingClientRect();
    if (!(rows > 0) || !(box.height > 0)) {
      return 0;
    }
    var row = Math.floor((clientY - box.top) / (box.height / rows));
    return Math.max(0, Math.min(rows - 1, row));
  }

  // One row's height in pixels (0 when the column is not laid out).
  function rowHeight(day) {
    var rows = rowsOf(day);
    var box = day.getBoundingClientRect();
    return rows > 0 && box.height > 0 ? box.height / rows : 0;
  }

  function removeSelection() {
    if (selection && selection.parentNode) {
      selection.parentNode.removeChild(selection);
    }
  }

  function showSelection(day, from, to) {
    var rows = rowsOf(day);
    var low = Math.max(0, Math.min(from, to, rows - 1));
    var high = Math.min(rows, Math.max(from, to, low + 1));
    if (!selection) {
      selection = document.createElement("div");
    }
    selection.className = "g-sel g-r" + low + " g-l" + (high - low) +
      " g-w1 g-x0";
    if (selection.parentNode !== day) {
      day.appendChild(selection);
    }
  }

  // --- drag to add ------------------------------------------------------------

  function openAdd(day, low, high, withEnd) {
    var rows = rowsOf(day);
    var first = firstMinute(day);
    var address = day.getAttribute("data-new");
    if (!address || !(rows > 0) || isNaN(first)) {
      return;
    }
    var start = first + low * QUARTER;
    var end = Math.min(first + high * QUARTER, DAY - QUARTER);
    if (end <= start) {
      start = end - QUARTER;
    }
    var url = new URL(address, window.location.href);
    url.searchParams.set("t", clock(start));
    if (withEnd) {
      url.searchParams.set("end", clock(end));
    }
    window.location.assign(url.pathname + url.search);
  }

  // --- drag to move -----------------------------------------------------------

  // The new date and times of a dragged entry, or null when it cannot go.
  function moveTarget(info, event) {
    var item = info.item;
    var start = minutesOf(item.getAttribute("data-start"));
    var end = minutesOf(item.getAttribute("data-end"));
    if (start === null || end === null) {
      return null;
    }
    if (end <= start) {
      end = DAY;
    }
    var day = info.resize ? info.day : dayAt(event.clientX, info.day);
    var first = firstMinute(day);
    var row = rowOf(day, event.clientY);
    var target = { day: day, date: day.getAttribute("data-date") };
    if (info.resize) {
      target.start = start;
      target.end = Math.max(start + QUARTER, first + (row + 1) * QUARTER);
    } else {
      var shift = (row - info.row) * QUARTER;
      target.start = Math.max(0, Math.min(DAY - QUARTER, start + shift));
      target.end = target.start + (end - start);
    }
    target.low = Math.floor((target.start - first) / QUARTER);
    target.high = Math.ceil((Math.min(target.end, DAY) - first) / QUARTER);
    return target;
  }

  function sendMove(info, target) {
    var item = info.item;
    if (target.date === info.day.getAttribute("data-date") &&
        clock(target.start) === item.getAttribute("data-start") &&
        clock(target.end % DAY) === item.getAttribute("data-end")) {
      return;                                 // dropped where it was
    }
    var fields = new URLSearchParams();
    fields.set("d", item.getAttribute("data-day") || target.date);
    fields.set("date", target.date);
    fields.set("start", clock(target.start));
    if (target.end >= DAY) {
      fields.set("end", clock(target.end - DAY));
      fields.set("end_date", nextDay(target.date));
    } else {
      fields.set("end", clock(target.end));
    }
    item.classList.add("g-moving");
    window.fetch(item.getAttribute("data-move"), {
      method: "POST", credentials: "same-origin", body: fields,
      headers: { "Accept": "application/json" }
    }).then(function (response) {
      return response.json().then(function (body) {
        if (response.ok && body && body.ok) {
          window.location.reload();
          return;
        }
        item.classList.remove("g-moving");
        window.hub.setText("week-problem", (body && body.sentence) ||
          window.hub.words.refused, true);
      });
    }).catch(function () {
      item.classList.remove("g-moving");
      window.hub.setText("week-problem", window.hub.words.noAnswer, true);
    });
  }

  // --- the press ----------------------------------------------------------------

  // The click that follows a drag must not open the entry.
  function swallowNextClick() {
    function stop(event) {
      event.preventDefault();
      event.stopPropagation();
    }
    document.addEventListener("click", stop, { capture: true, once: true });
    window.setTimeout(function () {
      document.removeEventListener("click", stop, { capture: true });
    }, 400);
  }

  function dropPress() {
    if (press && press.timer) {
      window.clearTimeout(press.timer);
    }
    if (press && press.item) {
      press.item.classList.remove("g-moving");
    }
    press = null;
    removeSelection();
  }

  function capture(info) {
    var element = info.item || info.day;
    if (!info.captured && element.setPointerCapture) {
      try {
        element.setPointerCapture(info.id);
        info.captured = true;
      } catch (error) {
        info.captured = false;
      }
    }
  }

  function begin(info) {
    info.dragging = true;
    capture(info);
    if (info.item) {
      info.item.classList.add("g-moving");
    }
  }

  // A finger held still: the drag begins.
  function holdStarts(info) {
    if (press !== info) {
      return;
    }
    info.timer = null;
    info.held = true;
    begin(info);
    if (!info.item) {
      showSelection(info.day, info.row, info.row + 1);
    }
  }

  function pointerDown(event) {
    if (event.button !== 0 || event.isPrimary === false) {
      return;
    }
    var day = pressedDay(event.target);
    if (!day) {
      return;
    }
    if (press) {
      dropPress();
    }
    var item = event.target.closest(".g-item");
    if (item && !item.getAttribute("data-move")) {
      item = null;
    }
    press = {
      day: day, id: event.pointerId, kind: event.pointerType,
      row: rowOf(day, event.clientY), item: item,
      resize: Boolean(item && event.target.closest(".g-grip")),
      onLink: event.target.closest("a") !== null,
      x: event.clientX, y: event.clientY, dragging: false, captured: false,
      held: false, timer: null
    };
    if (press.kind === "touch") {
      var info = press;
      press.timer = window.setTimeout(function () { holdStarts(info); },
        HOLD_MS);
      return;
    }
    // A press on a link is captured only once it becomes a drag, so a
    // plain click still opens it.
    if (!press.onLink) {
      capture(press);
    }
  }

  function moved(info, event) {
    return Math.abs(event.clientX - info.x) + Math.abs(event.clientY - info.y);
  }

  function follow(info, event) {
    if (info.item) {
      var target = moveTarget(info, event);
      if (target) {
        showSelection(target.day, target.low, target.high);
      }
    } else {
      showSelection(info.day, info.row,
        info.held ? Math.max(info.row + 1, rowOf(info.day, event.clientY))
          : rowOf(info.day, event.clientY));
    }
  }

  function pointerMove(event) {
    if (!press || event.pointerId !== press.id) {
      return;
    }
    if (press.kind === "touch") {
      if (press.held) {
        follow(press, event);
      } else if (press.timer && moved(press, event) >= TAP_PIXELS) {
        window.clearTimeout(press.timer);     // a swipe: the page scrolls
        press.timer = null;
      }
      return;
    }
    // A lost pointerup (the button went up outside the window).
    if (event.buttons === 0) {
      dropPress();
      return;
    }
    // A press becomes a drag once it moved at least one row (or, for an
    // entry, across part of a column), not on a jitter.
    var height = rowHeight(press.day);
    if (!press.dragging && height > 0 &&
        (Math.abs(event.clientY - press.y) >= height ||
         (press.item && !press.resize &&
          Math.abs(event.clientX - press.x) >= 3 * height))) {
      begin(press);
    }
    if (press.dragging) {
      follow(press, event);
    }
  }

  function pointerUp(event) {
    if (!press || event.pointerId !== press.id) {
      return;
    }
    var info = press;
    var target = info.item && info.dragging ? moveTarget(info, event) : null;
    var row = rowOf(info.day, event.clientY);
    var low = Math.min(info.row, row);
    var high = Math.max(info.row, row);
    dropPress();
    if (info.item) {
      if (info.dragging) {
        swallowNextClick();
        if (target) {
          sendMove(info, target);
        }
      }
      return;
    }
    if (info.held) {
      swallowNextClick();
      openAdd(info.day, info.row, high + 1, high > info.row);
    } else if (info.dragging) {
      openAdd(info.day, low, high + 1, true);
    } else if (!info.onLink &&
               (info.kind !== "touch" || moved(info, event) < TAP_PIXELS)) {
      openAdd(info.day, info.row, info.row + 1, false);
    }
  }

  document.addEventListener("pointerdown", pointerDown);
  document.addEventListener("pointermove", pointerMove);
  document.addEventListener("pointerup", pointerUp);
  document.addEventListener("pointercancel", dropPress);
  // While a held finger drags, the page must not scroll.
  document.addEventListener("touchmove", function (event) {
    if (press && press.held) {
      event.preventDefault();
    }
  }, { passive: false });
  document.addEventListener("contextmenu", function (event) {
    if (press && (press.held || press.timer)) {
      event.preventDefault();
    }
  });
  window.addEventListener("blur", function () {
    if (press) {
      dropPress();
    }
  });
  // A link's native drag would start before the first row and end the
  // pointer stream.
  document.addEventListener("dragstart", function (event) {
    if (press) {
      event.preventDefault();
    }
  });

  // --- the week on a phone ----------------------------------------------------

  // The element the address names (#i-...), or null.
  function named() {
    var id = window.location.hash.slice(1);
    if (!id) {
      return null;
    }
    try {
      id = decodeURIComponent(id);
    } catch (error) {
      return null;
    }
    return document.getElementById(id);
  }

  // Scroll .week itself, never the page, so the column of the named entry
  // (or today's) starts right of the sticky hour column.
  function scrollWeek() {
    var week = document.querySelector(".week");
    if (!week || week.scrollWidth <= week.clientWidth) {
      return;
    }
    var target = named();
    var column = target && week.contains(target) && target.closest ?
      target.closest(".g-col") : null;
    var day = column ? column.querySelector(".g-day") :
      week.querySelector(".g-day.today");
    if (!day) {
      return;
    }
    var hours = week.querySelector(".g-hours");
    var gutter = hours ? hours.getBoundingClientRect().width : 0;
    week.scrollLeft += day.getBoundingClientRect().left -
      week.getBoundingClientRect().left - gutter;
  }

  document.addEventListener("DOMContentLoaded", scrollWeek);
})();
