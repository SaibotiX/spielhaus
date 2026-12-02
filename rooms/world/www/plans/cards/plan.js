// rooms/world/www/plans/cards/plan.js — the plan "cards": a thing at which
// the player does the house's flashcards. The cards are the Anki room's:
// its own screens are shown in a window of the game (window.js), and what
// was answered is asked of that room (rooms/anki.js). This room keeps no card.
//
// The feature itself counts nothing. Whoever of its place lives by the
// cards (a pond) reaches it by name and uses what it offers:
//   studied(ask)     which cards were answered: the Anki room's answer to
//                    {from?, after?} (rooms/anki.js), or a NoRoom
//   cards(numbers)   those cards as a line of text per side
//   watch(listener)  listener(closing) is called every few seconds while
//                    the cards' window is open, and once more when it is
//                    closed (closing: true). It may answer (a promise of)
//                    a line for the window's strip. Answers a function
//                    that ends the watching.
// What it looks like is the grid's business: the grid puts a thing on the
// same tile.

import { NoRoom, room } from '../../rooms/anki.js';
import { openCards } from './window.js';

const REACH = 1.6;           // tiles from its tile's middle within which it can be used

export default {
  build({ x, y, site }) {
    const middle = { x: x + 0.5, y: y + 0.5 };
    const watchers = new Set();
    let trouble = '';          // why the Anki room could not be asked the last time ('' when it could)
    const studied = async (ask) => {
      try {
        const answer = await room.studied(ask);
        trouble = '';
        return answer;
      } catch (error) {
        if (error instanceof NoRoom) trouble = error.code;
        throw error;
      }
    };
    // A room that cannot be asked is no fault of the page: the window says so.
    const quiet = (error) => {
      if (!(error instanceof NoRoom) && !error.sentence) throw error;
      return '';
    };
    // One look at the cards. With nobody watching, the room is asked for
    // nothing but whether it can be asked.
    const look = async (closing) => {
      const lines = await Promise.all([...watchers].map(
        (listener) => Promise.resolve().then(() => listener(closing)).catch(quiet)));
      if (watchers.size === 0) await studied({ after: Number.MAX_SAFE_INTEGER }).catch(quiet);
      return { trouble, line: lines.filter(Boolean).join(' · ') };
    };
    const open = () => site.open((layer, onclose) => openCards(layer, { look }, onclose));
    return {
      studied,
      cards: (numbers) => room.cards(numbers),
      watch(listener) {
        watchers.add(listener);
        return () => watchers.delete(listener);
      },
      offer(player) {
        const distance = Math.hypot(player.x - middle.x, player.y - middle.y);
        return distance <= REACH ? { label: 'Do your cards', act: open, x: middle.x, y: middle.y + 0.45, distance } : null;
      },
    };
  },
};
