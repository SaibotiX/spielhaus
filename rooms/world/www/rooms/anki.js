// rooms/world/www/rooms/anki.js — the house's flashcards as this page asks
// for them: the Anki room (rooms/anki), which runs Anki's own engine. The
// World room has no cards of its own and builds none. Where cards are done
// (the plan "cards"), it shows the Anki room's own screens in a window;
// where they are only read (the phone's Card Feed), it shows what they say.
// It asks that room four things, all with the login the player has there:
//
//   GET /anki/api/studied?from=<day>&after=<number>
//       the answers given, oldest first: {"today": the day of studying it
//       is now (2030-05-20; a day begins at the hour set in Anki),
//       "reviews": [{"id": the answer's number (the moment it was given),
//       "card", "ease": 1 again to 4 easy, "day"}], "more": there are
//       further ones (ask again with the last number as `after`)}. `from`
//       takes the answers of that day and later, `after` those after that
//       answer; with neither, today's.
//   GET /anki/api/studied/cards?cards=<number>,<number>,...
//       those cards, each as a line of text per side: {"cards": [{"card",
//       "question", "answer"}]}; a card that is gone is left out.
//   GET /anki/api/lent/decks
//       the decks cards can be read from, as Anki lists them: {"decks":
//       [{"id", "name": the deck's own name, without those of the decks it
//       lies in, "cards": how many it holds together with the decks inside
//       it, "children": the decks inside it, each the same}]}.
//   GET /anki/api/lent/cards?deck=<id>&from=<number>
//       the cards of that deck and of the decks inside it, from the
//       `from`-th on (0 is the first), at most twenty: {"deck", "total":
//       how many there are, "from", "cards": [{"card", "deck": the deck it
//       lies in, "question", "answer"}]}, each side a line of text. The
//       order is the one a deck is read through in: deck by deck as Anki
//       lists them, in each the notes in the order they were added. Past
//       the last card it answers no cards. Nothing is answered for anybody:
//       reading a card this way counts as nothing in Anki.
//
// Both rooms are on the same door, so the browser sends the Anki room's
// login along and a call needs no key. When the room cannot be asked,
// NoRoom says why: "login" (the player is not logged in there), "down" (it
// does not answer, or something other than the room answers), the room's
// own word ("busy" while it syncs, "missing" while
// Anki itself was not handed in, "engine_down", "closed", "no_deck" for a
// deck that is gone) or "refused".

export const CARDS_PAGE = '/anki/';
export const CARDS_LOGIN = '/anki/login';
export const CARDS_MOST = 20;       // cards one call names

export class NoRoom extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

async function ask(path) {
  let answer;
  try {
    answer = await fetch(path, { credentials: 'same-origin' });
  } catch (error) {
    throw new NoRoom('down');
  }
  if (answer.status === 401) throw new NoRoom('login');
  const nowhere = answer.status === 404 || answer.status === 405;
  let data = null;
  try {
    data = await answer.json();
  } catch (error) {
    throw new NoRoom('down');
  }
  const said = data !== null && typeof data === 'object' && typeof data.error === 'string' ? data.error : '';
  // An address nobody answers with a word of the room: the room is not
  // there. Something of the room that is gone (a deck) is another matter,
  // and says so.
  if (nowhere && (said === '' || said === 'not_found' || said === 'method')) throw new NoRoom('down');
  if (data === null || typeof data !== 'object') throw new NoRoom('refused');
  if (!answer.ok) throw new NoRoom(said || 'refused');
  return data;
}

export const room = {
  studied({ from = '', after = null } = {}) {
    const query = new URLSearchParams();
    if (from) query.set('from', from);
    if (after !== null) query.set('after', String(after));
    const tail = query.toString();
    return ask(`/anki/api/studied${tail ? `?${tail}` : ''}`);
  },
  cards(numbers) {
    return ask(`/anki/api/studied/cards?cards=${numbers.slice(0, CARDS_MOST).join(',')}`);
  },
  decks() {
    return ask('/anki/api/lent/decks');
  },
  deck(deck, from = 0) {
    return ask(`/anki/api/lent/cards?deck=${deck}&from=${from}`);
  },
};
