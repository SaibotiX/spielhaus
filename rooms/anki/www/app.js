// rooms/anki/www/app.js — the start of every screen of the room. The server sends one shell page
// (the bar on top, an empty middle); its body says which screen is meant (data-view) and what it
// is about (data-arg), and this file hands the middle to that screen's module.

import { Refusal, get } from "/anki/www/api.js";
import { h, main, news } from "/anki/www/ui.js";

const VIEWS = {
    decks: "/anki/www/views/decks.js",
    study: "/anki/www/views/study.js",
    note: "/anki/www/views/note.js",
    browse: "/anki/www/views/browse.js",
    sync: "/anki/www/views/sync.js",
    files: "/anki/www/views/files.js",
    hosted: "/anki/www/views/hosted.js",
};
const TAB_OF = { decks: "decks", study: "decks", note: "note", browse: "browse", sync: "sync", files: "files" };

// What every screen shows when the room cannot work: Anki is not handed in yet, the engine is
// starting, or the collection could not be opened. Null when all is well.
export function trouble(state) {
    if (state.engine === "missing") {
        return "Anki itself was not handed in to the room yet (rooms/anki/README.md, \"First start\").";
    }
    if (state.engine !== "ready") {
        return "Anki's engine is starting; this page asks again in a moment.";
    }
    if (state.failure) {
        return "The collection could not be opened: " + state.failure;
    }
    return null;
}

// Report a refusal in the news line; anything else is a fault of the page itself.
export function report(error) {
    if (error instanceof Refusal) {
        news(error.message, true);
    } else {
        news("Something went wrong in the page.", true);
        throw error;
    }
}

async function start() {
    const view = document.body.dataset.view;
    const arg = document.body.dataset.arg || "";
    const tab = view === "hosted" ? (arg === "graphs" ? "stats" : "decks") : TAB_OF[view];
    for (const link of document.querySelectorAll(".ak-tab")) {
        link.classList.toggle("ak-here", link.dataset.tab === tab);
    }
    let state;
    try {
        state = await get("state");
    } catch (error) {
        main().append(h("p", { class: "ak-error" }, error.message));
        return;
    }
    const wrong = trouble(state);
    if (wrong) {
        main().append(h("p", { class: "ak-error", role: "alert" }, wrong));
        if (state.engine !== "missing" && !state.failure) {
            setTimeout(() => window.location.reload(), 4000);
        }
        return;
    }
    if (!VIEWS[view]) {
        main().append(h("p", { class: "ak-error" }, "There is no such screen."));
        return;
    }
    const module = await import(VIEWS[view]);
    await module.open(main(), arg, state);
}

start().catch(report);
