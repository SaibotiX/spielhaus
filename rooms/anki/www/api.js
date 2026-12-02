// rooms/anki/www/api.js — the page's calls to the room (/anki/api/...): a call and its answer, a
// refusal with the sentence the room gave, following a long job until it ends, and sending a file.

import { working } from "/anki/www/ui.js";

// What the room answers when it will not do something: `code` for the script, the message (one
// sentence) for the user, `body` with whatever else the room said (the job it is busy with).
export class Refusal extends Error {
    constructor(status, body) {
        super((body && body.sentence) || "The room did not answer as expected.");
        this.status = status;
        this.code = (body && body.error) || "error";
        this.body = body || {};
    }
}

async function send(method, path, body) {
    const options = { method, headers: {}, credentials: "same-origin" };
    if (body !== undefined) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
    }
    let response;
    try {
        response = await fetch("/anki/api/" + path, options);
    } catch (offline) {
        throw new Refusal(0, { error: "offline", sentence: "The room cannot be reached right now." });
    }
    if (response.status === 401) {
        window.location.assign("/anki/login");
    }
    let data = {};
    try {
        data = await response.json();
    } catch (empty) {
        // an answer without a body
    }
    if (!response.ok) {
        throw new Refusal(response.status, data);
    }
    return data;
}

export const get = (path) => send("GET", path);
export const post = (path, body) => send("POST", path, body === undefined ? {} : body);
export const put = (path, body) => send("PUT", path, body);
export const del = (path, body) => send("DELETE", path, body === undefined ? {} : body);

const pause = (ms) => new Promise((done) => setTimeout(done, ms));

function progressLine(progress) {
    if (!progress || progress.kind === "none") {
        return [null, 0, 0];
    }
    if (progress.kind === "bytes") {
        const megabytes = (count) => (count / 1048576).toFixed(1);
        return [megabytes(progress.done) + " of " + megabytes(progress.total) + " MB", progress.done, progress.total];
    }
    return [progress.text || null, progress.done || 0, progress.total || 0];
}

// Ask after a job until it ended; its result, or a Refusal with the sentence it failed with.
// `title` shows the sheet with how far it is (and a Stop button when `stoppable`).
export async function follow(job, title, stoppable) {
    const sheet = title ? working(title, stoppable ? () => post("jobs/stop").catch(() => {}) : null) : null;
    try {
        for (;;) {
            const view = await get("jobs/" + job);
            if (view.state === "done") {
                return view.result || {};
            }
            if (view.state === "failed") {
                throw new Refusal(409, { error: view.error, sentence: view.sentence });
            }
            if (sheet) {
                sheet.update(...progressLine(view.progress));
            }
            await pause(500);
        }
    } finally {
        if (sheet) {
            sheet.close();
        }
    }
}

// Do `call`; when the room is busy with a job, show that job until it ended and try once more.
export async function patient(call) {
    try {
        return await call();
    } catch (refused) {
        if (!(refused instanceof Refusal) || refused.code !== "busy" || !refused.body.job) {
            throw refused;
        }
        await follow(refused.body.job, "The collection is busy (" + refused.body.what + ")", false).catch(() => {});
        return call();
    }
}

// Send a file as the body of a POST; onProgress(sent, total) while it goes. The answer's JSON.
export function upload(path, file, onProgress) {
    return new Promise((done, failed) => {
        const request = new XMLHttpRequest();
        request.open("POST", "/anki/api/" + path);
        request.setRequestHeader("Content-Type", "application/octet-stream");
        request.setRequestHeader("X-Name", encodeURIComponent(file.name));
        request.upload.onprogress = (event) => onProgress && onProgress(event.loaded, event.total);
        request.onerror = () => failed(new Refusal(0, { error: "offline", sentence: "The file could not be sent; the connection broke." }));
        request.onload = () => {
            let data = {};
            try {
                data = JSON.parse(request.responseText);
            } catch (empty) {
                // an answer without JSON (the hallway's own refusal of a file that is too large)
            }
            if (request.status >= 200 && request.status < 300) {
                done(data);
            } else if (request.status === 413) {
                failed(new Refusal(413, { error: "too_large", sentence: "The file is larger than the room takes." }));
            } else {
                failed(new Refusal(request.status, data));
            }
        };
        request.send(file);
    });
}
