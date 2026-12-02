// rooms/hub2/www/pemacs/pemacs-boxorder.js — the masks with their holes.
// API: window.hubBoxOrder (frozen)
//   holesOf(box, boxes, stateOf) -> the revealed boxes of the page whose bounds overlap the box, ids ascending
//   touched(changed, boxes) -> the ids to draw again after a state change
//   maskElement(box, holes, colour, groupSize)
//   boxElement(box, boxes, stateOf, colour, groupSize, studying) -> the element of a box: a mask with one hole per revealed
//     overlapping box while studying (svg <mask>, attributes only), else hubShapes.element
// Reads: window.hubShapes, the page. Posts nothing. ES2017.

(function () {
  "use strict";
  var shapes = window.hubShapes;
  var SVG = "http://www.w3.org/2000/svg";
  var KAPPA = 0.5523;       // a quarter ellipse as one cubic arc
  var masks = 0;            // the <mask> ids handed out on this page (one per element)

  function geometryOf(box) {
    var g = box.geometry;
    return typeof g === "string" ? JSON.parse(g) : g;
  }
  function pageOf(box) { return box.page === null || box.page === undefined ? 0 : Number(box.page); }  // `page or 0`

  // --- the holes ---------------------------------------

  function boundsOf(box) { return shapes.bounds(geometryOf(box)); }
  function round6(x) { return Math.round(x * 1e6) / 1e6; }
  // The bounds share a positive area.
  function overlaps(a, b) {
    var w = Math.min(a.l + a.w, b.l + b.w) - Math.max(a.l, b.l);
    var h = Math.min(a.t + a.h, b.t + b.h) - Math.max(a.t, b.t);
    return round6(w) > 0 && round6(h) > 0;
  }
  function byId(a, b) { return a - b; }

  // The revealed boxes of the same page that overlap the box: every one cuts a hole, a smaller
  // box inside a revealed one over its whole area (no smaller-inside exception).
  function holesOf(box, boxes, stateOf) {
    var frame = boundsOf(box);
    return (boxes || []).filter(function (b) {
      return b.id !== box.id && pageOf(b) === pageOf(box)
        && stateOf(b.id) === "revealed" && overlaps(frame, boundsOf(b));
    }).sort(function (a, b) { return byId(a.id, b.id); });
  }

  // The ids a state change of `changed` touches: themselves and the overlapping boxes of their pages.
  function touched(changed, boxes) {
    var ids = {};
    (changed || []).forEach(function (c) {
      var frame = boundsOf(c);
      ids[c.id] = true;
      (boxes || []).forEach(function (b) {
        if (pageOf(b) === pageOf(c) && overlaps(frame, boundsOf(b))) { ids[b.id] = true; }
      });
    });
    return Object.keys(ids).map(Number).sort(byId);
  }

  // --- the mask form -----------------------------------------------

  // One outline as an absolute subpath, in fractions of the frame.
  function outline(box, frame) {
    function at(x, y) {
      return shapes.round4((x - frame.l) / (frame.w || 1)) + " "
        + shapes.round4((y - frame.t) / (frame.h || 1));
    }
    var g = geometryOf(box);
    if (Array.isArray(g.points)) {
      return g.points.map(function (p, i) {
        return (i ? "L" : "M") + at(p[0], p[1]);
      }).join(" ") + " Z";
    }
    var b = shapes.bounds(g);
    if (box.shape === "ellipse") {
      var rx = b.w / 2, ry = b.h / 2, cx = b.l + rx, cy = b.t + ry;
      var kx = KAPPA * rx, ky = KAPPA * ry;
      return "M" + at(cx + rx, cy)
        + " C" + at(cx + rx, cy + ky) + " " + at(cx + kx, cy + ry) + " " + at(cx, cy + ry)
        + " C" + at(cx - kx, cy + ry) + " " + at(cx - rx, cy + ky) + " " + at(cx - rx, cy)
        + " C" + at(cx - rx, cy - ky) + " " + at(cx - kx, cy - ry) + " " + at(cx, cy - ry)
        + " C" + at(cx + kx, cy - ry) + " " + at(cx + rx, cy - ky) + " " + at(cx + rx, cy)
        + " Z";
    }
    var corner = at(b.l, b.t).split(" "), far = at(b.l + b.w, b.t + b.h).split(" ");
    return "M" + corner[0] + " " + corner[1] + " H" + far[0] + " V" + far[1]
      + " H" + corner[0] + " Z";
  }

  function svgNode(name, attributes) {       // an element of the svg namespace, attributes only
    var node = document.createElementNS(SVG, name);
    Object.keys(attributes).forEach(function (k) { node.setAttribute(k, attributes[k]); });
    return node;
  }

  // The shape's svg: a <mask> of its own (the white outline, a black path per hole) over the fill
  // path of the outline, so overlapping holes never cancel and nothing paints outside the shape.
  function maskSvg(box, holes, fillClass) {
    var frame = boundsOf(box), d = outline(box, frame), id = "hubMask" + (masks += 1);
    var svg = svgNode("svg", { viewBox: "0 0 1 1", preserveAspectRatio: "none", "class": "hub-box-shape" });
    var mask = svgNode("mask", { id: id, maskUnits: "userSpaceOnUse", x: "0", y: "0", width: "1", height: "1" });
    mask.appendChild(svgNode("path", { fill: "#fff", d: d }));
    (holes || []).forEach(function (hole) {
      mask.appendChild(svgNode("path", { fill: "#000", d: outline(hole, frame) }));
    });
    svg.appendChild(svgNode("defs", {})).appendChild(mask);
    svg.appendChild(svgNode("path", { "class": fillClass, d: d, mask: "url(#" + id + ")" }));
    return svg;
  }

  function maskElement(box, holes, colour, groupSize) {
    var div = shapes.element(box, colour, groupSize), old = div.querySelector("svg");
    div.classList.add("hub-box-holed");
    if (old) { div.removeChild(old); }
    div.insertBefore(maskSvg(box, holes, "hub-box-fill hub-box-mask-fill"), div.firstChild);
    return div;
  }

  function boxElement(box, boxes, stateOf, colour, groupSize, studying) {
    var holes = studying && stateOf(box.id) !== "revealed" ? holesOf(box, boxes, stateOf) : [];
    return holes.length ? maskElement(box, holes, colour, groupSize) : shapes.element(box, colour, groupSize);
  }

  window.hubBoxOrder = Object.freeze({
    holesOf: holesOf, touched: touched,
    maskElement: maskElement, boxElement: boxElement
  });
})();
