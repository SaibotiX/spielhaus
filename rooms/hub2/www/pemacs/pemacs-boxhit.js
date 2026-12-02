// rooms/hub2/www/pemacs/pemacs-boxhit.js — the hit test of the boxes: which box a press in edit mode and a tap in study mode takes.
// API: window.hubBoxHit (frozen)
//   boxAt({layer, key, point, target, pointerType, boxes, rotation, selected, find}) -> box | null
//     (the pressed element wins on a handle or when selected; else the smallest box holding the point, a finger's box grown to 44 px)
//   smallestAt({layer, event, boxes, find}) -> the .hub-box element a study tap takes (elementsFromPoint, smallest area, then higher id)
//   boxesAt({layer, point, boxes}) -> [box] holding the point, highest id first
// Reads: window.hubShapes, the page. Posts nothing. ES2017.

(function () {
  "use strict";
  var shapes = window.hubShapes;
  var HIT_PX = 44;          // a box smaller than this is found around it by a finger

  function idOf(node) { return Number(node.getAttribute("data-hub-box")); }

  // The margin (fractions of the page) that grows a box to HIT_PX on screen.
  function grown(box, width, height) {
    var b = shapes.bounds(box.geometry);
    return Math.max(0, (HIT_PX - b.w * width) / 2 / width,
      (HIT_PX - b.h * height) / 2 / height);
  }

  function boxAt(opts) {
    var layer = opts.layer, point = opts.point, target = opts.target;
    var selected = (opts.selected || []).map(Number);
    var boxes = opts.boxes || [];
    var node = target && target.closest ? target.closest(".hub-box") : null;
    if (node && layer.contains(node)) {
      var hit = opts.find ? opts.find(idOf(node)) : null;
      var box = hit ? hit.box : null;
      if (box && (target.closest(".hub-box-handle") || selected.indexOf(box.id) !== -1)) {
        return box;                                                         // else the press yields
      }
    }
    var finger = opts.pointerType === "touch" || opts.pointerType === "pen";
    var rect = layer.getBoundingClientRect();
    var sideways = (Number(opts.rotation) || 0) % 180 !== 0;
    var width = (sideways ? rect.height : rect.width) || 1;
    var height = (sideways ? rect.width : rect.height) || 1;
    var best = null;
    boxes.forEach(function (each) {
      var b = shapes.bounds(each.geometry);
      var margin = finger ? grown(each, width, height) : 0;
      if (shapes.contains(each, point[0], point[1], margin)
          && (!best || b.w * b.h < best.area)) {
        best = { box: each, area: b.w * b.h };
      }
    });
    return best ? best.box : null;
  }

  // --- the study tap -------------------------------------------------

  // Whether `a` takes the tap before `b`.
  function before(a, b) {
    if (a.area !== b.area) { return a.area < b.area; }          // the smallest box
    return a.box.id > b.box.id;                                 // of equal areas the later-drawn
  }
  function childOf(layer, node) { return !!node && node.parentNode === layer; }

  function smallestAt(opts) {
    var layer = opts.layer, event = opts.event, boxes = opts.boxes || [], found = [], best = null;
    function find(id) {
      if (opts.find) { return opts.find(id); }
      return boxes.filter(function (b) { return Number(b.id) === id; })[0] || null;
    }
    Array.prototype.forEach.call(document.elementsFromPoint(event.clientX, event.clientY), function (el) {
      var node = el.closest ? el.closest(".hub-box") : null;
      if (childOf(layer, node) && found.indexOf(node) === -1) { found.push(node); }
    });
    if (!found.length) {
      var own = event.target && event.target.closest ? event.target.closest(".hub-box") : null;
      return childOf(layer, own) ? own : null;
    }
    found.forEach(function (node) {
      var box = find(idOf(node)), b = box ? shapes.bounds(box.geometry) : null;
      if (!box) { return; }
      var each = { node: node, box: box, area: b.w * b.h };
      if (!best || before(each, best)) { best = each; }
    });
    return best ? best.node : null;
  }

  // --- the newest shape under a point (Keyboard mode's Edit Mode and Delete Shape) ---------------------
  function boxesAt(opts) {
    var point = opts.point;
    return (opts.boxes || []).filter(function (each) {
      return shapes.contains(each, point[0], point[1], 0);
    }).sort(function (a, b) { return Number(b.id) - Number(a.id); });
  }

  window.hubBoxHit = Object.freeze({ boxAt: boxAt, smallestAt: smallestAt, boxesAt: boxesAt });
})();
