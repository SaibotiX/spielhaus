// rooms/world/www/games/reading/reader/koreader.js — the house's reader as
// this game asks it: the KOReader room (rooms/koreader), which shows a book
// with everything a reader needs, the dictionary and the Yomu plugin among
// it. The World room has no reader of its own and builds none: the game
// shows the KOReader room's own page in a window and asks that room two
// things, both with the login the player has there:
//
//   GET  /koreader/api/reading?from=<position>&far=<position>&text=no
//        what the reader shows: {"state": "running" | "starting" | ...,
//        "book": the open book's path under the reader's library ("" when
//        none is open), "page", "pages", "start": the position of the top
//        of the page shown, "end": the further of `far` and the end of that
//        page (never before `from`), "text": the book's text from `from` to
//        `end` (left out with text=no), "lost": true when `from` is no
//        place in this book; the page's top then stands in for it}.
//        Without `from` the stretch is the page shown. A book that is
//        shown without text positions (a PDF) comes with its path alone.
//        "state" is "busy" while KOReader runs but does not say in time.
//   POST /koreader/api/open  {"book": "<path>"}
//        open that book of the library; refused with {"error": "no_book"}
//        when the library has none there, "not_running" without KOReader.
//
// A position is the reader's own text for a place in a book; this page only
// hands it back. Both rooms are on the same door, so the browser sends the
// reader's login along and a call needs no key. When the reader cannot be
// asked, NoReader says why: "login" (the player is not logged in there),
// "down" (it does not answer, or something other than the room answers),
// the reader's own word for a refusal
// ("no_book", "not_running") or "refused".

export const READER_PAGE = '/koreader/';
export const READER_LOGIN = '/koreader/login';

export class NoReader extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

async function ask(method, path, body) {
  const request = { method, credentials: 'same-origin', headers: {} };
  if (body !== undefined) {
    request.headers['Content-Type'] = 'application/json';
    request.body = JSON.stringify(body);
  }
  let answer;
  try {
    answer = await fetch(path, request);
  } catch (error) {
    throw new NoReader('down');
  }
  if (answer.status === 401) throw new NoReader('login');
  if (answer.status === 404 || answer.status === 405 || answer.status >= 500) throw new NoReader('down');
  let data = null;
  try {
    data = await answer.json();
  } catch (error) {
    throw new NoReader(answer.ok ? 'down' : 'refused');
  }
  if (data === null || typeof data !== 'object') throw new NoReader('refused');
  if (!answer.ok) throw new NoReader(typeof data.error === 'string' ? data.error : 'refused');
  return data;
}

export const reader = {
  reading({ from = '', far = '', text = true } = {}) {
    const query = new URLSearchParams();
    if (from) query.set('from', from);
    if (far) query.set('far', far);
    if (!text) query.set('text', 'no');
    const tail = query.toString();
    return ask('GET', `/koreader/api/reading${tail ? `?${tail}` : ''}`);
  },
  open(book) {
    return ask('POST', '/koreader/api/open', { book });
  },
};
