// rooms/swarm/www/api.js — the page's calls to the room. An answer is JSON;
// a refusal is thrown as an Error that carries the room's own sentence. A
// call that finds the login gone sends the browser to the login page.

async function call(method, path, body) {
  const options = {method, headers: {}, credentials: "same-origin"};
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const answer = await fetch("/swarm/api/" + path, options);
  if (answer.status === 401) {
    window.location.assign("/swarm/login");
    throw new Error("Log in to the Swarm room first.");
  }
  let told = null;
  try { told = await answer.json(); } catch (error) { told = null; }
  if (!answer.ok) {
    const failure = new Error((told && told.sentence) || "The room did not answer (" + answer.status + ").");
    failure.code = told && told.error;
    throw failure;
  }
  return told;
}

export const get = (path) => call("GET", path);
export const post = (path, body) => call("POST", path, body === undefined ? {} : body);
