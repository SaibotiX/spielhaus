// rooms/world/www/plans/pond/koi/kohaku/sprite.js — the Kohaku as its kind is
// pictured: one koi of the kind, lying still. A pond draws each of its koi
// itself (fish.js), every one with patches of its own; this is the kind's
// picture, shown where a pond says what may come to it.

import { kindSprite } from '../../fish.js';
import options from './options.js';

export default kindSprite(options);
