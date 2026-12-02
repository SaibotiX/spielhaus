// rooms/anki/www/views/note.js — adding a note and editing one: the note type's fields as text
// boxes, the tags, a file to attach, and beside them the note as one of its cards, shown in the
// card frame without saving anything.
//
// A field is HTML, as Anki keeps it, and is edited here as its source: a picture is the tag
// <img src="name">, a sound [sound:name]. The one comfort: a line break. A field that holds no raw
// line break is shown with its <br> as real lines and saved with them as <br> again; a field that
// does hold raw line breaks (hand-written HTML) is shown and saved exactly as it is.

import { Refusal, get, post, put, upload } from "/anki/www/api.js";
import { report } from "/anki/www/app.js";
import { CardFrame } from "/anki/www/cardframe.js";
import { confirm, fill, h, news } from "/anki/www/ui.js";

const BREAK = /<br\s*\/?>/gi;
const PICTURES = /\.(jpe?g|png|gif|webp|avif|svg|bmp)$/i;

let types = null;                // the note types, the decks and the tags the room knows
let note = null;                 // the note that is edited, or null when one is added
let type = null;                 // the note type of the form
let boxes = [];                  // one {box, lines} per field
let parts = {};
let frame = null;
let seen = { side: "q", ord: 0, card: null };
let later = 0;

const back = () => {
    const wanted = new URLSearchParams(window.location.search).get("back") || "";
    return wanted.startsWith("/anki/") && !wanted.startsWith("//") ? wanted : "/anki/";
};

const shownAs = (value) => (value.includes("\n") ? [value, false] : [value.replace(BREAK, "\n"), true]);
const fields = () => boxes.map(({ box, lines }) => (lines ? box.value.replace(/\r?\n/g, "<br>") : box.value));
const tags = () => parts.tags.value.split(/\s+/).filter(Boolean);

function insert(box, text) {
    const start = box.selectionStart ?? box.value.length;
    box.setRangeText(text, start, box.selectionEnd ?? start, "end");
    box.dispatchEvent(new Event("input"));
    box.focus();
}

async function attach(box, file) {
    try {
        news("Sending " + file.name + " …");
        const sent = await upload("media", file);
        insert(box, PICTURES.test(sent.name) ? "<img src=\"" + sent.name + "\">" : "[sound:" + sent.name + "]");
        news("Attached as " + sent.name + ".");
    } catch (error) {
        report(error);
    }
}

function cloze(box) {
    const all = fields().join(" ");
    const used = Array.from(all.matchAll(/\{\{c(\d+)::/g), (found) => Number(found[1]));
    const number = (used.length ? Math.max(...used) : 0) + 1;
    const chosen = box.value.slice(box.selectionStart, box.selectionEnd);
    insert(box, "{{c" + number + "::" + (chosen || "the hidden words") + "}}");
}

function drawFields(values) {
    boxes = [];
    fill(parts.fields, type.fields.map((field, index) => {
        const [text, lines] = shownAs(values[index] || "");
        const box = h("textarea", { class: "ak-textarea", rows: "2", dir: field.rtl ? "rtl" : "auto", "aria-label": field.name });
        box.value = text;
        box.addEventListener("input", () => { clearTimeout(later); later = setTimeout(preview, 500); });
        boxes.push({ box, lines });
        const picker = h("input", { type: "file", hidden: true });
        picker.addEventListener("change", () => { if (picker.files[0]) { attach(box, picker.files[0]); picker.value = ""; } });
        return h("div", { class: "ak-field" },
            h("div", { class: "ak-field-head" }, h("label", { class: "ak-label" }, field.name),
                h("span", {},
                    type.cloze ? h("button", { class: "ak-quiet", type: "button", onclick: () => cloze(box) }, "Hide words […]") : null,
                    h("button", { class: "ak-quiet", type: "button", onclick: () => picker.click() }, "Attach a file"), picker)),
            box);
    }));
}

async function preview() {
    if (!frame) {
        return;
    }
    try {
        const body = { fields: fields(), tags: tags(), ord: seen.ord };
        const card = await post("notes/preview", note ? { ...body, note: note.id } : { ...body, type: type.id });
        seen.card = card;
        seen.ord = Math.min(seen.ord, card.sides - 1);
        frame.show({ ...card, flag: 0, marked: false, replayq: true }, seen.side, seen.side === "q" ? card.question : card.answer, false);
        fill(parts.sides,
            h("button", { class: "ak-quiet", onclick: () => { seen.side = seen.side === "q" ? "a" : "q"; preview(); } }, seen.side === "q" ? "Show the back" : "Show the front"),
            card.sides > 1 ? h("button", { class: "ak-quiet", onclick: () => { seen.ord = (seen.ord + 1) % card.sides; preview(); } }, "Card " + (seen.ord + 1) + " of " + card.sides) : null,
            h("button", { class: "ak-quiet", onclick: () => frame.replay() }, "Play its sound"));
    } catch (error) {
        if (!(error instanceof Refusal)) {
            throw error;
        }
        fill(parts.sides, h("span", { class: "ak-muted" }, error.message));
    }
}

async function save(again) {
    const body = { fields: fields(), tags: tags() };
    try {
        if (note) {
            await put("notes/" + note.id, body);
            news("Saved.");
            window.location.assign(back());
            return;
        }
        const added = await post("notes", { ...body, type: type.id, deck: Number(parts.deck.value), again: Boolean(again) });
        news("Added (" + added.cards + " card" + (added.cards === 1 ? "" : "s") + ").");
        drawFields([]);
        boxes[0]?.box.focus();
        preview();
    } catch (error) {
        if (error instanceof Refusal && error.code === "duplicate" && !again) {
            if (await confirm("Add it anyway?", "A note with this first field exists already.", "Add it anyway", false)) {
                await save(true);
            }
        } else {
            report(error);
        }
    }
}

async function remove() {
    try {
        const look = await post("notes/look", { notes: [note.id] });
        const what = "The note and its " + look.cards + " card(s) are deleted, with what you learned of them. After the next sync they are gone from AnkiWeb and your other devices too.";
        if (await confirm("Delete this note?", what, "Delete the note", true)) {
            await post("notes/remove", { notes: [note.id], ticket: look.ticket });
            window.location.assign(back());
        }
    } catch (error) {
        report(error);
    }
}

function chooseType(id) {
    type = types.types.find((one) => one.id === Number(id)) || types.types[0];
    seen = { side: "q", ord: 0, card: null };
    drawFields([]);
    preview();
}

export async function open(holder, arg, state) {
    types = await get("notes/types");
    holder.classList.add("ak-wide");
    parts = {
        fields: h("div", {}), sides: h("div", { class: "ak-row" }), stage: h("div", { class: "ak-preview" }),
        tags: h("input", { class: "ak-input", type: "text", autocomplete: "off", autocapitalize: "off", spellcheck: "false", list: "akTags", "aria-label": "Tags" }),
        deck: h("select", { class: "ak-select", "aria-label": "Deck" }, types.decks.map((deck) => h("option", { value: String(deck.id) }, deck.name))),
    };
    const tagList = h("datalist", { id: "akTags" }, types.tags.slice(0, 2000).map((tag) => h("option", { value: tag })));
    let head;
    if (arg) {
        note = await get("notes/" + arg);
        type = { ...note.type, fields: note.fields };
        parts.tags.value = note.tags.join(" ");
        head = [h("h1", { class: "ak-head" }, "Edit the note"),
            h("p", { class: "ak-muted" }, note.type.name + " · " + note.cards.length + " card(s) in " + Array.from(new Set(note.cards.map((card) => card.deck))).join(", "))];
    } else {
        const chooser = h("select", { class: "ak-select", "aria-label": "Note type", onchange: () => chooseType(chooser.value) },
            types.types.map((one) => h("option", { value: String(one.id) }, one.name)));
        chooser.value = String(types.start.type);
        parts.deck.value = String(types.start.deck);
        type = types.types.find((one) => one.id === types.start.type) || types.types[0];
        head = [h("h1", { class: "ak-head" }, "Add a note"),
            h("div", { class: "ak-pair" },
                h("div", {}, h("label", { class: "ak-label" }, "Note type"), chooser),
                h("div", {}, h("label", { class: "ak-label" }, "Deck"), parts.deck))];
    }
    fill(holder, h("div", { class: "ak-split" },
        h("div", {}, head, parts.fields,
            h("div", { class: "ak-field" }, h("label", { class: "ak-label" }, "Tags (words with a blank between them)"), parts.tags, tagList),
            h("div", { class: "ak-row" },
                h("button", { class: "ak-button ak-primary", onclick: () => save(false) }, note ? "Save" : "Add"),
                h("a", { class: "ak-button", href: back() }, note ? "Cancel" : "Done"),
                note ? h("button", { class: "ak-button", onclick: remove }, "Delete the note…") : null),
            h("p", { class: "ak-muted ak-text" }, "A field is HTML, as Anki keeps it. A picture is written <img src=\"name\">, a sound [sound:name]; “Attach a file” sends one and writes that for you.")),
        h("div", {}, h("h2", { class: "ak-head" }, "As a card"), parts.stage, parts.sides)));
    frame = new CardFrame(parts.stage, { flip: () => {}, ease: () => {}, key: () => {}, link: () => {}, quiet: () => {}, broken: () => {} }, state.scripts);
    drawFields(note ? note.fields.map((field) => field.value) : []);
    document.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
            event.preventDefault();
            save(false);
        }
    });
    await preview();
}
