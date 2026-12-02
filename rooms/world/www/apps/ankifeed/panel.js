// rooms/world/www/apps/ankifeed/panel.js — Card Feed's first screen: which
// deck the feed runs on (it leads on to the screen that chooses one), the
// button that takes the feed out and puts it away, how far it has come, the
// AI's part (the switch, and the prompt for the chosen deck), and the pace.
// Everything here is told to Card Feed (ankifeed.js) and shown as it then
// stands; the screen keeps nothing of its own.

import { lead } from '../../phone/kit.js';
import { CARDS_LOGIN } from '../../rooms/anki.js';
import { el } from '../../ui/dom.js';
import { PACES } from './feed.js';

const NO_DECK = 'None chosen yet. Choose the deck the feed reads.';
const HANDS = 'On the feed: a tap goes on at once; holding it, or resting the mouse on it, makes it wait. Drag it where you '
  + 'want it, drag an end to change its width, and drag it over an edge of the window to put it away.';
const AI_ABOUT = 'The AI rewrites each card as the shortest question and answer that carry its point, five cards at a '
  + 'time, before the feed shows them. What comes back is kept: a card is sent once. It counts against your Claude '
  + 'plan\'s usage, and a rewritten card can be wrong: the card in Anki is the truth.';
const WORLD_AI_OFF = 'The AI is switched off for the whole world (Settings, The AI), so the cards are shown as they are.';
const PROMPT_ABOUT = 'The AI reads a dozen of the deck\'s cards and writes down how such cards are best turned into '
  + 'short pairs. It holds for the decks inside this one too, unless one has its own. Cards rewritten before are done '
  + 'again as the feed comes by.';
const WRITING = 'The AI is reading a sample of the deck…';
const PACE_NAMES = { calm: 'Calm', steady: 'Steady', quick: 'Quick' };

// Build the screen into `view` (phone/phone.js says what that is).
export function panel(view, ankifeed) {
  const trouble = el('p', { class: 'wd-error', role: 'alert' });
  const deck = el('div', {});
  const toggle = el('button', { class: 'wd-button wd-main', type: 'button', onclick: () => view.beside.toggle() });
  const stands = el('p', { class: 'wd-muted', role: 'status' });
  const login = el('a', { class: 'wd-button', href: CARDS_LOGIN, target: '_blank', rel: 'noopener', text: 'Open the Anki room', hidden: true });
  const ai = el('input', { id: 'wdFeedAi', type: 'checkbox', class: 'wd-check' });
  const aiNote = el('p', { class: 'wd-muted', role: 'status' });
  const promptHead = el('p', { class: 'wd-label', text: 'The prompt for this deck' });
  const promptWhich = el('p', { class: 'wd-muted' });
  const promptText = el('p', { class: 'wd-feed-prompt' });
  const promptNote = el('p', { class: 'wd-muted', role: 'status' });
  const write = el('button', { class: 'wd-button', type: 'button' });
  const drop = el('button', { class: 'wd-button wd-quiet', type: 'button', text: 'Use the standard prompt' });
  const prompt = el('div', { class: 'wd-option' }, [promptHead, promptWhich, promptText, promptNote,
    el('div', { class: 'wd-buttons' }, [write, drop]), el('p', { class: 'wd-muted', text: PROMPT_ABOUT })]);
  const pace = el('select', { id: 'wdFeedPace', class: 'wd-select' },
    Object.keys(PACES).map((name) => el('option', { value: name, text: PACE_NAMES[name] })));
  let leadsTo = null;          // what the deck's field says now

  // Tell Card Feed what was chosen; a refusal is said on the screen.
  const choose = async (options) => {
    try {
      await ankifeed.choose(options);
      trouble.textContent = '';
    } catch (error) {
      if (!error.sentence) throw error;
      trouble.textContent = error.sentence;
    }
  };
  ai.addEventListener('change', () => choose({ ankifeed_ai: ai.checked }));
  pace.addEventListener('change', () => choose({ ankifeed_pace: pace.value }));
  write.addEventListener('click', () => ankifeed.writeNotes(ankifeed.deck));
  drop.addEventListener('click', () => ankifeed.dropNotes(ankifeed.deck));

  view.body.append(
    trouble, deck,
    el('div', { class: 'wd-buttons' }, [toggle, login]), stands,
    el('div', { class: 'wd-option' }, [
      el('label', { for: 'wdFeedAi', class: 'wd-label wd-check-label' }, [ai, el('span', { text: 'Let the AI shorten the cards' })]),
      aiNote, el('p', { class: 'wd-muted', text: AI_ABOUT })]),
    prompt,
    el('div', { class: 'wd-option' }, [
      el('label', { for: 'wdFeedPace', class: 'wd-label', text: 'How long a side stays' }), pace]),
    el('p', { class: 'wd-muted', text: HANDS }),
  );

  // The field that leads to the choice of a deck: made anew only when what
  // it says has changed (a field made anew under a finger loses its press).
  const drawDeck = () => {
    const chosen = ankifeed.deck !== 0;
    const row = ankifeed.decks && ankifeed.decks.by.get(ankifeed.deck);
    const about = !chosen ? NO_DECK
      : row ? `${ankifeed.deckName} · ${row.cards.toLocaleString()} ${row.cards === 1 ? 'card' : 'cards'}`
        : ankifeed.decks ? 'The deck that was chosen is gone. Choose another.' : 'A deck is chosen.';
    if (about === leadsTo) return;
    leadsTo = about;
    deck.replaceChildren(lead({ label: 'Deck', about, press: () => view.go('ankifeed/deck') }));
  };
  const drawPrompt = () => {
    const chosen = ankifeed.deck;
    prompt.hidden = !ankifeed.state.options.ankifeed_ai || chosen === 0 || !ankifeed.decks || !ankifeed.decks.by.has(chosen);
    if (prompt.hidden) return;
    const holds = ankifeed.notesFor(chosen);
    const notes = ankifeed.guides.get(holds);
    const writing = ankifeed.writing.has(chosen);
    promptWhich.textContent = holds === 0 ? 'The standard prompt: none was made for this deck or for one it lies in.'
      : holds === chosen ? `Its own, written on ${notes.made.slice(0, 10)}:`
        : `That of ${ankifeed.decks.by.get(holds).name}, the deck it lies in:`;
    promptText.textContent = notes ? notes.guide : '';
    promptText.hidden = !notes;
    promptNote.textContent = writing ? WRITING : ankifeed.note;
    write.textContent = holds === chosen ? 'Create it anew' : 'Create a prompt for this deck';
    write.disabled = writing;
    drop.hidden = holds !== chosen;
    drop.disabled = writing;
  };
  const draw = () => {
    drawDeck();
    const out = view.beside.out;
    toggle.textContent = out ? 'Put the feed away' : 'Show the feed';
    const standing = ankifeed.standing;
    stands.textContent = !out ? 'The feed lies along the bottom of the window, like the subtitles of a film.'
      : ankifeed.shown && standing ? `Card ${standing.at.toLocaleString()} of ${standing.total.toLocaleString()} comes next.`
        : ankifeed.says();
    login.hidden = ankifeed.cardsTrouble !== 'login';
    ai.checked = Boolean(ankifeed.state.options.ankifeed_ai);
    aiNote.textContent = !ankifeed.state.options.ankifeed_ai ? ''
      : !ankifeed.state.options.ai ? WORLD_AI_OFF : (out ? ankifeed.aiSays() : '');
    pace.value = ankifeed.state.options.ankifeed_pace in PACES ? ankifeed.state.options.ankifeed_pace : 'steady';
    drawPrompt();
  };

  let unwatch = [];
  return {
    show() {
      unwatch = [ankifeed.watch(draw), view.beside.watch(draw)];
      draw();
      ankifeed.learn();
    },
    hide() {
      for (const stop of unwatch) stop();
    },
  };
}
