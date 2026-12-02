// rooms/anki/www/views/files.js — what comes in and goes out as a file: importing a deck package
// (.apkg) or a collection package (.colpkg), exporting a deck or everything, Anki's own backups
// (make one, fetch one, put one back), and the check of the collection.
//
// A collection package and a backup put back take the place of everything the room holds, so the
// room asks again with its own sentence first (and makes Anki's backup of what is there).

import { follow, get, post, put, upload } from "/anki/www/api.js";
import { report } from "/anki/www/app.js";
import { bytes, confirm, fill, h, news, show, working } from "/anki/www/ui.js";

const LOG = [
    ["new", "new notes added"], ["updated", "notes updated"], ["duplicate", "notes that were already there"],
    ["conflicting", "notes left out: their note type differs here"], ["first_field_match", "notes with the same first field"],
    ["missing_notetype", "notes without a note type"], ["missing_deck", "notes without a deck"], ["empty_first_field", "notes with an empty first field"],
];

let root = null;
let parts = {};

const check = (label, on) => {
    const box = h("input", { type: "checkbox" });
    box.checked = on;
    return [box, h("label", { class: "ak-option" }, box, h("span", {}, label))];
};

async function bring(file, options) {
    const sheet = working("Sending " + file.name);
    let sent;
    try {
        sent = await upload("files/upload", file, (done, total) => sheet.update(bytes(done) + " of " + bytes(total), done, total));
    } finally {
        sheet.close();
    }
    const body = { upload: sent.upload, ...options };
    if (sent.replaces) {
        const look = await post("files/import/look", { upload: sent.upload });
        if (!await confirm("Replace the whole collection?", look.sentence, "Replace everything here", true)) {
            return;
        }
        body.ticket = look.ticket;
    }
    const started = await post("files/import", body);
    const done = await follow(started.job, "Importing", true);
    if (done.replaced) {
        show("Imported", h("p", { class: "ak-dialog-text" }, "The room now holds the package's collection: " + done.notes + " note(s), " + done.cards + " card(s)."));
    } else {
        const lines = LOG.filter(([key]) => done.log[key]).map(([key, words]) => h("li", {}, done.log[key] + " " + words));
        show("Imported", [h("p", { class: "ak-dialog-text" }, "The package held " + done.found + " note(s)."),
            h("ul", {}, lines.length ? lines : h("li", {}, "Nothing was new."))]);
    }
}

function importPart() {
    const picker = h("input", { class: "ak-input", type: "file", accept: ".apkg,.colpkg", "aria-label": "A deck package or a collection package" });
    const [scheduling, schedulingRow] = check("Take its study progress along (when its cards are due, their history)", true);
    const [presets, presetsRow] = check("Take its deck options along", true);
    const [merge, mergeRow] = check("Merge note types that differ (instead of leaving such notes out)", false);
    const go = h("button", { class: "ak-button ak-primary" }, "Import");
    go.addEventListener("click", async () => {
        if (!picker.files[0]) {
            news("Choose a file first.", true);
            return;
        }
        go.disabled = true;
        try {
            await bring(picker.files[0], { with_scheduling: scheduling.checked, with_deck_configs: presets.checked, merge_notetypes: merge.checked });
            picker.value = "";
        } catch (error) {
            report(error);
        } finally {
            go.disabled = false;
        }
    });
    return [h("h1", { class: "ak-head" }, "Import"),
        h("p", { class: "ak-text" }, "A deck package (.apkg) is added to what the room holds. A collection package (.colpkg) takes the place of everything."),
        picker, schedulingRow, presetsRow, mergeRow, h("div", { class: "ak-row" }, go)];
}

function fetchFile(address, name) {
    const link = h("a", { href: address, download: name, hidden: true });
    document.body.append(link);
    link.click();
    link.remove();
}

function exportPart(decks, wanted) {
    const which = h("select", { class: "ak-select", "aria-label": "What to export" },
        h("option", { value: "all" }, "Every deck, as a deck package (.apkg)"),
        h("option", { value: "whole" }, "The whole collection, as a collection package (.colpkg)"),
        decks.map((deck) => h("option", { value: String(deck.id) }, deck.name)));
    if (wanted && decks.some((deck) => String(deck.id) === wanted)) {
        which.value = wanted;
    }
    const [scheduling, schedulingRow] = check("With the study progress", true);
    const [media, mediaRow] = check("With the pictures and sounds", true);
    const go = h("button", { class: "ak-button" }, "Export");
    go.addEventListener("click", async () => {
        go.disabled = true;
        try {
            const whole = which.value === "whole";
            const body = { whole, with_media: media.checked, with_scheduling: scheduling.checked, deck: whole || which.value === "all" ? 0 : Number(which.value) };
            const started = await post("files/export", body);
            await follow(started.job, "Exporting", true);
            const name = (whole ? "collection" : which.selectedOptions[0].textContent.split("::").pop().replace(/[\\/:*?"<>|]+/g, "_").slice(0, 80)) || "deck";
            fetchFile("/anki/api/files/exports/" + started.export, name + (whole ? ".colpkg" : ".apkg"));
        } catch (error) {
            report(error);
        } finally {
            go.disabled = false;
        }
    });
    return [h("h1", { class: "ak-head" }, "Export"), which, schedulingRow, mediaRow, h("div", { class: "ak-row" }, go)];
}

async function putBack(name) {
    try {
        const look = await post("backups/" + name + "/look");
        if (await confirm("Put this backup back?", look.sentence + " A backup holds no pictures and sounds; those stay as they are.", "Replace everything here", true)) {
            const started = await post("backups/" + name + "/restore", { ticket: look.ticket });
            const done = await follow(started.job, "Putting the backup back", false);
            news("Done: the room holds " + done.notes + " note(s) and " + done.cards + " card(s) again. The next sync will ask which side is right.");
            await draw();
        }
    } catch (error) {
        report(error);
    }
}

async function backupsPart() {
    const found = (await get("backups")).backups;
    const stamp = (name) => name.slice(7, 17) + " " + name.slice(18, 26).replaceAll(".", ":");
    const make = h("button", { class: "ak-button" }, "Make a backup now");
    make.addEventListener("click", async () => {
        try {
            const started = await post("backups");
            const done = await follow(started.job, "Making a backup", false);
            news(done.made ? "The backup is made." : "Nothing changed since the last backup.");
            await draw();
        } catch (error) {
            report(error);
        }
    });
    return [h("h1", { class: "ak-head" }, "Backups"),
        h("p", { class: "ak-text" }, "Anki's own backups of the collection (without pictures and sounds). Anki makes one by itself while you use the room and keeps the newer ones closer together; one is also made before the collection is replaced."),
        h("ul", { class: "ak-list" }, found.length ? found.map((one) => h("li", {},
            h("span", { class: "ak-grow" }, stamp(one.name) + " · " + bytes(one.size)),
            h("a", { class: "ak-button", href: "/anki/api/backups/" + one.name, download: one.name }, "Fetch"),
            h("button", { class: "ak-button", onclick: () => putBack(one.name) }, "Put back…")))
            : h("li", { class: "ak-muted" }, "There is no backup yet.")),
        h("div", { class: "ak-row" }, make)];
}

function checkPart() {
    const go = h("button", { class: "ak-button" }, "Check the collection");
    go.addEventListener("click", async () => {
        try {
            const started = await post("check");
            const done = await follow(started.job, "Checking the collection", false);
            show(done.fine ? "The collection is fine" : "The check found something", h("pre", { class: "ak-log" }, done.report));
        } catch (error) {
            report(error);
        }
    });
    return [h("h1", { class: "ak-head" }, "Care"),
        h("p", { class: "ak-text" }, "Anki's own check looks for damage in the collection and mends what it can."),
        h("div", { class: "ak-row" }, go, h("a", { class: "ak-button", href: "/anki/log" }, "The engine's last lines"))];
}

// The user's switch: may a card's own scripts run.
function safetyPart(state) {
    const [box, row] = check("Let cards run their own scripts", state.scripts);
    box.addEventListener("change", () => put("frame/scripts", { on: box.checked })
        .then(() => news(box.checked ? "Cards may run their scripts from the next card on." : "Cards are shown without their scripts from the next card on."), report));
    return [h("h1", { class: "ak-head", id: "safety" }, "Scripts in cards"),
        h("p", { class: "ak-text" }, "A deck can hold scripts: a quiz that is clicked, a button that plays a sound. They are held back unless you allow them here. Cards are always shown in a frame that is shut off from the room: a card's script can never reach your collection, your login or another room of the house, and can load or send nothing by the usual ways."),
        row,
        h("p", { class: "ak-muted ak-text" }, "Allow it for decks you made yourself or trust. A script that runs can still make the browser look up a host name of its choosing, a slow way to smuggle out a few words of what a card shows; no web page can forbid that. With the switch off a deck is nothing but text, pictures and sound.")];
}

async function draw() {
    const decks = (await get("notes/types")).decks;
    const wanted = new URLSearchParams(window.location.search).get("export");
    fill(root, parts.import, exportPart(decks, wanted), await backupsPart(), parts.safety, checkPart());
}

export async function open(holder, arg, state) {
    root = holder;
    parts = { import: h("div", {}, importPart()), safety: h("div", {}, safetyPart(state)) };
    await draw();
    if (window.location.hash === "#safety") {
        document.getElementById("safety").scrollIntoView();
    }
}
