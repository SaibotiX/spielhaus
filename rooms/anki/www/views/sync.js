// rooms/anki/www/views/sync.js — the exchange with AnkiWeb: signing in, the usual sync, the choice
// when the two sides can only be exchanged whole, the media, and the switch of the automatic sync.
//
// The sync itself is Anki's own; this screen only starts it and says what it said. The whole
// exchange replaces one side with the other, so the room never chooses it: this screen asks, with
// the room's own sentence about what would be gone, and sends the choice with the ticket the room
// gave for it.

import { follow, get, post, put } from "/anki/www/api.js";
import { report } from "/anki/www/app.js";
import { ago, confirm, fill, h, news } from "/anki/www/ui.js";

let root = null;
let timer = 0;

async function run() {
    try {
        const started = await post("sync/run");
        const done = await follow(started.job, "Syncing with AnkiWeb", true);
        if (done.said) {
            news("AnkiWeb says: " + done.said);
        } else if (done.done) {
            news("Synced.");
        }
    } catch (error) {
        report(error);
    }
    await draw();
}

async function exchange(upload) {
    try {
        const look = await post("sync/full/look", { upload });
        const title = upload ? "Send everything to AnkiWeb?" : "Take everything from AnkiWeb?";
        if (!await confirm(title, look.sentence, upload ? "Replace AnkiWeb's collection" : "Replace the room's collection", true)) {
            return;
        }
        const started = await post("sync/full", { upload, ticket: look.ticket });
        const done = await follow(started.job, upload ? "Sending everything to AnkiWeb" : "Taking everything from AnkiWeb", true);
        news("Done: the room now holds " + done.notes + " note(s) and " + done.cards + " card(s). The pictures and sounds follow by themselves.");
    } catch (error) {
        report(error);
    }
    await draw();
}

async function signIn(form, user, password) {
    const button = form.querySelector("button");
    button.disabled = true;
    try {
        await post("sync/login", { user: user.value.trim(), password: password.value });
        password.value = "";
        news("Signed in to AnkiWeb.");
        await run();
    } catch (error) {
        report(error);
        button.disabled = false;
    }
}

function signedOut() {
    const user = h("input", { class: "ak-input", type: "email", required: true, autocomplete: "off", autocapitalize: "off", spellcheck: "false", "aria-label": "AnkiWeb e-mail address" });
    const password = h("input", { class: "ak-input", type: "password", required: true, autocomplete: "off", "aria-label": "AnkiWeb password" });
    const form = h("form", { class: "ak-form" },
        h("label", { class: "ak-label" }, "AnkiWeb e-mail address"), user,
        h("label", { class: "ak-label" }, "AnkiWeb password"), password,
        h("button", { class: "ak-button ak-primary", type: "submit" }, "Sign in to AnkiWeb"));
    form.addEventListener("submit", (event) => { event.preventDefault(); signIn(form, user, password); });
    return [
        h("p", { class: "ak-text" }, "Sign in with your AnkiWeb account to keep this room and your other devices in step. The room then syncs as Anki itself does."),
        form,
        h("p", { class: "ak-muted ak-text" }, "The password is used once, to sign in, and is kept nowhere. What the room keeps is the key AnkiWeb answers with; it never leaves the house. The address is not kept either."),
    ];
}

function media(state) {
    if (state.media.error) {
        return h("p", { class: "ak-warn" }, "The pictures and sounds were not all exchanged: " + state.media.error + " ",
            h("button", { class: "ak-button", onclick: () => post("sync/media").then(draw, report) }, "Try again"));
    }
    if (state.media.active) {
        return h("p", { class: "ak-muted" }, "Pictures and sounds are being exchanged: "
            + [state.media.checked, state.media.added, state.media.removed].filter(Boolean).join(", ") + ".");
    }
    return null;
}

function signedIn(state) {
    const auto = h("input", { type: "checkbox" });
    auto.checked = state.auto;
    auto.addEventListener("change", () => put("sync/auto", { on: auto.checked }).catch(report));
    const out = [
        h("p", { class: "ak-text" }, "Signed in to AnkiWeb. " + (state.last ? "Last synced " + ago(state.last) + "." : "Not synced yet.")
            + (state.result === "failed" ? " The last try did not go through." : "")),
    ];
    if (state.full) {
        out.push(h("div", { class: "ak-panel ak-pad" },
            h("h2", { class: "ak-head" }, "The two sides cannot be merged"),
            h("p", { class: "ak-text" }, "AnkiWeb's collection and the room's have changed in a way that Anki cannot merge (after the first sign-in that is always so; later a changed note type or a put-back backup can cause it). One side has to take the other's whole collection. Choose which side is the right one:"),
            h("div", { class: "ak-row" },
                state.full.download ? h("button", { class: "ak-button", onclick: () => exchange(false) }, "Take everything from AnkiWeb…") : null,
                state.full.upload ? h("button", { class: "ak-button", onclick: () => exchange(true) }, "Send everything to AnkiWeb…") : null),
            h("p", { class: "ak-muted ak-text" }, "If you study on a phone or a computer as well, AnkiWeb usually holds the collection you want: take it from there. Each button first says what would be gone and asks again.")));
    } else {
        out.push(h("div", { class: "ak-row" }, h("button", { class: "ak-button ak-primary", onclick: run }, "Sync now")));
    }
    out.push(media(state));
    out.push(h("label", { class: "ak-option" }, auto, h("span", {}, "Sync by itself: when the decks screen is opened, and a few minutes after something was changed here. A whole exchange is never chosen by itself.")));
    out.push(h("div", { class: "ak-row" }, h("button", { class: "ak-button", onclick: () => post("sync/logout").then(draw, report) }, "Sign out of AnkiWeb")));
    return out;
}

async function draw() {
    clearTimeout(timer);
    const state = await get("sync");
    fill(root, h("h1", { class: "ak-head" }, "Sync with AnkiWeb"),
        state.own_server ? h("p", { class: "ak-warn" }, "This is a trial: the room syncs with a sync server of its own, not with AnkiWeb.") : null,
        state.signed_in ? signedIn(state) : signedOut());
    if (state.job && state.job.what === "sync") {
        follow(state.job.id, "Syncing with AnkiWeb", true).catch(() => {}).then(draw);
    } else if (state.signed_in && state.media.active) {
        timer = setTimeout(() => draw().catch(() => {}), 2500);
    }
}

export async function open(holder) {
    root = holder;
    await draw();
}
