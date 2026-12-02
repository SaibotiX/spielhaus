// rooms/anki/www/views/study.js — studying a deck: the card on top of Anki's own queue in the card
// frame, the button that turns it, the four answers with the time each would bring the card back
// (as Anki's scheduler says it), and the reviewer's menu. The keys are the desktop program's.

import { Refusal, get, patient, post } from "/anki/www/api.js";
import { report } from "/anki/www/app.js";
import { CardFrame } from "/anki/www/cardframe.js";
import { confirm, fill, h, menu, news, prompt } from "/anki/www/ui.js";

const FLAGS = ["No flag", "Red", "Orange", "Green", "Blue", "Pink", "Turquoise", "Purple"];
const EASE_CLASS = ["", "ak-again", "ak-hard", "ak-good", "ak-easy"];
const FROM_CARD = new Set([" ", "Enter", "1", "2", "3", "4", "r"]);      // keys a card may pass on

let deck = 0;
let now = null;                  // the room's last answer: the card on top, or that the deck is finished
let side = "q";
let since = 0;                   // when the question was shown
let waiting = false;             // a call is under way: keys and buttons wait
let quiet = false;               // the browser refused to start a sound by itself
let frame = null;
let parts = {};
let again = 0;                   // the timer that looks again when learning cards are due

const card = () => (now && !now.done ? now.card : null);

function counts() {
    const active = card() ? card().queue : "";
    return ["new", "learn", "review"].map((kind) =>
        h("span", { class: "ak-count ak-" + kind + (kind === active ? " ak-active" : "") }, String(now.counts[kind])));
}

function drawTop() {
    fill(parts.top,
        h("a", { class: "ak-quiet", href: "/anki/" }, "‹ Decks"),
        h("span", { class: "ak-study-deck" }, now.deck.name.split("::").pop()),
        h("span", { class: "ak-study-counts" }, counts()),
        now.undo ? h("button", { class: "ak-quiet", onclick: undo, title: "Undo (U)" }, "Undo") : null,
        card() ? h("button", { class: "ak-quiet", onclick: edit, title: "Edit the note (E)" }, "Edit") : null,
        card() ? parts.more : null);
}

function drawBottom() {
    const current = card();
    if (!current) {
        fill(parts.bottom);
    } else if (side === "q") {
        fill(parts.bottom, h("button", { class: "ak-button ak-primary ak-show", onclick: flip }, "Show answer"));
    } else {
        fill(parts.bottom, current.buttons.map((button) =>
            h("button", { class: "ak-button ak-ease " + EASE_CLASS[button.ease], onclick: () => rate(button.ease), title: "Key " + button.ease },
                h("span", { class: "ak-ease-due" }, button.due), h("span", { class: "ak-ease-name" }, button.name))));
    }
    parts.hint.hidden = !quiet;
}

function finished() {
    const done = now.finished;
    const lines = [h("h2", { class: "ak-done-title" }, "Congratulations! You have finished this deck for now.")];
    clearTimeout(again);
    if (done.learn_remaining) {
        const minutes = Math.max(1, Math.round(done.secs_until_next_learn / 60));
        lines.push(h("p", {}, done.learn_remaining + " card(s) you are learning come back in about " + minutes + " minute(s). This page shows them then."));
        again = setTimeout(() => refresh().catch(report), Math.min(done.secs_until_next_learn + 2, 3600) * 1000);
    }
    if (done.review_remaining) {
        lines.push(h("p", {}, "More cards are due for review, but today's limit of reviews is reached (the deck's options hold it)."));
    }
    if (done.new_remaining) {
        lines.push(h("p", {}, "There are more new cards, but today's limit of new cards is reached (the deck's options hold it)."));
    }
    if (done.buried_by_scheduler || done.buried_by_hand) {
        lines.push(h("p", {}, "Some cards of this deck are buried until tomorrow. ",
            h("button", { class: "ak-button", onclick: () => call("study/unbury", { mode: "all" }) }, "Unbury them")));
    }
    lines.push(h("p", {}, h("a", { class: "ak-button ak-primary", href: "/anki/" }, "Back to the decks")));
    fill(parts.done, lines);
}

// Take the room's answer: show its card's question, or that the deck is finished.
function take(answer) {
    now = answer;
    side = "q";
    const current = card();
    parts.stage.hidden = !current;
    parts.done.hidden = Boolean(current);
    if (current) {
        clearTimeout(again);
        since = performance.now();
        frame.show(current, "q", current.question, current.autoplay);
    } else {
        frame.stop();
        finished();
    }
    drawTop();
    drawBottom();
    parts.focus.focus({ preventScroll: true });
    if (answer.stale) {
        news("This card was answered somewhere else meanwhile; here is the one that is on top now.");
    }
}

// Do one of the room's study calls and take its answer; one at a time.
async function call(path, body) {
    if (waiting) {
        return null;
    }
    waiting = true;
    try {
        const answer = await patient(() => post(path, body));
        if (answer.said) {
            news(answer.said);
        }
        take(answer);
        return answer;
    } catch (error) {
        report(error);
        if (error instanceof Refusal && error.status === 404) {
            await refresh().catch(() => {});
        }
        return null;
    } finally {
        waiting = false;
    }
}

async function refresh() {
    take(await patient(() => get("study/card")));
}

async function flip() {
    const current = card();
    if (!current || side !== "q" || waiting) {
        return;
    }
    let html = current.answer;
    if (current.typing) {
        waiting = true;
        try {
            const answer = await post("study/answer", { card: current.id, typed: await frame.typed() });
            if (answer.stale) {
                take(answer);
                return;
            }
            html = answer.answer;
        } catch (error) {
            report(error);
            return;
        } finally {
            waiting = false;
        }
    }
    side = "a";
    frame.show(current, "a", html, current.autoplay);
    drawBottom();
}

async function rate(ease) {
    const current = card();
    if (!current || side !== "a") {
        return;
    }
    const answer = await call("study/rate", { card: current.id, ease, taken: Math.round(performance.now() - since) });
    if (answer && answer.leech) {
        news("That card was a leech: it keeps being forgotten." + (answer.suspended ? " It has been suspended." : ""));
    }
}

function act(action, value) {
    const current = card();
    return current ? call("study/act", value === undefined ? { card: current.id, action } : { card: current.id, action, value }) : null;
}

async function undo() {
    if (waiting) {
        return;
    }
    try {
        const done = await post("undo");
        news("Undone: " + done.undone);
        await refresh();
    } catch (error) {
        report(error);
    }
}

function edit() {
    if (card()) {
        window.location.assign("/anki/note/" + card().note + "?back=" + encodeURIComponent("/anki/study/" + deck));
    }
}

async function setDue() {
    const days = await prompt("Set the due date", "In how many days (3), or a range to pick from (3-7)", "1", "Set");
    if (days !== null && days.trim()) {
        await act("due", days.trim());
    }
}

async function deleteNote() {
    if (await confirm("Delete this note?", "The note and all of its cards are deleted, with what you learned of them. “Undo” brings them back until the next sync.", "Delete the note", true)) {
        await act("delete_note");
    }
}

// Flag or mark: the card stays as it is shown, only its two signs change.
async function sign(action, value) {
    const current = card();
    if (!current || waiting) {
        return;
    }
    waiting = true;
    try {
        const answer = await post("study/act", value === undefined ? { card: current.id, action } : { card: current.id, action, value });
        if (answer.card && answer.card.id === current.id) {
            current.flag = answer.card.flag;
            current.marked = answer.card.marked;
            frame.signs(current.flag, current.marked);
        } else {
            take(answer);
        }
    } catch (error) {
        report(error);
    } finally {
        waiting = false;
    }
}

function flags() {
    const current = card();
    menu(parts.more, [1, 2, 3, 4, 5, 6, 7].map((index) =>
        [(current.flag === index ? "✓ " : "") + FLAGS[index] + " (Ctrl+" + index + ")", () => sign("flag", index)]));
}

function more() {
    const current = card();
    menu(parts.more, [
        [current.flag ? "Flag: " + FLAGS[current.flag] + " …" : "Flag the card…", () => setTimeout(flags, 0)],
        [current.marked ? "Unmark the note (*)" : "Mark the note (*)", () => sign("mark")],
        null,
        ["Bury the card until tomorrow (-)", () => act("bury_card")],
        ["Bury the note until tomorrow (=)", () => act("bury_note")],
        ["Suspend the card (@)", () => act("suspend_card")],
        ["Suspend the note (!)", () => act("suspend_note")],
        ["Forget the card (new again)", () => act("forget")],
        ["Set the due date…", () => setDue().catch(report)],
        null,
        ["Replay the sound (R)", () => frame.replay()],
        ["The card's history (I)", () => window.location.assign("/anki/info/" + current.id)],
        ["The deck's options (O)", () => window.location.assign("/anki/options/" + now.deck.id)],
        ["Delete the note…", () => deleteNote().catch(report)],
    ]);
}

// A key: `fromCard` when the card frame passed it on (then only a few are taken).
function key(name, event) {
    if (!card() || document.querySelector("dialog[open]") || (event && event.target instanceof Element && /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName))) {
        return;
    }
    const plain = !event || !(event.ctrlKey || event.metaKey || event.altKey);
    let taken = true;
    if ((name === " " || name === "Enter") && plain) {
        if (event && event.target instanceof Element && event.target.closest("button, a")) {
            return;                                   // the button under the keyboard takes it itself
        }
        (side === "q" ? flip() : rate(3));
    } else if ("1234".includes(name) && name.length === 1 && plain) {
        if (side === "a") {
            rate(Number(name));
        }
    } else if (name === "r" && plain || name === "F5") {
        frame.replay();
    } else if (!event) {
        return;                                       // nothing else is taken from a card
    } else if ("1234567".includes(name) && name.length === 1 && event.ctrlKey) {
        sign("flag", Number(name));
    } else if (name === "u" && plain || name === "z" && (event.ctrlKey || event.metaKey)) {
        undo();
    } else if (!plain) {
        taken = false;
    } else if (name === "e") {
        edit();
    } else if (name === "*") {
        sign("mark");
    } else if (name === "-") {
        act("bury_card");
    } else if (name === "=") {
        act("bury_note");
    } else if (name === "@") {
        act("suspend_card");
    } else if (name === "!") {
        act("suspend_note");
    } else if (name === "i") {
        window.location.assign("/anki/info/" + card().id);
    } else if (name === "o") {
        window.location.assign("/anki/options/" + now.deck.id);
    } else if (name === "m") {
        more();
    } else {
        taken = false;
    }
    if (taken && event) {
        event.preventDefault();
    }
}

async function link(url) {
    if (await confirm("Open this address?", "The card wants to open: " + url, "Open it in a new tab", false)) {
        window.open(url, "_blank", "noopener,noreferrer");
    }
}

export async function open(holder, arg, state) {
    deck = Number(arg);
    parts = {
        top: h("div", { class: "ak-study-top" }),
        stage: h("div", { class: "ak-study-stage" }),
        done: h("div", { class: "ak-done", hidden: true }),
        bottom: h("div", { class: "ak-study-bottom" }),
        hint: h("p", { class: "ak-muted ak-hint", hidden: true }, "The browser lets no sound start by itself yet: press R or tap a play button."),
        held: h("p", { class: "ak-muted ak-hint", hidden: true }, "This card has scripts of its own; the room showed it without them. Whether cards may run scripts is your switch on the ",
            h("a", { class: "ak-link", href: "/anki/files#safety" }, "Files screen"), "."),
        more: h("button", { class: "ak-quiet", title: "More (M)", onclick: more }, "More ⋯"),
        focus: h("div", { class: "ak-focus", tabindex: "-1" }),
    };
    holder.classList.add("ak-study");
    fill(holder, parts.focus, parts.top, parts.stage, parts.done, parts.hint, parts.held, parts.bottom);
    if (!state.frame) {
        fill(holder, h("p", { class: "ak-error" }, "This build of Anki does not hold the files the room shows cards with."));
        return;
    }
    frame = new CardFrame(parts.stage, {
        flip, ease: (ease) => rate(ease), link: (url) => link(url).catch(report),
        key: (name) => { if (FROM_CARD.has(name)) { key(name, null); } },
        quiet: () => { quiet = true; drawBottom(); },
        broken: () => news("The card frame's files could not be fetched.", true),
        shown: (held) => { parts.held.hidden = !held || state.scripts; },
    }, state.scripts);
    document.addEventListener("keydown", (event) => key(event.key, event));
    // The browser starts no sound before the page was touched once; the first touch or key ends
    // that, and the hint about it goes away (only the hint: the button under the finger stays).
    for (const first of ["pointerdown", "keydown"]) {
        document.addEventListener(first, () => {
            quiet = false;
            parts.hint.hidden = true;
        }, true);
    }
    const first = await patient(() => post("study/open", { deck }));
    take(first);
}
