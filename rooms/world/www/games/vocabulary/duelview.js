// rooms/world/www/games/vocabulary/duelview.js — the duel's screen: the two
// sides with the shape between them, the card in hand with its four
// choices, what the opponent just said, and the answer to the card before.
// Keys 1 to 4 pick a choice, as a tap on it does.

import { el } from '../../ui/dom.js';
import { portrait } from '../../ui/speaker.js';
import { drawShape } from './shape.js';

const SHAPE_PIXELS = 360;
const MARKS = { true: '✓', false: '✗' };

// Give `node` the look `name` instead of any other of `looks`, starting its
// CSS animation over: for that the class must be gone for one layout.
function look(node, looks, name) {
  node.classList.remove(...looks);
  node.getBoundingClientRect();
  node.classList.add(name);
}

const VERDICT = ['wd-right', 'wd-wrong'];
const FLASH = ['wd-flash-right', 'wd-flash-wrong'];

export class DuelView {
  // sides: {player: {name, sprite, color}, opponent: {name, sprite, color}};
  // choose(index): the player picked a choice.
  constructor(layer, { title, sides, choose }) {
    this.colors = { player: sides.player.color, opponent: sides.opponent.color, line: '#22313c' };
    this.shape = el('canvas', { class: 'wd-shape', width: SHAPE_PIXELS, height: SHAPE_PIXELS,
      role: 'img', 'aria-label': 'The shape you are fighting over' });
    this.theirMark = el('span', { class: 'wd-mark' });
    this.myMark = el('span', { class: 'wd-mark' });
    this.remark = el('p', { class: 'wd-remark', hidden: true });
    this.ask = el('p', { class: 'wd-ask' });
    this.show = el('p', { class: 'wd-show', lang: 'ja' });
    this.context = el('p', { class: 'wd-context', lang: 'ja' });
    this.buttons = [0, 1, 2, 3].map((index) => el('button', { class: 'wd-choice', type: 'button',
      onclick: () => choose(index) }));
    this.reveal = el('p', { class: 'wd-reveal', role: 'status' });
    this.card_ = el('div', { class: 'wd-card' }, [this.ask, this.show, this.context]);
    const side = (who, mark) => el('div', { class: 'wd-side' }, [
      portrait(who.sprite), el('p', { class: 'wd-side-name' }, [el('span', { text: who.name }), mark]),
    ]);
    this.root = el('div', { class: 'wd-backdrop' }, [
      el('section', { class: 'wd-window wd-wide wd-duel', role: 'dialog', 'aria-label': title }, [
        el('header', { class: 'wd-duel-top' }, [side(sides.player, this.myMark), this.shape,
          side(sides.opponent, this.theirMark)]),
        this.remark, this.card_, el('div', { class: 'wd-choices' }, this.buttons), this.reveal,
      ]),
    ]);
    this.keys = (event) => {
      const index = ['Digit1', 'Digit2', 'Digit3', 'Digit4'].indexOf(event.code);
      if (index >= 0 && !event.repeat) {
        choose(index);
        event.preventDefault();
      }
    };
    window.addEventListener('keydown', this.keys);
    layer.append(this.root);
  }

  card(card) {
    this.ask.textContent = card.ask;
    this.show.textContent = card.show;
    this.context.replaceChildren();
    if (card.context) {
      const { text, start, length } = card.context;
      this.context.append(text.slice(0, start), el('mark', { text: text.slice(start, start + length) }),
        text.slice(start + length));
    }
    this.buttons.forEach((button, index) => {
      button.replaceChildren(el('span', { class: 'wd-choice-key', text: String(index + 1) }),
        el('span', { text: card.choices[index], lang: card.kind === 'reading' ? 'ja' : null }));
    });
  }

  answered(card, index, right) {
    this.myMark.textContent = MARKS[right];
    look(this.myMark, VERDICT, VERDICT[right ? 0 : 1]);
    look(this.card_, FLASH, FLASH[right ? 0 : 1]);
    // a word written in kana is its own reading: no need to say it twice
    const reading = card.reveal.reading && card.reveal.reading !== card.reveal.word
      ? ` （${card.reveal.reading}）` : '';
    this.reveal.replaceChildren(
      el('span', { class: right ? 'wd-right' : 'wd-wrong', text: MARKS[right] }),
      el('span', { lang: 'ja', text: ` ${card.reveal.word}` }),
      el('span', { class: 'wd-muted', lang: 'ja', text: reading }),
      el('span', { text: ` ${card.reveal.gloss}` }),
      el('span', { class: 'wd-muted', lang: 'ja', text: card.reveal.form ? ` · ${card.reveal.form}` : '' }),
    );
  }

  share(share) {
    drawShape(this.shape.getContext('2d'), SHAPE_PIXELS, share, this.colors);
  }

  opponent(right) {
    this.theirMark.textContent = MARKS[right];
    look(this.theirMark, VERDICT, VERDICT[right ? 0 : 1]);
  }

  say(text) {
    this.remark.textContent = text;
    this.remark.hidden = false;
  }

  close() {
    window.removeEventListener('keydown', this.keys);
    this.root.remove();
  }
}
