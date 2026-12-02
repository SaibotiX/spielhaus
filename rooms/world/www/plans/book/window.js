// rooms/world/www/plans/book/window.js — the book of a pond, opened: two
// pages. "Old trees" lists the trees that were full, the last one first,
// each in a line with what hangs on it; from here a tree is carried out to
// be planted in the place, where its brooches can be looked at, or taken
// back. "Koi that were lost" lists the koi the pond lost on days with too
// few cards. The entries are kept short on purpose: a tree's brooches are
// looked at on the tree.

import { date, dayWords } from '../../ui/dates.js';
import { clear, el } from '../../ui/dom.js';
import { openWindow } from '../../ui/window.js';

const NOT_FETCHED = 'The book could not be read. Close it and open it again.';

// Open the book. pond: the pond it belongs to (what its feature offers);
// carry(tree): the player takes that old tree along, to plant it out.
// Answers what ui/window.js answers.
export function openBook(layer, { pond, carry }, onclose) {
  const { keep, settings, word } = pond;
  const sheet = openWindow(layer, { title: 'The book of the pond', wide: true, onclose });
  const tabs = el('div', { class: 'wd-book-tabs', role: 'group', 'aria-label': 'The pages of the book' });
  const page = el('div');
  const trouble = el('p', { class: 'wd-error', role: 'alert' });
  let shown = 'trees';
  let asked = 0;               // only the last page asked for is drawn

  // A list that is fetched a part at a time: rows(part) draws a part's rows.
  async function listed(fetchPart, key, rows, none) {
    asked += 1;
    const mine = asked;
    const list = el('ul', { class: 'wd-list' });
    const more = el('button', { class: 'wd-button wd-quiet', type: 'button', text: 'Show older ones', hidden: true });
    clear(page);
    page.append(list, more);
    let before = 0;
    const next = async () => {
      let part;
      try {
        part = await fetchPart(before);
      } catch (error) {
        if (!error.sentence) throw error;
        if (mine === asked) trouble.textContent = error.sentence || NOT_FETCHED;
        return;
      }
      if (mine !== asked) return;
      const items = part[key];
      if (items.length === 0 && before === 0) list.append(el('li', { class: 'wd-muted', text: none }));
      items.forEach((item) => list.append(rows(item)));
      if (items.length) before = items[items.length - 1].id;
      more.hidden = !part.more;
    };
    more.addEventListener('click', next);
    await next();
  }

  const treeRow = (tree) => {
    const brooches = Object.values(tree.kinds).reduce((sum, count) => sum + count, 0);
    const kindsLine = Object.entries(tree.kinds).sort((a, b) => b[1] - a[1]).map(([kind, count]) => `${count} ${word(kind)}`).join(', ');
    const act = el('button', { class: 'wd-button', type: 'button' });
    const put = () => {
      act.textContent = tree.planted ? 'Take it back' : 'Plant it out';
      where.textContent = tree.planted ? 'It stands planted in the place.' : '';
    };
    const where = el('p', { class: 'wd-muted' });
    act.addEventListener('click', async () => {
      trouble.textContent = '';
      if (!tree.planted) {
        carry(tree);
        sheet.close();
        return;
      }
      act.disabled = true;
      try {
        await keep.takeBack(tree.id);
        tree.planted = false;
        put();
      } catch (error) {
        if (!error.sentence) throw error;
        trouble.textContent = error.sentence;
      }
      act.disabled = false;
    });
    put();
    return el('li', { class: 'wd-book-row' }, [
      el('div', {}, [
        el('p', { class: 'wd-row-text' }, [el('strong', { text: `Tree No. ${tree.id}` }), el('span', { text: ` · full on ${date(tree.full)}` })]),
        el('p', { class: 'wd-muted', text: `${brooches} brooches: ${kindsLine}` }),
        where,
      ]),
      act,
    ]);
  };
  const koiRow = (koi) => el('li', { class: 'wd-book-row wd-koi-gone' }, [
    pond.portrait(koi, 96),
    el('div', {}, [
      el('p', { class: 'wd-row-text' }, [el('strong', { text: `${word(koi.kind)} · No. ${koi.id}` })]),
      el('p', { class: 'wd-muted', text: `Came on ${date(koi.born)}. Lost for ${dayWords(koi.lost)}: that day ended with fewer than ${settings.daily} cards.` }),
    ]),
  ]);

  const pages = {
    trees: { name: () => `Old trees (${keep.state.old})`,
      show: () => listed((before) => keep.trees(before), 'trees', treeRow,
        'No tree was full yet. A full tree goes into this book when the next brooch comes, and can be planted out from here.') },
    lost: { name: () => `Koi that were lost (${keep.state.lost})`,
      show: () => listed((before) => keep.lost(before), 'koi', koiRow, settings.daily > 0
        ? `No koi was lost. A day that ends with fewer than ${settings.daily} cards costs the pond its rarest.`
        : 'No koi was lost, and this pond asks for no cards a day.') },
  };
  function draw() {
    clear(tabs);
    trouble.textContent = '';
    for (const [id, one] of Object.entries(pages)) {
      tabs.append(el('button', { class: id === shown ? 'wd-button wd-main' : 'wd-button', type: 'button', text: one.name(),
        onclick: () => { shown = id; draw(); } }));
    }
    pages[shown].show();
  }
  sheet.body.append(tabs, page, trouble);
  if (keep.state) draw();
  else page.append(el('p', { class: 'wd-muted', text: NOT_FETCHED }));
  return sheet;
}
