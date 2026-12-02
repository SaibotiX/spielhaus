// rooms/anki/www/views/browse.js — looking through the collection: a search in Anki's own search
// language, the hits as rows that Anki itself writes (as its desktop browser shows them), a look
// at a card, and the browser's actions on the chosen rows.

import { get, patient, post } from "/anki/www/api.js";
import { report } from "/anki/www/app.js";
import { CardFrame } from "/anki/www/cardframe.js";
import { confirm, fill, h, layer, menu, news, prompt } from "/anki/www/ui.js";

const PAGE = 50;
const FLAGS = ["No flag", "Red", "Orange", "Green", "Blue", "Pink", "Turquoise", "Purple"];

let parts = {};
let notes = null;                // null: as the collection's own browser was left
let query = "";
let rows = [];
let total = 0;
let picked = new Set();
let decks = [];
let scripts = false;             // the user's switch: may a card's own scripts run

async function load(more) {
    const offset = more ? rows.length : 0;
    const asked = "browse?q=" + encodeURIComponent(query) + "&offset=" + offset + "&limit=" + PAGE
        + (notes === null ? "" : "&notes=" + (notes ? 1 : 0));
    const found = await patient(() => get(asked));
    notes = found.notes;
    total = found.total;
    rows = more ? rows.concat(found.rows) : found.rows;
    if (!more) {
        picked = new Set();
    }
    draw(found.columns);
}

function draw(columns) {
    const all = h("input", { type: "checkbox", class: "ak-check", "aria-label": "Choose every row shown" });
    all.checked = rows.length > 0 && picked.size === rows.length;
    all.addEventListener("change", () => { picked = new Set(all.checked ? rows.map((row) => row.id) : []); draw(columns); });
    const body = rows.map((row) => {
        const box = h("input", { type: "checkbox", class: "ak-check", "aria-label": "Choose this row" });
        box.checked = picked.has(row.id);
        box.addEventListener("click", (event) => event.stopPropagation());
        box.addEventListener("change", () => { box.checked ? picked.add(row.id) : picked.delete(row.id); draw(columns); });
        return h("tr", { class: (picked.has(row.id) ? "ak-picked " : "") + "ak-mark-" + row.color, onclick: () => look(row) },
            h("td", {}, box), row.cells.map((cell) => h("td", {}, cell)));
    });
    fill(parts.kind,
        h("button", { class: "ak-button" + (notes ? "" : " ak-primary"), onclick: () => { notes = false; load(false).catch(report); } }, "Cards"),
        h("button", { class: "ak-button" + (notes ? " ak-primary" : ""), onclick: () => { notes = true; load(false).catch(report); } }, "Notes"),
        h("span", { class: "ak-muted ak-grow" }, total + (notes ? " note(s)" : " card(s)") + (picked.size ? ", " + picked.size + " chosen" : "")),
        picked.size ? parts.act : null);
    fill(parts.table, h("table", { class: "ak-table" },
        h("thead", {}, h("tr", {}, h("th", {}, all), columns.map((name) => h("th", {}, name)))),
        h("tbody", {}, body)));
    fill(parts.more, rows.length < total
        ? h("button", { class: "ak-button", onclick: () => load(true).catch(report) }, "Show " + Math.min(PAGE, total - rows.length) + " more")
        : null);
    parts.columns = columns;
}

const chosen = () => (notes ? { notes: Array.from(picked) } : { cards: Array.from(picked) });

async function act(action, value) {
    try {
        await post("cards/act", value === undefined ? { ...chosen(), action } : { ...chosen(), action, value });
        news("Done.");
        await load(false);
    } catch (error) {
        report(error);
    }
}

async function remove() {
    try {
        const seen = await post("notes/look", chosen());
        const what = "This deletes " + seen.notes + " note(s) with all of their " + seen.cards + " card(s), and what you learned of them. After the next sync they are gone from AnkiWeb and your other devices too.";
        if (await confirm("Delete the chosen notes?", what, "Delete " + seen.notes + " note(s)", true)) {
            await post("notes/remove", { ...chosen(), ticket: seen.ticket });
            news("Deleted. “Undo” on the decks screen brings them back until the next sync.");
            await load(false);
        }
    } catch (error) {
        report(error);
    }
}

async function move() {
    if (!decks.length) {
        decks = (await get("notes/types")).decks;
    }
    menu(parts.act, decks.slice(0, 400).map((deck) => [deck.name, () => act("deck", deck.id)]));
}

async function due() {
    const days = await prompt("Set the due date", "In how many days (3), or a range to pick from (3-7)", "1", "Set");
    if (days !== null && days.trim()) {
        await act("due", days.trim());
    }
}

function actions() {
    menu(parts.act, [
        ["Suspend", () => act("suspend")],
        ["Unsuspend", () => act("unsuspend")],
        ["Bury until tomorrow", () => act("bury")],
        ["Unbury", () => act("unbury")],
        null,
        ["Flag…", () => setTimeout(() => menu(parts.act, FLAGS.map((name, index) => [name, () => act("flag", index)])), 0)],
        ["Move to a deck…", () => setTimeout(() => move().catch(report), 0)],
        ["Forget (new again)", () => act("forget")],
        ["Set the due date…", () => due().catch(report)],
        null,
        ["Delete…", () => remove()],
    ]);
}

// A look at one row's card, in a sheet of its own.
async function look(row) {
    if (!row.card) {
        news("This note has no card.", true);
        return;
    }
    try {
        const card = await get("cards/" + row.card);
        let side = "q";
        const stage = h("div", { class: "ak-preview" });
        const turn = h("button", { class: "ak-button" }, "Show the back");
        const dialog = h("dialog", { class: "ak-dialog ak-look" }, stage,
            h("div", { class: "ak-dialog-buttons" }, turn,
                h("a", { class: "ak-button", href: "/anki/info/" + row.card }, "History"),
                h("a", { class: "ak-button", href: "/anki/note/" + row.note + "?back=" + encodeURIComponent("/anki/browse" + window.location.search) }, "Edit the note"),
                h("button", { class: "ak-button ak-primary", onclick: () => dialog.close() }, "Close")));
        layer().append(dialog);
        const frame = new CardFrame(stage, { flip: () => turn.click(), ease: () => {}, key: () => {}, link: () => {}, quiet: () => {}, broken: () => {} }, scripts);
        const show = () => frame.show({ ...card, marked: false, replayq: true }, side, side === "q" ? card.question : card.answer, false);
        turn.addEventListener("click", () => { side = side === "q" ? "a" : "q"; turn.textContent = side === "q" ? "Show the back" : "Show the front"; show(); });
        dialog.addEventListener("close", () => { frame.close(); dialog.remove(); });
        dialog.showModal();
        show();
    } catch (error) {
        report(error);
    }
}

export async function open(holder, arg, state) {
    scripts = state.scripts;
    holder.classList.add("ak-wide");
    const wanted = new URLSearchParams(window.location.search);
    query = wanted.get("q") || (/^\d{1,16}$/.test(wanted.get("deck") || "") ? "did:" + wanted.get("deck") : "");
    const box = h("input", { class: "ak-input", type: "search", value: query, placeholder: "Search as in Anki: a word, deck:Name, tag:name, is:due, is:new, flag:1 …", "aria-label": "Search", autocapitalize: "off", spellcheck: "false" });
    const search = h("form", { class: "ak-search" }, box, h("button", { class: "ak-button ak-primary", type: "submit" }, "Search"));
    search.addEventListener("submit", (event) => {
        event.preventDefault();
        query = box.value;
        window.history.replaceState(null, "", "/anki/browse" + (query ? "?q=" + encodeURIComponent(query) : ""));
        load(false).catch(report);
    });
    parts = {
        kind: h("div", { class: "ak-row" }), table: h("div", { class: "ak-scroll" }), more: h("div", { class: "ak-row" }),
        act: h("button", { class: "ak-button", onclick: actions }, "Do with the chosen ▾"),
    };
    fill(holder, search, parts.kind, parts.table, parts.more);
    await load(false);
}
