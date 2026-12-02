// rooms/world/www/plans/pond/options.js — what a pond adds to the phone's
// Settings (apps/settings says what a part is): what it asks the AI.

import { el } from '../../ui/dom.js';

const AI_USE = 'When you look at a koi, or at its brooch, for the first time, the AI says in one line what the few '
  + 'cards it came for were about. The text of those cards is sent for that; only the line is kept.';

export const settings = {
  ai(box) {
    box.append(el('p', { class: 'wd-label', text: 'At a pond' }), el('p', { class: 'wd-muted', text: AI_USE }));
  },
};
