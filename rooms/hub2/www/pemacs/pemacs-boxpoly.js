// rooms/hub2/www/pemacs/pemacs-boxpoly.js — the free shape drawn corner by corner and the circle from its centre.
// API: window.hubBoxPoly (frozen)
//   attach({host, makeBox}) -> {addCorner(layer, key, point, event), closeShape() -> bool, dropPoly() -> bool, active() -> bool}
//     a tap adds a corner; a tap near the first corner (12 px mouse, 22 px touch) with 3+ corners or the 100th corner closes the
//     shape through makeBox(key, "polygon", geometry); reads host.rotation(key), host.onCorners(n)
//   circleOf(centre, point, width, height, rotation) -> {l, t, w, h}: equal radius in pixels on both axes (stored as an ellipse)
// Reads: window.hubShapes, the page. Posts nothing. createElementNS with attributes, style-property percent writes. ES2017.

(function () {
  "use strict";
  var shapes = window.hubShapes;
  var SVG = "http://www.w3.org/2000/svg";

  function svgNode(name, attributes) {      // an element of the svg namespace, attributes only
    var node = document.createElementNS(SVG, name);
    Object.keys(attributes).forEach(function (k) { node.setAttribute(k, attributes[k]); });
    return node;
  }
  function distance(a, b) { return Math.hypot(b[0] - a[0], b[1] - a[1]); }

  // --- the shape by corners ----------------------------------------------

  function attach(options) {
    var host = options.host, makeBox = options.makeBox;
    var poly = null;             // the shape by corners in progress
    function tell(n) { if (typeof host.onCorners === "function") { host.onCorners(n); } }
    function dropPoly() {
      if (!poly) { return false; }
      poly.corners.forEach(function (node) { node.remove(); });
      poly.draft.remove();
      poly = null;
      tell(0);
      return true;
    }
    function closeShape() {
      if (!poly || poly.points.length < 3) { return false; }
      var key = poly.key;
      var geometry = shapes.normalize("polygon", { points: poly.points });
      dropPoly();
      if (geometry) { makeBox(key, "polygon", geometry); }
      return true;
    }
    function addCorner(layer, key, point, event) {
      if (poly && poly.layer !== layer && !poly.layer.isConnected && poly.key === key) {   // the page drawn again (a
        poly.corners.concat([poly.draft]).forEach(function (node) { layer.appendChild(node); });   // resize, row 2's Cancel
        poly.layer = layer;                                                 // Shape): the shape moves to its new layer
      }
      if (poly && poly.layer !== layer) { dropPoly(); }
      if (poly && poly.points.length >= 3) {
        var rect = layer.getBoundingClientRect();
        var first = shapes.toRotated(poly.points[0][0], poly.points[0][1], host.rotation(key));
        var near = event.pointerType === "touch" || event.pointerType === "pen" ? shapes.CLOSE_PX_TOUCH : shapes.CLOSE_PX;
        if (distance([rect.left + first[0] * rect.width, rect.top
          + first[1] * rect.height], [event.clientX, event.clientY]) <= near) {
          closeShape();
          return;
        }
      }
      if (!poly) {
        var draft = document.createElement("div");
        draft.className = "hub-box-draft";
        shapes.place(draft, { geometry: { l: 0, t: 0, w: 1, h: 1 } });
        var svg = svgNode("svg", { viewBox: "0 0 1 1", preserveAspectRatio: "none", "class": "hub-box-shape" });
        var line = svgNode("polyline", { fill: "none", stroke: "currentColor", "stroke-width": "2",
          "vector-effect": "non-scaling-stroke" });
        svg.appendChild(line);
        draft.appendChild(svg);
        layer.appendChild(draft);
        poly = { layer: layer, key: key, points: [], corners: [], draft: draft, line: line };
      }
      var corner = document.createElement("div");
      corner.className = "hub-box-corner";
      corner.style.left = shapes.round4(point[0] * 100) + "%";
      corner.style.top = shapes.round4(point[1] * 100) + "%";
      layer.appendChild(corner);
      poly.points.push([shapes.round4(point[0]), shapes.round4(point[1])]);
      poly.corners.push(corner);
      poly.line.setAttribute("points", poly.points.map(function (p) { return p[0] + "," + p[1]; }).join(" "));
      tell(poly.points.length);
      if (poly.points.length >= shapes.MAX_POINTS) { closeShape(); }
    }
    return Object.freeze({ addCorner: addCorner, closeShape: closeShape, dropPoly: dropPoly,
      active: function () { return !!poly; } });
  }

  // --- the circle --------------------------------------------------------------------------------

  // The bounds of the circle around `centre` through `point` (unrotated fractions); width and height are
  // the layer's pixels as shown, so a turned page swaps them.
  function circleOf(centre, point, width, height, rotation) {
    var turned = ((Number(rotation) || 0) % 180 + 180) % 180 !== 0;
    var w = Number(turned ? height : width) || 1, h = Number(turned ? width : height) || 1;
    var r = Math.hypot((point[0] - centre[0]) * w, (point[1] - centre[1]) * h);
    return { l: centre[0] - r / w, t: centre[1] - r / h, w: 2 * r / w, h: 2 * r / h };
  }

  window.hubBoxPoly = Object.freeze({ attach: attach, circleOf: circleOf });
})();
