// rooms/world/www/memory.js — what this browser remembers between visits,
// for whoever of the page asks: the radio (what it played and how loud), the
// places of the world (what grows where, which film a screen was showing).
// It is kept in the browser and not in the room, because it belongs to the
// device: a phone and a desk each have their own loudness, and a film that
// runs at the desk must not start on the phone.
//
// An entry of the browser's local storage, which every page of this address
// shares, so an entry's name begins with the room's. It holds ids, numbers
// and a few words, nothing else. A browser that keeps nothing (a private
// window) simply forgets.

// The memory under one name: {recall() -> an object, remember(values)}.
export function memory(entry, storage = globalThis.localStorage) {
  return {
    recall() {
      try {
        const value = JSON.parse(storage.getItem(entry));
        return value && typeof value === 'object' ? value : {};
      } catch (error) {
        return {};
      }
    },
    remember(values) {
      try {
        storage.setItem(entry, JSON.stringify(values));
      } catch (error) { /* a browser that keeps nothing */ }
    },
  };
}
