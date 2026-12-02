// rooms/world/www/apps/ankifeed/decks.js — the decks as the feed needs to
// know them: every deck of the cards' room by its number, with its name,
// how deep it lies and which deck it lies in. From that: what a deck is
// called in full, and which deck's notes hold for it (its own, or those of
// the nearest deck it lies in that has some).

// tree: what the cards' room answers ([{id, name, cards, children}],
// rooms/anki.js). Answers {rows: every deck in the order they are listed,
// {id, name, cards, depth, parent: the deck it lies in, or 0}; by: a Map
// from a deck's number to its row}.
export function listed(tree) {
  const rows = [];
  const walk = (decks, depth, parent) => {
    for (const deck of decks) {
      rows.push({ id: deck.id, name: deck.name, cards: deck.cards, depth, parent });
      walk(deck.children || [], depth + 1, deck.id);
    }
  };
  walk(tree, 0, 0);
  return { rows, by: new Map(rows.map((row) => [row.id, row])) };
}

// The deck `id` and the decks it lies in, itself first: their rows. Empty
// for a deck that is not listed.
export function lineage(decks, id) {
  const line = [];
  for (let row = decks.by.get(id); row && line.length < 64; row = decks.by.get(row.parent)) line.push(row);
  return line;
}

// What a deck is called in full: the names from the outermost deck inward.
export function fullName(decks, id) {
  return lineage(decks, id).reverse().map((row) => row.name).join(' › ');
}

// The deck whose notes hold for the deck `id`: itself, or the nearest deck
// it lies in, that `has(deck)` notes; 0 when none of them has.
export function notesOf(decks, id, has) {
  const found = lineage(decks, id).find((row) => has(row.id));
  return found ? found.id : 0;
}
