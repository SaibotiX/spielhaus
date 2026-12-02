// rooms/world/www/plans/pond/facts.js — what is known of one koi, shown: its
// kind and how rare that is in this pond, when it came, how long it swam
// before it became a brooch (or for which day it was lost), how the cards
// it came for were answered, and in one line what those cards were about.
//
// The line is the AI's. It is asked for the first time somebody looks at
// the koi, and kept by the room from then on. For that the cards' text is
// fetched from the room that holds the cards, with the player's login
// there, and handed to this room, which keeps none of it. A koi in the pond
// is shown with its cards listed (it has room for much); a brooch and a
// lost koi are shown with fewer words.

import { dayWords, lasted, moment } from '../../ui/dates.js';
import { el } from '../../ui/dom.js';
import { picture } from '../../ui/picture.js';
import { drawBrooch } from './brooch.js';
import { TALL, drawStill } from './fish.js';

const LOOK_SECONDS = 1.5;    // between two looks for the AI's line
const QUESTION_MOST = 90;    // characters of a card's question that a row shows
const EASES = ['', 'Again', 'Hard', 'Good', 'Easy'];
const NO_CARDS = {
  login: 'Its cards can be looked up once you are logged in to the Anki room in this browser.',
};
const NO_LINE = {
  ai_off: 'The AI is switched off (the phone\'s Settings). With it, a koi gets a line about its cards.',
  no_ai: 'The AI room cannot be reached right now, so this koi has no line about its cards yet.',
};

// How the cards were answered: [{ease}] -> "4 × Good, 1 × Again"
export function answered(cards) {
  return [4, 3, 2, 1].map((ease) => [ease, cards.filter((card) => card.ease === ease).length])
    .filter(([, count]) => count > 0).map(([ease, count]) => `${count} × ${EASES[ease]}`).join(', ');
}

// A koi's picture, `width` CSS pixels wide: lying still, as it swims.
export function koiPicture(options, koi, width, className = '') {
  const height = Math.round(width * TALL * 1.05);
  return picture(width, height, (ctx) => drawStill(ctx, options, koi.id, { x: width / 2, y: height / 2,
    long: width * 0.94, pixels: width * 0.94 * (globalThis.devicePixelRatio || 1) }), className);
}

// A koi's brooch, `size` CSS pixels wide.
export function broochPicture(options, koi, size, className = '') {
  return picture(size, size, (ctx) => drawBrooch(ctx, { options, seed: koi.id, cx: size / 2, cy: size / 2,
    radius: size / 2 - 1 }), className);
}

// Fill `box` with what is known of `koi` ({id, kind, born, hung?, lost?}, as
// the room lists it). api: the pond's calls; options: its kind's (what it
// is called and looks like); share(kind): how many of a hundred koi that
// come are of it; source(): the feature that holds the cards
// ({cards(numbers)}), or null. Answers {close()}: nobody looks any more
// (the wait for the AI's line ends).
export function showFacts(box, koi, { api, options, share, source }) {
  const swims = koi.hung === undefined && koi.lost === undefined;
  let open = true;
  let timer = null;
  const line = el('p', { class: 'wd-koi-line', role: 'status' });
  const how = el('p', { class: 'wd-muted' });
  const note = el('p', { class: 'wd-muted' });
  const list = el('ul', { class: 'wd-koi-cards' });
  const rare = share(koi.kind);
  const words = [`Came on ${moment(koi.born)}.`];
  if (koi.hung !== undefined) words.push(`A brooch since ${moment(koi.hung)}: it swam in the pond for ${lasted(koi.born, koi.hung)}.`);
  if (koi.lost !== undefined) words.push(`Lost for ${dayWords(koi.lost)}: that day ended with fewer cards than the pond asks for.`);
  box.append(
    el('div', { class: koi.lost === undefined ? 'wd-koi-shown' : 'wd-koi-shown wd-koi-gone' }, [
      koi.hung === undefined ? koiPicture(options, koi, 340) : broochPicture(options, koi, 112)]),
    el('h3', { class: 'wd-koi-name', text: `${options.word} · No. ${koi.id}` }),
    el('p', { class: 'wd-muted', text: `${options.about} ${rare === null ? 'This pond no longer has its kind.'
      : `About ${rare} in 100 koi that come to this pond are of its kind.`}` }),
    ...words.map((text) => el('p', { text })),
    how, line, list, note,
  );

  const say = (text) => { line.textContent = text; };
  // Wait for the line that is on its way.
  const wait = () => {
    timer = setTimeout(async () => {
      const now = await api.koi(koi.id).catch(() => null);
      if (!open) return;
      if (now && now.asking === 'asking') wait();
      else say(now && now.summary ? `What they were about: ${now.summary}` : '');
    }, LOOK_SECONDS * 1000);
  };
  const fill = async () => {
    const known = await api.koi(koi.id);
    if (!open) return;
    how.textContent = known.cards.length ? `The ${known.cards.length} cards it came for were answered: ${answered(known.cards)}.` : '';
    if (known.summary) say(`What they were about: ${known.summary}`);
    if (known.summary && !swims) return;
    // the cards themselves: for the list, and for the line that is not there yet
    const from = source();
    let cards = [];
    try {
      if (!from) return;
      const found = (await from.cards(known.cards.map((card) => card.card))).cards;
      cards = known.cards.map((card) => ({ ...card, ...found.find((one) => one.card === card.card) }))
        .filter((card) => typeof card.question === 'string');
    } catch (error) {
      if (!error.code) throw error;
      if (open) note.textContent = NO_CARDS[error.code] || 'Its cards cannot be looked up right now: the Anki room does not answer for them.';
      return;
    }
    if (!open) return;
    if (swims) {
      for (const card of cards) {
        const question = card.question.length > QUESTION_MOST ? `${card.question.slice(0, QUESTION_MOST).trimEnd()}…` : card.question;
        list.append(el('li', {}, [el('span', { class: 'wd-koi-ease', text: EASES[card.ease] }),
          el('span', { text: question || '(a picture, or a sound)' })]));
      }
    }
    if (cards.length < known.cards.length) {
      note.textContent = cards.length === 0 ? 'Its cards are no longer in your collection.'
        : `${known.cards.length - cards.length} of its cards are no longer in your collection.`;
    }
    if (known.summary || cards.length === 0) return;
    try {
      if (known.asking !== 'asking') {
        await api.summarize(koi.id, cards.map(({ question, answer }) => ({ question, answer: answer || '' })));
      }
      if (!open) return;
      say('The AI is looking at what its cards have in common…');
      wait();
    } catch (error) {
      if (!error.sentence) throw error;
      if (open && NO_LINE[error.code]) note.textContent = [note.textContent, NO_LINE[error.code]].filter(Boolean).join(' ');
    }
  };
  fill().catch((error) => {
    if (!error.sentence) throw error;
    if (open) note.textContent = error.sentence;
  });
  return {
    close() {
      open = false;
      clearTimeout(timer);
    },
  };
}
