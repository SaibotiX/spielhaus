// rooms/anki/www/views/decks.js — the first screen: the decks as a tree, with what is due in each
// today (new, learning, to review), as Anki's own first screen shows them. A deck's name starts
// studying it; its menu holds what else can be done with it.

import { del, follow, get, patient, post, put } from "/anki/www/api.js";
import { report } from "/anki/www/app.js";
import { ago, confirm, fill, h, menu, news, prompt } from "/anki/www/ui.js";

const SYNC_AFTER = 300;          // seconds since the last sync before opening this screen syncs again
let root = null;

const count = (number, kind) => h("span", { class: "ak-count ak-" + kind + (number ? "" : " ak-none") }, String(number));

function row(deck, depth) {
    const fold = deck.children.length
        ? h("button", {
            class: "ak-fold", "aria-label": deck.collapsed ? "Show the decks inside" : "Hide the decks inside",
            "aria-expanded": String(!deck.collapsed),
            onclick: () => put("decks/" + deck.id, { collapsed: !deck.collapsed }).then(draw, report),
        }, deck.collapsed ? "▸" : "▾")
        : h("span", { class: "ak-fold ak-leaf" });
    const more = h("button", { class: "ak-more", "aria-label": "More for this deck" }, "⋯");
    more.addEventListener("click", () => menu(more, [
        ["Study", () => window.location.assign("/anki/study/" + deck.id)],
        ["Browse its cards", () => window.location.assign("/anki/browse?deck=" + deck.id)],
        ["Options", () => window.location.assign("/anki/options/" + deck.id)],
        null,
        ["Rename", () => rename(deck)],
        ["Export", () => window.location.assign("/anki/files?export=" + deck.id)],
        ["Delete", () => remove(deck)],
    ]));
    const line = h("div", { class: "ak-deck", data: { depth: String(Math.min(depth, 8)) } },
        fold,
        h("a", { class: "ak-deck-name", href: "/anki/study/" + deck.id }, deck.name, deck.filtered ? h("span", { class: "ak-tag" }, "filtered") : null),
        count(deck.new, "new"), count(deck.learn, "learn"), count(deck.review, "review"), more);
    const inside = deck.collapsed ? [] : deck.children.map((child) => row(child, depth + 1));
    return [line, ...inside];
}

async function rename(deck) {
    const name = await prompt("Rename the deck", "Its new name (A::B puts B inside A)", deck.name, "Rename");
    if (name !== null && name.trim() && name !== deck.name) {
        await put("decks/" + deck.id, { name: name.trim() }).then(draw, report);
    }
}

async function remove(deck) {
    try {
        const seen = await post("decks/" + deck.id + "/look");
        const what = "“" + seen.name + "” holds " + seen.cards + " card(s)" + (seen.decks > 1 ? " in " + seen.decks + " decks" : "")
            + ". Deleting it deletes them, with what you learned of them. After the next sync they are gone from AnkiWeb and your other devices too.";
        if (await confirm("Delete this deck?", what, "Delete the deck", true)) {
            const done = await del("decks/" + deck.id, { ticket: seen.ticket });
            news("The deck is deleted (" + done.cards + " card(s)). “Undo” brings it back until the next sync.");
            await draw();
        }
    } catch (error) {
        report(error);
    }
}

async function add() {
    const name = await prompt("A new deck", "Its name (A::B makes B inside A)", "", "Make the deck");
    if (name !== null && name.trim()) {
        await post("decks", { name: name.trim() }).then(draw, report);
    }
}

async function undo() {
    try {
        const done = await post("undo");
        news("Undone: " + done.undone);
        await draw();
    } catch (error) {
        report(error);
    }
}

async function draw() {
    const tree = await patient(() => get("decks"));
    const sync = await get("sync");
    const head = h("div", { class: "ak-deck ak-deck-head" }, h("span", { class: "ak-fold ak-leaf" }),
        h("span", { class: "ak-deck-name" }, "Deck"),
        h("span", { class: "ak-count ak-new" }, "New"), h("span", { class: "ak-count ak-learn" }, "Learn"),
        h("span", { class: "ak-count ak-review" }, "Due"), h("span", { class: "ak-more ak-leaf" }));
    const list = tree.decks.length
        ? [head, ...tree.decks.flatMap((deck) => row(deck, 0))]
        : [h("p", { class: "ak-muted" }, "The collection has no deck yet. Sign in on the Sync screen to fetch yours from AnkiWeb, import a deck package on the Files screen, or make a deck here.")];
    let synced = "Not signed in to AnkiWeb.";
    if (sync.signed_in) {
        synced = sync.full ? "AnkiWeb and the room cannot be merged; choose on the Sync screen."
            : "Synced with AnkiWeb " + ago(sync.last) + ".";
    }
    fill(root,
        h("section", { class: "ak-panel" }, list),
        h("p", { class: "ak-studied" }, tree.studied),
        h("div", { class: "ak-row" },
            h("button", { class: "ak-button", onclick: () => add().catch(report) }, "New deck"),
            tree.undo ? h("button", { class: "ak-button", onclick: undo }, "Undo: " + tree.undo) : null,
            h("a", { class: "ak-button", href: "/anki/sync" }, "Sync"),
            h("span", { class: "ak-muted ak-grow" + (sync.full ? " ak-warn" : "") }, synced)));
    return sync;
}

export async function open(holder) {
    root = holder;
    const sync = await draw();
    // As Anki does when it is opened: fetch what the other devices did since the last sync.
    if (sync.signed_in && sync.auto && !sync.full && !sync.job && Date.now() / 1000 - sync.last > SYNC_AFTER) {
        try {
            const started = await post("sync/run");
            await follow(started.job, null, false);
            await draw();
        } catch (error) {
            news("The sync did not go through: " + error.message, true);
            await draw().catch(() => {});
        }
    }
}
