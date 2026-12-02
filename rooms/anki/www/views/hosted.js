// rooms/anki/www/views/hosted.js — one of Anki's own pages, shown in a frame: a deck's options, the
// statistics, or a card's history. The pages ship inside the official build and are served by the
// room as they are (app/hosted); this screen only frames them and goes back to where the user
// came from. A deck's options say nothing when they were saved (in the desktop program their
// window closes), so the room counts the saves and this screen asks for the count.

import { get } from "/anki/www/api.js";
import { dark, fill, h, news } from "/anki/www/ui.js";

const NAMES = { graphs: "Statistics", "deck-options": "Deck options", "card-info": "Card history" };

function leave() {
    if (window.history.length > 1 && document.referrer.startsWith(window.location.origin + "/anki/")) {
        window.history.back();
    } else {
        window.location.assign("/anki/");
    }
}

export async function open(holder, arg, state) {
    const kind = arg.split("/")[0];
    if (!state.pages) {
        fill(holder, h("p", { class: "ak-error" }, "Anki's own pages cannot be shown with this build (the room's log on the server says why); everything else works."));
        return;
    }
    holder.classList.add("ak-hosted");
    const frame = h("iframe", { class: "ak-hosted-frame", title: NAMES[kind] || "Anki", src: "/anki/pages/" + arg + (dark() ? "#night" : "") });
    fill(holder,
        h("div", { class: "ak-study-top" }, h("button", { class: "ak-quiet", onclick: leave }, "‹ Back"),
            h("span", { class: "ak-study-deck" }, NAMES[kind] || "")),
        frame);
    if (kind === "deck-options") {
        const first = await get("pages/events");
        const timer = setInterval(async () => {
            try {
                const now = await get("pages/events");
                if (now.saved > first.saved || now.closed > first.closed) {
                    clearInterval(timer);
                    if (now.saved > first.saved) {
                        news("The options are saved.");
                    }
                    setTimeout(leave, 700);
                }
            } catch (gone) {
                clearInterval(timer);
            }
        }, 1500);
    }
}
