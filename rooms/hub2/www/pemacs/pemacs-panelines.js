// rooms/hub2/www/pemacs/pemacs-panelines.js — the lines between the split screen's panes and the four-pane cross.
// window.hubPaneLines (frozen): build(grid, shape, sizes, hooks) (hooks: setSize(slot, percent), finish(),
//   sizes()), update(sizes), destroy(). Each line is div.hub-split-line (role separator) with span.hub-split-grip;
//   a four-way split has div.hub-split-cross. Pointer drags and arrow keys (Shift 5 %) on the line itself only.
// Called by pemacs-panes.js only. No markup from data; ES2017.

(function () {
  "use strict";

  var MIN_PERCENT = 10, MAX_PERCENT = 90, STEP = 1, SHIFT_STEP = 5;
  var KEY_SAVE_MS = 600;
  var COLUMN_KEYS = ["ArrowLeft", "ArrowRight"];
  var ROW_KEYS = ["ArrowUp", "ArrowDown"];

  var st = { grid: null, shape: null, hooks: null, lines: [], cross: null,
    keyTimer: null };

  function call(name, a, b) {
    var hooks = st.hooks;
    if (!hooks || typeof hooks[name] !== "function") {
      return null;
    }
    try {
      return hooks[name](a, b);
    } catch (error) {
      return null;
    }
  }

  function current() {
    var sizes = call("sizes");
    return Array.isArray(sizes) ? sizes.map(Number) : [];
  }

  function whole(value) {
    return String(Math.round(Number(value) || 0));
  }

  // --- the aria values ------------------------------------------------------

  function update(sizes) {
    var given = Array.isArray(sizes) ? sizes.map(Number) : current();
    st.lines.forEach(function (line) {
      var slot = Number(line.getAttribute("data-hub-slot"));
      if (slot < given.length) {
        line.setAttribute("aria-valuenow", whole(given[slot]));
      }
    });
    if (st.cross && given.length > 1) {
      st.cross.setAttribute("aria-valuetext", "column " + whole(given[0])
        + " %, row " + whole(given[1]) + " %");
    }
  }

  function setSize(slot, percent) {
    call("setSize", slot, percent);
    update(null);
  }

  // The save after the last key press, once.
  function keySaved() {
    window.clearTimeout(st.keyTimer);
    st.keyTimer = window.setTimeout(function () {
      st.keyTimer = null;
      call("finish");
    }, KEY_SAVE_MS);
  }

  // A percent of the grid from the pointer, on one axis.
  function percentOf(event, axis) {
    var rect = st.grid ? st.grid.getBoundingClientRect() : null;
    if (!rect || !rect.width || !rect.height) {
      return null;
    }
    return 100 * (axis === "cols" ? (event.clientX - rect.left) / rect.width
      : (event.clientY - rect.top) / rect.height);
  }

  // The pointer drag of a line or the cross: `move(event)` on every move,
  // the hooks' finish() once when the pointer lets go.
  function draggable(element, move) {
    var dragging = null;
    function finish(event) {
      if (dragging === null || dragging !== event.pointerId) {
        return;
      }
      dragging = null;
      call("finish");
    }
    element.addEventListener("pointerdown", function (event) {
      if (event.pointerType === "mouse" && event.button !== 0) {
        return;
      }
      dragging = event.pointerId;
      element.setPointerCapture(event.pointerId);
      event.preventDefault();
      element.focus();
    });
    element.addEventListener("pointermove", function (event) {
      if (dragging === event.pointerId && st.grid) {
        move(event);
      }
    });
    element.addEventListener("pointerup", finish);
    element.addEventListener("pointercancel", finish);
    element.addEventListener("lostpointercapture", finish);
  }

  // -1, 1 or 0 for a key of the pair [less, more].
  function direction(event, pair) {
    return event.key === pair[0] ? -1 : event.key === pair[1] ? 1 : 0;
  }

  function step(event) {
    return event.shiftKey ? SHIFT_STEP : STEP;
  }

  // --- the lines and the cross ------------------------------------------------

  function makeLine(axis, slot, sizes) {
    var line = document.createElement("div"), grip = document.createElement("span");
    line.className = "hub-split-line";
    line.tabIndex = 0;
    [["data-hub-axis", axis], ["data-hub-slot", slot], ["role", "separator"],
      ["aria-valuenow", whole(sizes[slot])],
      ["aria-orientation", axis === "cols" ? "vertical" : "horizontal"],
      ["aria-valuemin", MIN_PERCENT], ["aria-valuemax", MAX_PERCENT]
    ].forEach(function (pair) { line.setAttribute(pair[0], String(pair[1])); });
    grip.className = "hub-split-grip";
    line.appendChild(grip);
    draggable(line, function (event) {
      var percent = percentOf(event, axis);
      if (percent !== null) {
        setSize(slot, percent);
      }
    });
    line.addEventListener("keydown", function (event) {
      var delta = direction(event, axis === "cols" ? COLUMN_KEYS : ROW_KEYS);
      if (!delta) {
        return;
      }
      event.preventDefault();
      var now = current();
      if (slot < now.length) {
        setSize(slot, now[slot] + delta * step(event));
        keySaved();
      }
    });
    return line;
  }

  function makeCross() {
    var cross = document.createElement("div");
    cross.className = "hub-split-cross";
    cross.tabIndex = 0;
    cross.setAttribute("role", "separator");
    cross.setAttribute("aria-label", "Move both lines");
    cross.title = "Move both lines";
    draggable(cross, function (event) {
      var column = percentOf(event, "cols"), row = percentOf(event, "rows");
      if (column !== null && row !== null) {
        call("setSize", 0, column);
        setSize(1, row);
      }
    });
    cross.addEventListener("keydown", function (event) {
      var column = direction(event, COLUMN_KEYS), row = direction(event, ROW_KEYS);
      if (!column && !row) {
        return;
      }
      event.preventDefault();
      var now = current();
      if (now.length < 2) {
        return;
      }
      if (column) {
        setSize(0, now[0] + column * step(event));
      } else {
        setSize(1, now[1] + row * step(event));
      }
      keySaved();
    });
    return cross;
  }

  // --- building and taking down -------------------------------------------------

  function destroy() {
    window.clearTimeout(st.keyTimer);
    st.keyTimer = null;
    st.lines.forEach(function (line) { line.remove(); });
    if (st.cross) {
      st.cross.remove();
    }
    st.lines = [];
    st.cross = null;
    st.grid = st.shape = st.hooks = null;
  }

  function build(grid, shape, sizes, hooks) {
    destroy();
    if (!grid || typeof grid.appendChild !== "function" || !hooks) {
      return false;
    }
    var given = Array.isArray(sizes) ? sizes.map(Number) : [];
    st.grid = grid;
    st.shape = shape;
    st.hooks = hooks;
    if (shape === "rows") {
      st.lines.push(makeLine("rows", 0, given));
    } else {
      st.lines.push(makeLine("cols", 0, given));
    }
    if (shape === "four") {
      st.lines.push(makeLine("rows", 1, given));
      st.cross = makeCross();
    }
    st.lines.forEach(function (line) { grid.appendChild(line); });
    if (st.cross) {
      grid.appendChild(st.cross);
    }
    update(given);
    return true;
  }

  window.hubPaneLines = Object.freeze({
    build: build,
    update: update,
    destroy: destroy
  });
}());
