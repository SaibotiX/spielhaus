// rooms/hub2/www/pemacs/pemacs-boxedit.js — the editing of boxes, host independent: drawing, selecting, moving, resizing,
// deleting, grouping and the undo stack.
// API: window.hubBoxEdit (frozen): attach(host) -> editor {enable, disable, layer(element, key), selected, select(ids, how),
//   deleteSelected, join, closeShape, cancel, drawFrom(key, shape, geometry, {number, kind, select}), created(key, box),
//   isDrawing, hasFocus, undo, redo, canUndo, canRedo, push(step), clearSteps() (the undo stack emptied: the boxes host's
//   merge of a newer state from the server, pemacs-boxsync.js)}.
// The host answers root, keyOf, rotation, tool, kind, number(kind), several, circle, boxes(key),
//   onSelect(ids, how), onCorners(n), onChange(box), say; create(key, box, step), update(id, patch) and remove(id)
//   resolve with the stored box (remove: anything) or reject with a sentence.
// A drag of 6 px on empty space draws the tool's shape (the host's circle() true: from the centre, hubBoxPoly.circleOf);
// the tool "polygon" adds corners (hubBoxPoly); a press on a box selects it (Shift or "several" adds), a drag of 4 px
// moves the selection, a handle resizes; keys on a layer only: Delete, Backspace, Esc, Enter.
// Undo: one stack of 100 steps through hubUndo (scope host.undoScope or "boxes"); an undone delete makes the box again with
// restore_of and every step follows the new id. Reads hubShapes, hubBoxHit, hubBoxPoly, hubUndo. Style-property writes only. ES2017.

(function () {
  "use strict";
  var shapes = window.hubShapes;
  var DRAG_PX = 6;          // a shorter drag draws nothing
  var MOVE_PX = 4;          // a shorter drag moves nothing
  var STACK = 100;
  function copyBox(box) {
    return { shape: box.shape, geometry: JSON.parse(JSON.stringify(box.geometry)), question: box.question || "",
      hint: box.hint || "", number: box.number, asked: box.asked === undefined ? 1 : box.asked,
      kind: box.kind || "box", answer: typeof box.answer === "string" ? box.answer : null };   // a question box keeps its answer through an undone delete
  }
  function distance(a, b) { return Math.hypot(b[0] - a[0], b[1] - a[1]); }
  function attach(host) {
    var enabled = false, registered = false;
    var layers = new Map();      // the layer element -> its key
    var selection = [];          // ids, in the order chosen
    var drag = null;             // the pointer work in progress
    var poly = window.hubBoxPoly ? window.hubBoxPoly.attach({ host: host, makeBox: makeBox }) : null;   // the shape by corners
    var stack = [], index = 0;   // steps 0..index-1 are done
    var queue = Promise.resolve(); // the undo and redo posts, in order
    var undoHub = window.hubUndo || null;
    // A host member the picture page's host lacks reads as its default.
    function ask(name, fallback) {
      return typeof host[name] === "function" ? host[name].apply(host, [].slice.call(arguments, 2)) : fallback;
    }
    function find(id) {
      var found = null;
      layers.forEach(function (key) {
        (host.boxes(key) || []).forEach(function (box) { if (!found && box.id === id) { found = { box: box, key: key }; } });
      });
      return found;
    }
    function elementOf(id) {
      var node = null;
      layers.forEach(function (key, layer) {
        node = node || (layer.isConnected ? layer.querySelector('[data-hub-box="' + Number(id) + '"]') : null);
      });
      return node;
    }
    function say(why) {
      if (why !== null && why !== undefined) { host.say(String(why), "refused"); }
    }
    function activate() { if (undoHub) { undoHub.activate(host.undoScope || "boxes"); } }   // the host names its scope
    function refresh() { if (undoHub) { undoHub.update(); } }
    // Puts a box's element back to its stored geometry.
    function restore(id) {
      var hit = find(id), node = elementOf(id);
      if (hit && node) { shapes.place(node, hit.box); }
    }
    // The selected elements carry the class and their handles.
    function paint() {
      layers.forEach(function (key, layer) {
        Array.from(layer.querySelectorAll(".hub-box-selected")).forEach(function (node) {
          if (selection.indexOf(Number(node.getAttribute("data-hub-box"))) < 0) {
            node.classList.remove("hub-box-selected");
            shapes.clearHandles(node);
          }
        });
      });
      selection.forEach(function (id) {
        var node = elementOf(id), hit = find(id);
        if (node && hit) {
          node.classList.add("hub-box-selected");
          shapes.handles(node, hit.box);
        }
      });
    }
    // quiet: a press tells the host when it ends (endDrag), as the box form's panel may move the page under it.
    function select(ids, how, quiet) {
      selection = (ids || []).map(Number).filter(function (id, i, all) {
        return id > 0 && all.indexOf(id) === i;
      });
      paint();
      if (!quiet) { host.onSelect(selection.slice(), how || "tap"); }
    }
    function drop(id) { selection = selection.filter(function (x) { return x !== id; }); }
    function boxAt(layer, key, point, target, pointerType) {      // pemacs-boxhit.js decides
      return window.hubBoxHit.boxAt({ layer: layer, key: key, point: point, target: target,
        pointerType: pointerType, boxes: host.boxes(key) || [], rotation: host.rotation(key),
        selected: selection.slice(), find: find });
    }
    function push(step) {
      stack.length = index;
      stack.push(step);
      if (stack.length > STACK) { stack.shift(); }
      index = stack.length; enable(true); activate();   // a step makes the boxes what the user touched last
      refresh();
    }
    function rename(oldId, newId) {
      stack.forEach(function (step) {
        if (step.id === oldId) { step.id = newId; }
        if (step.ids) { step.ids = step.ids.map(function (id) { return id === oldId ? newId : id; }); }
      });
      selection = selection.map(function (id) { return id === oldId ? newId : id; });
    }
    // One step back (delta -1) or forward (+1), the posts in order. The step is read when its turn comes and
    // the place moves only once its post went through: a refusal leaves the step where it was, so the next
    // redo never makes a second box.
    function walk(delta) {
      var at = delta < 0 ? index - 1 : index;
      if (at < 0 || at >= stack.length) { return false; }
      queue = queue.then(function () {
        var now = delta < 0 ? index - 1 : index, step = stack[now];
        return step ? step[delta < 0 ? "undo" : "redo"]().then(function () { index = delta < 0 ? now : now + 1; }) : null;
      }).catch(say).then(refresh);
      return true;
    }
    // A create's step: undo removes the box, redo makes it again (with the
    // texts it had and restore_of), and the stack follows the id.
    // `deleted` true is a delete's step: the same two moves, swapped.
    function createStep(key, id, deleted) {
      var step = { id: id, last: null };
      function remove() {
        var hit = find(step.id);
        step.last = hit ? copyBox(hit.box) : step.last;
        return host.remove(step.id).then(function () {
          drop(step.id);                    // and leave the selection
          paint();
        });
      }
      function makeAgain() {
        if (!step.last) { return Promise.resolve(); }
        var again = Object.assign(copyBox(step.last), { restore_of: step.id });
        return host.create(key, again, true).then(function (stored) {
          rename(step.id, stored.id);
        }).then(paint);
      }
      step.undo = deleted ? makeAgain : remove;
      step.redo = deleted ? remove : makeAgain;
      return step;
    }
    // A change (geometry or number) posted, with its step of one patch each way (posted to step.id, which an
    // undone delete renames); a refusal is said and the element put back.
    function change(id, before, after) {
      var step = { id: id };
      function apply(patch) {
        return function () { return host.update(step.id, patch).then(function (stored) { host.onChange(stored); paint(); }); };
      }
      return apply(after)().then(function () {
        step.undo = apply(before); step.redo = apply(after);
        push(step);
      }, function (why) {
        say(why);
        restore(id);
        paint();
      });
    }
    // The shape from the tool, the kind from the host (options.kind overrides it, options.number the host's number).
    // A drag's call (no options) swallows a refusal after the say; drawFrom's (options) rejects with it.
    function makeBox(key, shape, geometry, options) {
      var kind = (options && options.kind) || ask("kind", "box");
      var box = { shape: shape, geometry: geometry, question: "", hint: "", number: host.number(kind), kind: kind };   // the kind drawn
      if (options && options.number) { box.number = options.number; }
      return host.create(key, box, false).then(function (stored) {
        created(key, stored);
        if (!options || options.select !== false) { select([stored.id], "drawn"); }
        return stored;
      }, function (why) { say(why); if (options) { throw why; } });
    }
    function created(key, stored) { var step = createStep(key, stored.id, false); step.last = copyBox(stored); push(step); }
    function deleteSelected() {
      var ids = selection.slice();
      ids.forEach(function (id) {
        var hit = find(id);
        var step = hit ? createStep(hit.key, id, true) : null;
        if (!step) { return; }
        step.redo().then(function () {        // the delete itself
          push(step);
          host.onSelect(selection.slice(), "tap");
        }, say);
      });
      return ids.length > 0;
    }
    // The selected boxes take the lowest selected number as one undo step (undo posts every old number with the joiner's own
    // words; redo the joined one).
    function join() {
      if (selection.length < 2) { return false; }
      var hits = selection.map(find).filter(Boolean);
      var number = Math.min.apply(null, hits.map(function (h) { return h.box.number; }));
      var step = { ids: [], from: [], words: [] }, work = Promise.resolve();   // a joiner's own words
      function post(id, to, w) {
        return host.update(id, w ? Object.assign({ number: to }, w) : { number: to }).then(function (stored) {
          host.onChange(stored);
        });
      }
      function all(back) {
        return step.ids.reduce(function (w, id, i) { return w.then(function () { return post(id, back ? step.from[i] : number, back ? step.words[i] : null); }); }, Promise.resolve())
          .then(paint);
      }
      step.undo = function () { return all(true); }; step.redo = function () { return all(false); };
      hits.forEach(function (h) {
        var id = h.box.id, from = h.box.number, own = { question: h.box.question || "", hint: h.box.hint || "", answer: typeof h.box.answer === "string" ? h.box.answer : "" };
        if (from === number) { return; }
        work = work.then(function () { return post(id, number); }).then(function () { step.ids.push(id); step.from.push(from); step.words.push(own); });
      });
      work.catch(say).then(function () { paint(); if (step.ids.length) { push(step); } });
      return true;
    }
    // The drag's rectangle, or with the host's circle() on the circle from its centre, the radius equal in pixels.
    function drawn(d, point) {
      var rect = d.layer.getBoundingClientRect();
      return ask("circle", false) && window.hubBoxPoly ? window.hubBoxPoly.circleOf(d.start, point, rect.width, rect.height, host.rotation(d.key)) : shapes.rectOf(d.start, point);
    }
    function endDrag(putBack) {
      if (!drag) { return; }
      if (drag.draft) { drag.draft.remove(); }
      if (putBack && drag.ids) { drag.ids.forEach(restore); }
      try { drag.layer.releasePointerCapture(drag.pointerId); } catch (e) { /* gone */ }
      var tell = drag.tell; drag = null; if (tell) { host.onSelect(selection.slice(), "tap"); }
    }
    // The dragged boxes' new geometries: the selection shifted as a whole
    // and kept on the page, or one box resized by its handle.
    function dragged(dx, dy) {
      var out = {};
      if (drag.kind === "resize") {
        out[drag.ids[0]] = shapes.resized(drag.before[drag.ids[0]], drag.handle, dx, dy);
        return out;
      }
      var group = shapes.groupBounds(drag.ids.map(function (id) { return { geometry: drag.before[id] }; }));
      dx = Math.max(-group.l, Math.min(1 - group.l - group.w, dx));
      dy = Math.max(-group.t, Math.min(1 - group.t - group.h, dy));
      drag.ids.forEach(function (id) { out[id] = shapes.shifted(drag.before[id], dx, dy); });
      return out;
    }
    function placeAll(geometries) {
      Object.keys(geometries).forEach(function (id) {
        var hit = find(Number(id)), node = elementOf(Number(id));
        var shown = hit ? shapes.normalize(hit.box.shape, geometries[id]) : null;
        if (shown && node) {
          shapes.place(node, { geometry: shown });
          if (selection.indexOf(Number(id)) >= 0) { shapes.handles(node, { shape: hit.box.shape, geometry: shown }); }
        }
      });
    }
    function onDown(event) {
      if (!enabled) { return; }
      var layer = event.currentTarget;
      if (drag && event.pointerType === "touch" && event.pointerId !== drag.pointerId) {
        endDrag(true);                       // a second finger: no drawing
        return;
      }
      if (drag || (event.button !== 0 && event.pointerType === "mouse")) { return; }
      activate();
      var key = layers.get(layer);
      var point = shapes.pointer(layer, event.clientX, event.clientY, host.rotation(key));
      var target = event.target.closest ? event.target : layer;
      var handle = target.closest(".hub-box-handle");
      var held = handle && layer.contains(handle) ? handle.closest(".hub-box") : null;
      var hit = held ? find(Number(held.getAttribute("data-hub-box"))) : null;
      event.preventDefault();
      drag = { layer: layer, key: key, pointerId: event.pointerId, start: point,
        client: [event.clientX, event.clientY], moved: false, before: {} };
      if (hit) {
        drag.kind = "resize";
        drag.handle = handle.getAttribute("data-hub-handle");
        drag.ids = [hit.box.id];
        drag.before[hit.box.id] = hit.box.geometry;
      } else {
        var box = boxAt(layer, key, point, target, event.pointerType);
        if (box && (selection.indexOf(box.id) >= 0 || event.shiftKey || host.several() === true || !host.tool())) {   // a host without a tool selects and moves in one gesture
          var additive = event.shiftKey || host.several() === true;
          var only = selection.length === 1 && selection[0] === box.id;
          if (additive) {
            select(selection.indexOf(box.id) < 0 ? selection.concat([box.id])
              : selection.filter(function (x) { return x !== box.id; }), "tap", true); drag.tell = true;
          } else if (!only) {
            select([box.id], "tap", true); drag.tell = true;
          }
          drag.again = only && !additive;
          drag.ids = selection.filter(function (id) {
            var each = find(id);
            if (each) { drag.before[id] = each.box.geometry; }
            return !!each;
          });
          // A press that emptied the selection moves nothing.
          drag.kind = drag.ids.length ? "move" : "idle";
        } else {                            // a box not selected: a drag draws over it, a tap selects it
          drag.kind = host.tool() === "polygon" ? "corner" : "draw";
          drag.under = box;
        }
      }
      try { layer.setPointerCapture(event.pointerId); } catch (e) { /* no capture */ }
      layer.focus({ preventScroll: true });
    }
    function onMove(event) {
      if (!drag || event.pointerId !== drag.pointerId) { return; }
      if (!drag.layer.isConnected) { endDrag(true); return; }   // the page was drawn again
      var px = distance(drag.client, [event.clientX, event.clientY]);
      var point = shapes.pointer(drag.layer, event.clientX, event.clientY, host.rotation(drag.key));
      var dragging = drag.kind === "move" || drag.kind === "resize";
      if (px < (dragging ? MOVE_PX : DRAG_PX) && !drag.moved) { return; }
      drag.moved = true;
      if (drag.kind === "draw") {
        if (!drag.draft) {
          drag.draft = document.createElement("div");
          drag.draft.className = "hub-box-draft hub-box-" + host.tool();
          drag.layer.appendChild(drag.draft);
        }
        shapes.place(drag.draft, { geometry: drawn(drag, point) });
      } else if (dragging) {
        drag.current = dragged(point[0] - drag.start[0], point[1] - drag.start[1]);
        placeAll(drag.current);
      }
    }
    function onUp(event) {
      if (!drag || event.pointerId !== drag.pointerId) { return; }
      var done = drag;
      var point = shapes.pointer(done.layer, event.clientX, event.clientY, host.rotation(done.key));
      endDrag(false);
      if (done.kind === "draw") {
        var tool = host.tool();
        var geometry = done.moved
          ? shapes.normalize(tool, drawn(done, point)) : null;
        if (geometry) { makeBox(done.key, tool, geometry); }
        else if (!done.moved && done.under) { select((event.shiftKey || host.several() === true ? selection : []).concat([done.under.id]), "tap"); }
        else if (!done.moved && selection.length) { select([], "tap"); }
      } else if (done.kind === "corner") {      // a tap on a box with no shape in progress selects it; corners only while one is
        if (!done.moved && done.under && poly && !poly.active()) { select((event.shiftKey || host.several() === true ? selection : []).concat([done.under.id]), "tap"); }
        else if (!done.moved && poly) { poly.addCorner(done.layer, done.key, point, event); }
      } else if (done.moved && done.current) {
        done.ids.forEach(function (id) {
          var hit = find(id), after = hit ? shapes.normalize(hit.box.shape, done.current[id]) : null;
          if (after) { change(id, { geometry: done.before[id] }, { geometry: after }); } else { restore(id); }
        });
      } else if (done.again && !done.moved) {
        host.onSelect(selection.slice(), "again");
      }
    }
    function onCancel(event) {
      if (drag && event.pointerId === drag.pointerId) { endDrag(true); }
    }
    function onKey(event) {
      if (!enabled) { return; }
      var key = event.key;
      if (key === "Delete" || key === "Backspace") {
        if (!deleteSelected()) { return; }
      } else if (key === "Escape" || key === "Esc") {
        if (!cancel() && selection.length) { select([], "tap"); }
      } else if (key !== "Enter" || !(poly && poly.closeShape())) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
    }
    function layer(node, key) {          // a layer drawn again by a zoom or a rotation leaves the map with its boxes
      layers.forEach(function (k, old) { if (old !== node && !old.isConnected) { layers.delete(old); } });
      var known = layers.has(node);
      layers.set(node, key);
      if (known) { return; }
      node.setAttribute("tabindex", "-1");
      [["pointerdown", onDown], ["pointermove", onMove], ["pointerup", onUp],
        ["pointercancel", onCancel], ["keydown", onKey], ["focusin", activate]
      ].forEach(function (pair) { node.addEventListener(pair[0], pair[1]); });
    }
    function cancel() {
      var had = !!drag;
      endDrag(true);
      return (!!poly && poly.dropPoly()) || had;
    }
    function undo() { return walk(-1); } function redo() { return walk(1); }
    function canUndo() { return index > 0; } function canRedo() { return index < stack.length; }
    function enable() {                     // enable(true): the undo scope alone, for a step pushed in study mode (the pencil)
      enabled = enabled || arguments[0] !== true;
      if (undoHub && !registered) {
        registered = true;
        window.hubUndo.register(host.undoScope || "boxes", {
          undo: undo, redo: redo, canUndo: canUndo, canRedo: canRedo,
          root: host.undoRoot ? function (t) { return host.undoRoot.contains(t); } : function (t) { return !!t.closest(".hub-boxes") && !t.closest("[data-hub-page=photo]"); }
        });
      }
    }
    function disable() {
      cancel();
      enabled = false;
      if (selection.length) { select([], "tap"); }
    }
    function hasFocus() {
      var active = document.activeElement;
      return Array.from(layers.keys()).some(function (node) {
        return node === active || node.contains(active);
      });
    }
    return Object.freeze({
      enable: enable, disable: disable, layer: layer,
      selected: function () { return selection.slice(); },
      select: function (ids, how) { select(ids, how || "tap"); },
      deleteSelected: deleteSelected, join: join, closeShape: function () { return !!poly && poly.closeShape(); },
      cancel: cancel, drawFrom: function (key, shape, geometry, options) { return makeBox(key, shape, geometry, options || {}); },
      isDrawing: function () { return (!!poly && poly.active()) || !!(drag && drag.moved); },
      created: created, undo: undo, redo: redo, canUndo: canUndo, canRedo: canRedo,
      hasFocus: hasFocus, push: push,
      clearSteps: function () { stack.length = 0; index = 0; if (undoHub) { undoHub.update(); } }
    });
  }

  window.hubBoxEdit = Object.freeze({ attach: attach });
})();
