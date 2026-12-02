// rooms/vlc/www/engine/api.js — the calls the player makes to the room's
// server (rooms/vlc/app/api). The engine needs nothing else of the page:
// the browser sends the room's login cookie along, and a call needs no key.

const BASE = '/vlc/api/';

// A call the room refused, or that never reached it. code: the room's own
// word ("login", "no_file", "closed", ...) or "down"; sentence: for whoever
// watches.
export class Refusal extends Error {
  constructor(status, code, sentence) {
    super(sentence || code);
    this.status = status;
    this.code = code;
    this.sentence = sentence || '';
  }
}

const UNREACHABLE = 'The VLC room does not answer. Check the connection.';

async function fetched(path, options) {
  try {
    return await fetch(BASE + path, { credentials: 'same-origin', ...options });
  } catch (error) {
    if (error && error.name === 'AbortError') throw error;
    throw new Refusal(0, 'down', UNREACHABLE);
  }
}

async function refused(answer) {
  let told = null;
  try {
    told = await answer.json();
  } catch (error) {
    told = null;
  }
  const code = told && typeof told.error === 'string' ? told.error : (answer.status === 401 ? 'login' : 'refused');
  return new Refusal(answer.status, code, told && typeof told.sentence === 'string' ? told.sentence : '');
}

// One call: its JSON answer, or a Refusal.
export async function ask(method, path, body, signal) {
  const options = { method, signal };
  if (body !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(body);
  }
  const answer = await fetched(path, options);
  if (!answer.ok) throw await refused(answer);
  return answer.json();
}

// The number-th answer of a session: {told: what the pieces are (the
// room's X-Vlc-Answer), bytes: the pieces one after the other}.
export async function pull(session, number, signal) {
  const answer = await fetched(`sessions/${session}/${number}`, { signal });
  if (!answer.ok) throw await refused(answer);
  const told = JSON.parse(answer.headers.get('X-Vlc-Answer') || '{}');
  return { told, bytes: new Uint8Array(await answer.arrayBuffer()) };
}

// End a session; whether the room heard it does not matter to the page.
export function end(session) {
  fetch(`${BASE}sessions/${session}`, { method: 'DELETE', credentials: 'same-origin', keepalive: true })
    .catch(() => {});
}

export const about = (id, signal) => ask('GET', `media/${id}`, undefined, signal);
export const fileAddress = (id) => `${BASE}files/${id}`;
export const artAddress = (id) => `${BASE}art/${id}`;
