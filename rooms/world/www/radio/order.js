// rooms/world/www/radio/order.js — which song comes next: in the list's own
// order or shuffled, once through or again and again.
//
// A Run is the order in which the songs of one list are played. It knows the
// songs only by their place in the list (0, 1, 2, …). Shuffled, every song
// is played once before any comes again, and a new round is shuffled anew.

// The places 0 … count-1 in a chance order, `first` (when given) in front.
function shuffled(count, chance, first = -1) {
  const places = [];
  for (let place = 0; place < count; place += 1) if (place !== first) places.push(place);
  for (let last = places.length - 1; last > 0; last -= 1) {
    const pick = Math.floor(chance() * (last + 1));
    [places[last], places[pick]] = [places[pick], places[last]];
  }
  return first < 0 ? places : [first, ...places];
}

export class Run {
  // count: how many songs the list has; first: the place of the song to
  // begin with; shuffle: whether the order is a chance one; chance(): a
  // number from 0 up to, not including, 1.
  constructor(count, { first = 0, shuffle = false, chance = Math.random } = {}) {
    this.count = count;
    this.chance = chance;
    this.shuffle = shuffle;
    this.jump(Math.min(Math.max(first, 0), Math.max(count - 1, 0)));
  }

  // The place in the list of the song that is on (-1: the list is empty).
  get song() {
    return this.count === 0 ? -1 : this.order[this.at];
  }

  // Go to the song at `place`. Shuffled, the songs after it are all the others.
  jump(place) {
    if (this.shuffle) {
      this.order = shuffled(this.count, this.chance, this.count ? place : -1);
      this.at = 0;
    } else {
      this.order = Array.from({ length: this.count }, (_, index) => index);
      this.at = place;
    }
  }

  // Change between the list's own order and a chance one; the song that is
  // on stays on.
  setShuffle(shuffle) {
    const song = this.song;
    this.shuffle = shuffle;
    this.jump(Math.max(song, 0));
  }

  // The list got longer (songs were added at its end): they are played
  // after the others, or, shuffled, somewhere among those still to come.
  grow(count) {
    for (let place = this.count; place < count; place += 1) {
      const where = this.shuffle ? this.at + 1 + Math.floor(this.chance() * (this.order.length - this.at)) : this.order.length;
      this.order.splice(where, 0, place);
    }
    this.count = Math.max(count, this.count);
    if (this.at < 0) this.at = 0;
  }

  // Step on. Answers the next song's place, or -1 when the list is through
  // and `repeat` is off (the run then stands at its beginning again).
  next(repeat) {
    if (this.count === 0) return -1;
    if (this.at + 1 < this.count) {
      this.at += 1;
      return this.song;
    }
    const last = this.song;
    this.at = 0;
    if (this.shuffle) {
      this.order = shuffled(this.count, this.chance);
      // a new round does not begin with the song the last one ended on
      if (repeat && this.count > 1 && this.order[0] === last) this.order.push(this.order.shift());
    }
    return repeat ? this.song : -1;
  }

  // Step back. At the beginning it goes to the end when `repeat` is on, and
  // stays where it is otherwise.
  previous(repeat) {
    if (this.count === 0) return -1;
    if (this.at > 0) this.at -= 1;
    else if (repeat) this.at = this.count - 1;
    return this.song;
  }
}
