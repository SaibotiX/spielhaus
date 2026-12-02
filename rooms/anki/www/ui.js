// rooms/anki/www/ui.js — the small tools every screen of the room draws with: making an element,
// a line of news at the bottom, a question with two answers, a text to type, a menu, and the
// sheet that shows how far a long job is.
//
// Nothing here ever turns text into markup: a deck's name, a card's field or an error's sentence
// is always put in as text.

// h("button", {class: "ak-button", onclick: go}, "Go"): an element with its properties and children.
export function h(tag, props, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
        if (value === null || value === undefined || value === false) {
            continue;
        }
        if (key === "class") {
            node.className = value;
        } else if (key.startsWith("on")) {
            node.addEventListener(key.slice(2), value);
        } else if (key === "data") {
            Object.assign(node.dataset, value);
        } else if (value === true) {
            node.setAttribute(key, "");
        } else {
            node.setAttribute(key, String(value));
        }
    }
    node.append(...children.flat(3).filter((child) => child !== null && child !== undefined && child !== false));
    return node;
}

// Put these children (and nothing else) into a node; lists are taken apart, gaps left out.
export function fill(node, ...children) {
    node.replaceChildren(...children.flat(3).filter((child) => child !== null && child !== undefined && child !== false));
    return node;
}

export const layer = () => document.getElementById("akLayer");
export const main = () => document.getElementById("akMain");

let newsTimer = 0;
// One line of news at the bottom of the screen; `bad` for something that went wrong.
export function news(text, bad) {
    let line = document.getElementById("akNews");
    if (!line) {
        line = h("p", { id: "akNews", class: "ak-news", role: "status" });
        document.body.append(line);
    }
    line.textContent = text;
    line.classList.toggle("ak-bad", Boolean(bad));
    line.hidden = false;
    clearTimeout(newsTimer);
    newsTimer = setTimeout(() => { line.hidden = true; }, bad ? 9000 : 4000);
}

function sheet(title, parts, buttons) {
    const dialog = h("dialog", { class: "ak-dialog" },
        h("h2", { class: "ak-dialog-title" }, title), parts,
        h("div", { class: "ak-dialog-buttons" }, buttons));
    layer().append(dialog);
    dialog.addEventListener("close", () => dialog.remove());
    dialog.showModal();
    return dialog;
}

// A question with two answers; resolves true for `yes`. `danger` colours the yes red.
export function confirm(title, sentence, yes, danger) {
    return new Promise((done) => {
        const dialog = sheet(title, h("p", { class: "ak-dialog-text" }, sentence), [
            h("button", { class: "ak-button", onclick: () => dialog.close("no") }, "Cancel"),
            h("button", { class: "ak-button " + (danger ? "ak-danger" : "ak-primary"), onclick: () => dialog.close("yes") }, yes),
        ]);
        dialog.addEventListener("close", () => done(dialog.returnValue === "yes"));
    });
}

// A line of text to type; resolves the text, or null when it was cancelled.
export function prompt(title, label, value, yes) {
    return new Promise((done) => {
        const input = h("input", { class: "ak-input", type: "text", value: value || "", "aria-label": label, autocomplete: "off" });
        const form = h("form", { method: "dialog", class: "ak-dialog-form" }, h("label", { class: "ak-label" }, label), input);
        const dialog = sheet(title, form, [
            h("button", { class: "ak-button", onclick: () => dialog.close("no") }, "Cancel"),
            h("button", { class: "ak-button ak-primary", onclick: () => dialog.close("yes") }, yes || "OK"),
        ]);
        form.addEventListener("submit", () => dialog.close("yes"));
        dialog.addEventListener("close", () => done(dialog.returnValue === "yes" ? input.value : null));
        input.select();
    });
}

// A sheet with anything in it and one button to close it.
export function show(title, parts) {
    const dialog = sheet(title, parts, [h("button", { class: "ak-button ak-primary", onclick: () => dialog.close() }, "Close")]);
    return dialog;
}

// A menu under a button: items are [label, what to do] or null for a line between.
export function menu(anchor, items) {
    const old = document.getElementById("akMenu");
    if (old) {
        old.remove();
        if (old.akAnchor === anchor) {
            return;
        }
    }
    const list = h("div", { id: "akMenu", class: "ak-menu", role: "menu" }, items.map((item) => item
        ? h("button", { class: "ak-menu-item", role: "menuitem", onclick: () => { list.remove(); item[1](); } }, item[0])
        : h("hr", { class: "ak-menu-line" })));
    list.akAnchor = anchor;
    document.body.append(list);
    const box = anchor.getBoundingClientRect();
    list.style.top = Math.min(box.bottom + 4, window.innerHeight - list.offsetHeight - 8) + "px";
    list.style.left = Math.max(8, Math.min(box.left, window.innerWidth - list.offsetWidth - 8)) + "px";
    const away = (event) => {
        if (!list.contains(event.target) && event.target !== anchor) {
            list.remove();
        }
        if (!list.isConnected) {
            document.removeEventListener("pointerdown", away, true);
        }
    };
    document.addEventListener("pointerdown", away, true);
}

// The sheet of a long job: a line that says what happens, a bar, and (when `stop` is given) a
// button to stop it. update(text, done, total) moves it; close() takes it away.
export function working(title, stop) {
    const text = h("p", { class: "ak-dialog-text" }, "Starting…");
    const bar = h("progress", { class: "ak-progress" });
    const dialog = sheet(title, [text, bar], stop ? [h("button", { class: "ak-button", onclick: stop }, "Stop")] : []);
    dialog.addEventListener("cancel", (event) => event.preventDefault());       // Escape does not hide a running job
    return {
        update(line, done, total) {
            if (line) {
                text.textContent = line;
            }
            if (total > 0) {
                bar.max = total;
                bar.value = done;
            } else {
                bar.removeAttribute("value");
            }
        },
        close() { dialog.close(); },
    };
}

export function bytes(count) {
    const units = ["bytes", "KB", "MB", "GB"];
    let value = count;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) {
        value /= 1024;
        unit += 1;
    }
    return (unit ? value.toFixed(1) : String(value)) + " " + units[unit];
}

// A moment (seconds since 1970) as "5 minutes ago".
export function ago(seconds) {
    if (!seconds) {
        return "never";
    }
    const past = Math.max(0, Date.now() / 1000 - seconds);
    for (const [size, name] of [[86400, "day"], [3600, "hour"], [60, "minute"]]) {
        if (past >= size) {
            const count = Math.floor(past / size);
            return count + " " + name + (count === 1 ? "" : "s") + " ago";
        }
    }
    return "just now";
}

export const dark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;
