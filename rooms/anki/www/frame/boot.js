// rooms/anki/www/frame/boot.js — runs INSIDE the card frame, the one document where a card's own
// HTML is shown. The server writes this file into the frame's document (app/core/cardframe.py); it
// is the only script the frame starts with.
//
// The frame is shut off: it belongs to no site, has no cookie, and can load and send nothing at all.
// So everything comes in as messages from the page around it (www/cardframe.js): first Anki's own
// reviewer script and style (the same files the desktop program shows cards with), then each card,
// then the pictures and sounds the card names, as data. This file takes those messages, puts the
// files in where the card names them, and lets Anki's own script show the card. Back to the page go
// only a few plain words (show the answer, a rating, the typed text, a link, which files are
// wanted); the page checks each of them itself and trusts none.
//
// Whether a card's own scripts run is the user's switch. While it is off, the frame's policy runs
// no script but this one and Anki's reviewer, and this file takes the scripts and click handlers
// out of a card before it is shown (and says how many there were). What the room itself puts into
// a card for Anki (the play button, the box for a typed answer, the masks of an image occlusion)
// keeps working, because this file does it then.
//
// This is the one file of the room that builds markup from text, because showing a card's HTML is
// its whole job. It may, because of where it runs: nothing in here reaches anything of the room.
"use strict";
(function () {
    const page = window.parent;
    const say = (message) => page.postMessage(message, "*");
    const urls = new Map();          // a media file's name -> its address in here ("" = there is none)
    const waiting = new Map();       // a name asked for -> who waits for it
    const MEDIA_WAIT = 20000;        // ms before a file that did not come counts as missing
    const VIDEO = /\.(mp4|m4v|webm|ogv|mov|mkv)$/i;
    const PLAY = /pycmd\(\s*['"](play:[qa]:\d{1,3})['"]\s*\)/;
    let equipped = false;
    let scripts = false;             // may a card's own scripts run (the user's switch)
    let shown = 0;                   // counts the cards shown: an older one's late parts are dropped
    let sounds = { q: [], a: [] };
    let side = "q";
    let replayQuestion = true;

    // --- what a card's script must not find ------------------------------------------------------
    // The frame's policy stops every usual way of sending something out. Two ways it does not
    // govern are taken away here, before any other script runs: connections between browsers
    // (which talk to a server of the script's choosing first) and WebTransport. A script cannot
    // get them back: it has no second window to take them from (a frame inside this one would be
    // a stranger to it).
    for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection", "RTCDataChannel", "RTCIceTransport", "WebTransport"]) {
        try { Object.defineProperty(window, name, { value: undefined, writable: false, configurable: false }); } catch (e) { /* not there */ }
    }

    // --- what a card's script may expect to be there ---------------------------------------------
    // A document of no site has no storage; a card that keeps something between its two sides
    // (a quiz's choice) gets one that lasts as long as this frame.
    function memory() {
        const kept = new Map();
        return {
            getItem: (key) => (kept.has(String(key)) ? kept.get(String(key)) : null),
            setItem: (key, value) => { kept.set(String(key), String(value)); },
            removeItem: (key) => { kept.delete(String(key)); },
            clear: () => kept.clear(),
            key: (index) => Array.from(kept.keys())[index] ?? null,
            get length() { return kept.size; },
        };
    }
    for (const name of ["localStorage", "sessionStorage"]) {
        try {
            void window[name].length;
        } catch (refused) {
            try { Object.defineProperty(window, name, { value: memory(), configurable: true }); } catch (e) { /* stays refused */ }
        }
    }

    // The desktop program's bridge: a card's button says pycmd("ans") or pycmd("ease3"), a play
    // button pycmd("play:q:0"). Everything else the desktop knows is not passed on.
    window.pycmd = window.bridgeCommand = function (command, callback) {
        command = String(command);
        const play = /^play:([qa]):(\d{1,3})$/.exec(command);
        if (command === "ans") {
            say({ kind: "flip" });
        } else if (/^ease[1-4]$/.test(command)) {
            say({ kind: "ease", ease: Number(command[4]) });
        } else if (play) {
            const tag = (sounds[play[1]] || [])[Number(play[2])];
            if (tag) { player.play([tag]); }
        }
        if (typeof callback === "function") { setTimeout(() => callback(null), 0); }
        return false;
    };

    // --- the card's pictures and sounds ---------------------------------------------------------
    function isName(value) {
        const text = (value || "").trim();
        return text !== "" && !/^[#/\\]/.test(text) && !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(text);
    }

    // Ask the page for the files not asked for yet; done when every one of `names` is known.
    function want(names) {
        const asked = [];
        const all = names.map((name) => {
            if (urls.has(name)) { return null; }
            if (!waiting.has(name)) { waiting.set(name, []); asked.push(name); }
            return new Promise((done) => waiting.get(name).push(done));
        }).filter(Boolean);
        if (asked.length) {
            say({ kind: "media", names: asked });
            setTimeout(() => asked.forEach((name) => arrived(name, null)), MEDIA_WAIT);
        }
        return Promise.all(all);
    }

    function arrived(name, blob) {
        if (!waiting.has(name)) { return; }
        urls.set(name, blob instanceof Blob ? URL.createObjectURL(blob) : "");
        const waiters = waiting.get(name);
        waiting.delete(name);
        waiters.forEach((done) => done());
    }

    const one = (name) => want([name]).then(() => urls.get(name) || "");
    const CSS_URL = /url\(\s*(?:"([^"]*)"|'([^']*)'|([^)"'\s]+))\s*\)/g;
    const cssNames = (text) => Array.from(text.matchAll(CSS_URL), (m) => m[1] ?? m[2] ?? m[3]).filter(isName);
    const cssPlaced = (text) => text.replace(CSS_URL, (whole, a, b, c) => {
        const name = a ?? b ?? c;
        return isName(name) && urls.get(name.trim()) ? 'url("' + urls.get(name.trim()) + '")' : whole;
    });
    const NAMED = ["src", "poster", "background", "data", "href", "xlink:href"];
    const HOLDS = "[src],[poster],[background],object[data],link[href],image,use";

    // Take out of a parsed card what has no place in one: how many scripts were held back.
    // Always: what sends the frame elsewhere or makes the browser connect ahead (meta, base, every
    // link but a style sheet of the collection's own). While the user's switch is off, also every
    // script and click handler, and every address that points outside the collection: a card is
    // then text, pictures and sound, and nothing in it can make the browser call anybody. A link
    // to a web page stays as a mark; a click on it asks the user (see the click handler below).
    // The room's own play button loses its handler too and gets a mark this file knows instead.
    const ADDRESSED = /^(href|src|action|formaction|xlink:href|poster|background|data|ping|manifest)$/;
    function cleaned(content) {
        let held = 0;
        for (const node of content.querySelectorAll("meta, base, link")) {
            const ownSheet = node.localName === "link" && /(^|\s)stylesheet(\s|$)/i.test(node.getAttribute("rel") || "")
                && isName(node.getAttribute("href"));
            if (!ownSheet) { node.remove(); }
        }
        if (scripts) { return 0; }
        for (const node of content.querySelectorAll("script, iframe, object, embed")) {
            held += node.localName === "script" ? 1 : 0;
            node.remove();
        }
        for (const node of content.querySelectorAll("*")) {
            for (const attribute of Array.from(node.attributes)) {
                const name = attribute.name.toLowerCase();
                const value = attribute.value;
                if (name.startsWith("on")) {
                    const play = PLAY.exec(value);
                    if (play && node.classList.contains("soundLink")) {
                        node.dataset.akPlay = play[1];
                    } else if (node.id !== "typeans") {
                        held += 1;
                    }
                    node.removeAttribute(attribute.name);
                } else if (name === "srcset" || name === "imagesrcset") {
                    node.removeAttribute(attribute.name);
                } else if (ADDRESSED.test(name) && !isName(value) && !/^\s*(#|data:|blob:)/i.test(value)) {
                    held += /^\s*javascript:/i.test(value) ? 1 : 0;
                    if (name === "href" && node.localName === "a" && /^\s*https?:\/\//i.test(value)) {
                        node.dataset.akLink = value.trim();
                        node.setAttribute("href", "#");
                    } else {
                        node.removeAttribute(attribute.name);
                    }
                }
            }
        }
        return held;
    }

    // A card's HTML with every file it names put in: [the HTML, how many scripts were held back].
    // The HTML is parsed into a holder that runs and loads nothing, the names are collected and
    // fetched, then the holder is written out again.
    async function placed(html) {
        if (!html) { return ["", 0]; }
        const holder = document.createElement("template");
        holder.innerHTML = html;
        const held = cleaned(holder.content);
        const refs = [];
        const names = new Set();
        for (const node of holder.content.querySelectorAll(HOLDS)) {
            for (const attribute of NAMED) {
                const value = node.getAttribute(attribute);
                if (value !== null && isName(value) && !(attribute === "href" && node.localName === "a")) {
                    refs.push([node, attribute, value.trim()]);
                    names.add(value.trim());
                }
            }
        }
        const styled = Array.from(holder.content.querySelectorAll("style"));
        const inline = Array.from(holder.content.querySelectorAll("[style]"));
        styled.forEach((node) => cssNames(node.textContent).forEach((name) => names.add(name.trim())));
        inline.forEach((node) => cssNames(node.getAttribute("style")).forEach((name) => names.add(name.trim())));
        await want(Array.from(names));
        for (const [node, attribute, name] of refs) {
            if (urls.get(name)) { node.setAttribute(attribute, urls.get(name)); }
        }
        styled.forEach((node) => { node.textContent = cssPlaced(node.textContent); });
        inline.forEach((node) => node.setAttribute("style", cssPlaced(node.getAttribute("style"))));
        return [holder.innerHTML, held];
    }

    // What a card's script names after the card is shown (it sets a picture's address, say).
    function watch() {
        const fix = (node) => {
            if (node.nodeType !== 1) { return; }
            for (const attribute of ["src", "poster"]) {
                const value = node.getAttribute(attribute);
                if (value !== null && isName(value)) {
                    one(value.trim()).then((url) => { if (url && node.getAttribute(attribute) === value) { node.setAttribute(attribute, url); } });
                }
            }
        };
        new MutationObserver((changes) => {
            for (const change of changes) {
                if (change.type === "attributes") { fix(change.target); }
                change.addedNodes.forEach((node) => {
                    fix(node);
                    if (node.nodeType === 1) { node.querySelectorAll("[src],[poster]").forEach(fix); }
                });
            }
        }).observe(document.getElementById("qa"), { subtree: true, childList: true, attributes: true, attributeFilter: ["src", "poster"] });
    }

    // --- sound ----------------------------------------------------------------------------------
    const player = {
        queue: [],
        audio: new Audio(),
        screen: null,
        play(tags) {
            this.stop();
            this.queue = tags.slice();
            this.next();
        },
        async next() {
            const tag = this.queue.shift();
            if (!tag) { return; }
            const turn = this.queue;
            if (tag.kind === "speech") { this.speak(tag); return; }
            const url = await one(String(tag.file));
            if (turn !== this.queue) { return; }              // stopped or replaced meanwhile
            if (!url) { this.next(); return; }
            const element = VIDEO.test(tag.file) ? this.film() : this.audio;
            element.onended = element.onerror = () => { this.hide(); this.next(); };
            element.src = url;
            element.play().catch((refused) => {
                // the browser lets no sound start before the page was touched once
                if (refused && refused.name === "NotAllowedError") { this.queue = []; say({ kind: "quiet" }); }
            });
        },
        speak(tag) {
            if (!("speechSynthesis" in window)) { this.next(); return; }
            const words = new SpeechSynthesisUtterance(String(tag.text || ""));
            if (tag.lang) { words.lang = String(tag.lang).replace("_", "-"); }
            if (tag.speed) { words.rate = Number(tag.speed) || 1; }
            words.onend = words.onerror = () => this.next();
            window.speechSynthesis.speak(words);
        },
        film() {
            if (!this.screen) {
                this.screen = document.createElement("video");
                this.screen.controls = true;
                this.screen.style.cssText = "position:fixed;left:0;right:0;bottom:0;margin:auto;max-width:100%;max-height:60vh;background:#000;z-index:9";
            }
            document.body.appendChild(this.screen);
            return this.screen;
        },
        hide() {
            if (this.screen && this.screen.parentNode) { this.screen.pause(); this.screen.remove(); }
        },
        stop() {
            this.queue = [];
            this.audio.pause();
            this.hide();
            if ("speechSynthesis" in window) { window.speechSynthesis.cancel(); }
        },
    };

    function replay() {
        player.play(side === "q" ? sounds.q : (replayQuestion ? sounds.q.concat(sounds.a) : sounds.a));
    }

    // --- showing a card -------------------------------------------------------------------------
    const system = /windows/i.test(navigator.userAgent) ? "isWin" : /mac/i.test(navigator.userAgent) ? "isMac" : "isLin";

    async function show(message) {
        const mine = ++shown;
        const night = Boolean(message.night);
        document.documentElement.classList.toggle("night-mode", night);
        const body = "card card" + (Number(message.ord) + 1) + " " + system + (night ? " nightMode night_mode" : "");
        player.stop();
        const [[html, held], [next]] = await Promise.all([placed(String(message.html || "")), placed(String(message.next || ""))]);
        if (mine !== shown) { return; }
        side = message.side === "a" ? "a" : "q";
        sounds = { q: Array.isArray(message.sounds?.q) ? message.sounds.q : [], a: Array.isArray(message.sounds?.a) ? message.sounds.a : [] };
        replayQuestion = message.replayq !== false;
        if (side === "q") {
            window._showQuestion(html, next, body);
        } else {
            window._showAnswer(html, body);
        }
        window._drawFlag(Number(message.flag) || 0);
        window._drawMark(Boolean(message.marked));
        window._queueAction(() => {
            if (mine !== shown) { return; }
            // Anki's own image occlusion draws its masks from a script in the card
            if (!scripts && document.getElementById("image-occlusion-canvas") && window.anki?.imageOcclusion) {
                try { window.anki.imageOcclusion.setup(); } catch (odd) { /* shown without its masks */ }
            }
            say({ kind: "shown", seq: message.seq, side, held });
            if (message.autoplay) { player.play(sounds[side]); }
        });
    }

    // Anki's own reviewer script and style, handed in once; then the frame can show cards.
    function equip(message) {
        if (equipped) { return; }
        equipped = true;
        scripts = message.scripts === true;
        const style = document.createElement("style");
        style.textContent = String(message.css || "");
        document.head.appendChild(style);
        const script = document.createElement("script");
        script.onload = () => { watch(); say({ kind: "ready" }); };
        script.onerror = () => say({ kind: "broken" });
        script.src = URL.createObjectURL(new Blob([String(message.js || "")], { type: "text/javascript" }));
        document.head.appendChild(script);
    }

    window.addEventListener("message", (event) => {
        if (event.source !== page || !event.data || typeof event.data !== "object") { return; }
        const message = event.data;
        if (message.kind === "ping") {
            say({ kind: "pong", id: message.id });
        } else if (message.kind === "kit") {
            equip(message);
        } else if (message.kind === "media") {
            arrived(String(message.name), message.blob);
        } else if (!equipped || typeof window._showQuestion !== "function") {
            return;
        } else if (message.kind === "show") {
            show(message);
        } else if (message.kind === "typed") {
            say({ kind: "typed", id: message.id, text: String(window.getTypedAnswer() ?? "") });
        } else if (message.kind === "signs") {
            window._drawFlag(Number(message.flag) || 0);
            window._drawMark(Boolean(message.marked));
        } else if (message.kind === "replay") {
            replay();
        } else if (message.kind === "stop") {
            player.stop();
        }
    });

    // --- keys and links -------------------------------------------------------------------------
    // A key pressed while the card has the keyboard is told to the page, unless the card itself uses
    // it (a text box, a button, a player). Enter in the box for a typed answer turns the card.
    window.addEventListener("keydown", (event) => {
        const target = event.target;
        if (event.key === "Enter" && target instanceof Element && target.id === "typeans" && !scripts && !event.isComposing) {
            say({ kind: "flip" });
            return;
        }
        const own = target instanceof Element && (target.isContentEditable
            || /^(INPUT|TEXTAREA|SELECT|BUTTON|SUMMARY|A|AUDIO|VIDEO)$/.test(target.tagName));
        if (own || event.ctrlKey || event.altKey || event.metaKey || event.isComposing) { return; }
        if (event.key === " " || event.key === "Enter") { event.preventDefault(); }
        say({ kind: "key", key: String(event.key).slice(0, 12) });
    });

    // A click on the room's own play button; and a link out of a card, which is not followed in
    // here: the page asks the user and opens it itself.
    document.addEventListener("click", (event) => {
        const marked = event.target instanceof Element ? event.target.closest("[data-ak-play]") : null;
        if (marked) {
            event.preventDefault();
            window.pycmd(marked.dataset.akPlay);
            return;
        }
        const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
        if (!link) { return; }
        const href = (link.dataset.akLink || link.getAttribute("href") || "").trim();
        if (href.startsWith("#") || /^javascript:/i.test(href)) {
            if (href === "#") { event.preventDefault(); }
            return;
        }
        event.preventDefault();
        if (/^https?:\/\//i.test(href)) { say({ kind: "link", url: href.slice(0, 2000) }); }
    }, true);

    say({ kind: "hello" });
})();
