// rooms/world/www/api.js — how the page talks to the room's server, and how a
// refusal reaches the player. The calls of the world as a whole are listed
// here (and the radio's and the tally's); a game keeps its own beside its code
// (games/<name>/api.js) and makes them with `call`.
//
// The server answers a refusal as {"error": code, "sentence": ...}; the
// sentence is written for the player, so a Refusal carries it and the game
// shows it as it is. A session that ran out sends the page to the login.

export class Refusal extends Error {
  constructor(status, code, sentence) {
    super(sentence);
    this.status = status;
    this.code = code;
    this.sentence = sentence;
  }
}

const UNREACHABLE = 'The room does not answer. Check the connection and try again.';

// One call to /world/api/<path>; answers the parsed JSON or throws a Refusal.
// `last`: the page is being closed, and the call is to outlive it.
export async function call(method, path, body, last = false) {
  const request = { method, credentials: 'same-origin', headers: {}, keepalive: last };
  if (body !== undefined) {
    request.headers['Content-Type'] = 'application/json';
    request.body = JSON.stringify(body);
  }
  let answer;
  try {
    answer = await fetch(`/world/api/${path}`, request);
  } catch (error) {
    throw new Refusal(0, 'unreachable', UNREACHABLE);
  }
  if (answer.status === 401) {
    window.location.assign('/world/login');
    throw new Refusal(401, 'login', 'Log in to the World room first.');
  }
  let data = null;
  try {
    data = await answer.json();
  } catch (error) {
    throw new Refusal(answer.status, 'unreadable', UNREACHABLE);
  }
  if (!answer.ok) throw new Refusal(answer.status, data.error, data.sentence);
  return data;
}

// One of the page's own files (a grid's data), as parsed JSON.
export async function file(path) {
  const answer = await fetch(new URL(path, import.meta.url));
  if (!answer.ok) throw new Refusal(answer.status, 'missing_file', `A part of the world is missing (${path}).`);
  return answer.json();
}

export const api = {
  state: () => call('GET', 'state'),
  setOptions: (options) => call('PUT', 'options', options),
  radio: () => call('GET', 'radio'),
  wish: (text) => call('POST', 'radio/wishes', { text }),
  wishNow: (wish) => call('GET', `radio/wishes/${wish}`),
  dropWish: (wish) => call('DELETE', `radio/wishes/${wish}`),
  stats: () => call('GET', 'stats'),
  count: (counts, last) => call('POST', 'stats', { counts }, last),
};
