// rooms/anki/www/cardframe.js — the page's side of the card frame: the frame in which a card's own
// HTML and scripts are shown (www/frame/boot.js runs inside it), and the talk with it.
//
// The frame is shut off from the room and from the internet (app/core/cardframe.py), so the page
// hands everything in: Anki's own reviewer script and style once, then each card, then the pictures
// and sounds the frame asks for by name, each fetched here with the login and passed on as data.
//
// Whatever comes back out of the frame may have been written by a card's script, so none of it is
// trusted: a message is one of a few plain words, each checked here, and none is ever shown as
// markup or used as an address without the user seeing it.

import { dark, h } from "/anki/www/ui.js";

const AT_ONCE = 6;               // files fetched at the same time
const NAMES_MAX = 400;           // files one card may ask for
const SEEN_AS = { ".js": "text/javascript", ".css": "text/css" };   // the room sends these as plain text

async function text(path) {
    const response = await fetch(path, { credentials: "same-origin" });
    if (!response.ok) {
        throw new Error("the card frame's files are missing");
    }
    return response.text();
}

async function fetched(name) {
    // a card may write a name as an address ("a%20b.jpg") or as it is ("a b.jpg")
    const tries = [name];
    try {
        if (decodeURIComponent(name) !== name) {
            tries.push(decodeURIComponent(name));
        }
    } catch (odd) {
        // a lone % is part of the name
    }
    for (const candidate of tries) {
        try {
            const response = await fetch("/anki/api/media/" + encodeURIComponent(candidate), { credentials: "same-origin" });
            if (response.ok) {
                const blob = await response.blob();
                const again = SEEN_AS[(/\.[a-z0-9]+$/i.exec(candidate) || [""])[0].toLowerCase()];
                return again ? new Blob([blob], { type: again }) : blob;
            }
        } catch (offline) {
            return null;
        }
    }
    return null;
}

export class CardFrame {
    // `on`: what the frame may ask of the page: flip(), ease(n), key(name), link(url), quiet(),
    // broken(), and shown(held) once a card stands (held: scripts of the card that were not run).
    // `scripts`: the user's switch, as the room's state says it.
    constructor(holder, on, scripts) {
        this.holder = holder;
        this.on = on;
        this.scripts = Boolean(scripts);
        this.ready = false;
        this.current = null;         // what is shown now (shown again when the frame starts anew)
        this.seq = 0;
        this.asked = 0;
        this.typing = new Map();     // questions for the typed text -> who waits
        this.queue = [];
        this.busy = 0;
        this.alive = 0;              // the last question "are you there" that was answered
        this.rebuilt = 0;
        this.heard = this.heard.bind(this);
        window.addEventListener("message", this.heard);
        this.build();
    }

    build() {
        this.ready = false;
        this.frame = h("iframe", {
            class: "ak-card", title: "The card", sandbox: "allow-scripts", allow: "autoplay",
            referrerpolicy: "no-referrer", src: "/anki/frame",
        });
        this.holder.append(this.frame);
    }

    // A card's script can send its own frame away (the page's policy stops that, and what is left
    // is an empty frame). So after a card is handed in, the frame is asked whether it is there; when
    // it does not say so, a new one is put in its place.
    watch() {
        const id = ++this.asked;
        this.tell({ kind: "ping", id });
        setTimeout(() => {
            if (this.alive < id && this.frame.isConnected && this.rebuilt < 5) {
                this.rebuilt += 1;
                this.frame.remove();
                this.build();
            }
        }, 4000);
    }

    close() {
        window.removeEventListener("message", this.heard);
        this.frame.remove();
    }

    tell(message) {
        // "*": a frame that belongs to no site cannot be named; what it may show is fixed by the page's policy
        if (this.frame.contentWindow) {
            this.frame.contentWindow.postMessage(message, "*");
        }
    }

    heard(event) {
        const message = event.data;
        if (event.source !== this.frame.contentWindow || !message || typeof message !== "object") {
            return;
        }
        if (message.kind === "hello") {
            this.ready = false;
            this.equip();
        } else if (message.kind === "pong" && Number.isInteger(message.id)) {
            this.alive = Math.max(this.alive, message.id);
        } else if (message.kind === "shown" && message.seq === this.seq) {
            if (this.on.shown) {
                this.on.shown(Number(message.held) || 0);
            }
        } else if (message.kind === "ready") {
            this.ready = true;
            if (this.current) {
                this.tell(this.current);
            }
        } else if (message.kind === "media" && Array.isArray(message.names)) {
            for (const name of message.names.slice(0, NAMES_MAX)) {
                if (typeof name === "string" && name.length <= 1000) {
                    this.queue.push(name);
                }
            }
            this.pump();
        } else if (message.kind === "typed" && this.typing.has(message.id)) {
            this.typing.get(message.id)(String(message.text || "").slice(0, 2000));
            this.typing.delete(message.id);
        } else if (message.kind === "flip") {
            this.on.flip();
        } else if (message.kind === "ease" && [1, 2, 3, 4].includes(message.ease)) {
            this.on.ease(message.ease);
        } else if (message.kind === "key" && typeof message.key === "string") {
            this.on.key(message.key);
        } else if (message.kind === "link" && typeof message.url === "string" && /^https?:\/\//i.test(message.url)) {
            this.on.link(message.url.slice(0, 2000));
        } else if (message.kind === "quiet") {
            this.on.quiet();
        }
    }

    async equip() {
        try {
            const [js, css] = await Promise.all([text("/anki/frame/kit.js"), text("/anki/frame/kit.css")]);
            this.tell({ kind: "kit", js, css, scripts: this.scripts });
        } catch (missing) {
            this.on.broken();
        }
    }

    // Fetch the files the frame asked for, a few at a time, and hand each in.
    pump() {
        while (this.busy < AT_ONCE && this.queue.length) {
            const name = this.queue.shift();
            this.busy += 1;
            fetched(name).then((blob) => {
                this.tell({ kind: "media", name, blob });
                this.busy -= 1;
                this.pump();
            });
        }
    }

    // Show one side of a card: `card` as the room's API gave it, `side` "q" or "a", `html` that
    // side's HTML. The other side's HTML goes along with a question, so that its pictures are there
    // when the card is turned.
    show(card, side, html, autoplay) {
        this.seq += 1;
        this.current = {
            kind: "show", seq: this.seq, side, html, next: side === "q" ? card.answer : "", ord: card.ord,
            flag: card.flag, marked: card.marked, sounds: card.sounds, replayq: card.replayq,
            autoplay: Boolean(autoplay), night: dark(),
        };
        if (this.ready) {
            this.tell(this.current);
            this.watch();
        }
    }

    // The text typed into the card's answer box ("" when the frame does not say within a moment).
    typed() {
        return new Promise((done) => {
            const id = ++this.asked;
            this.typing.set(id, done);
            this.tell({ kind: "typed", id });
            setTimeout(() => {
                if (this.typing.delete(id)) {
                    done("");
                }
            }, 800);
        });
    }

    // Change the flag and the mark drawn over the card, without showing it anew.
    signs(flag, marked) {
        if (this.current) {
            this.current.flag = flag;
            this.current.marked = marked;
        }
        this.tell({ kind: "signs", flag, marked });
    }

    replay() { this.tell({ kind: "replay" }); }
    stop() { this.tell({ kind: "stop" }); }
}
