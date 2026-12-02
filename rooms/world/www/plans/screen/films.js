// rooms/world/www/plans/screen/films.js — one kind of the house's films as the
// page holds it: the server's answer (groups, their parts, their films)
// turned into films that each know where they belong, and the ways to pick
// some of them: a group, a search, and what a showing plays from a chosen
// film on.
//
// A film is {id, title, group, part}; a missing name (a film in no part, a
// file in no folder) is the empty string.

export class Shelf {
  // answer: {"id", "label", "follows", "films", "cut", "hidden", "groups":
  // [{"name", "parts": [{"name", "films": [{"id", "title"}]}]}]}
  constructor(answer) {
    this.id = answer.id;
    this.label = answer.label;
    this.follows = answer.follows === true;
    this.cut = answer.cut === true;
    this.hidden = answer.hidden || 0;
    this.groups = (answer.groups || []).map((group) => ({
      name: group.name,
      parts: group.parts.map((part) => ({
        name: part.name,
        films: part.films.map((film) => ({ id: film.id, title: film.title, group: group.name, part: part.name })),
      })),
    }));
    for (const group of this.groups) group.films = group.parts.flatMap((part) => part.films);
    this.films = this.groups.flatMap((group) => group.films);
  }

  // The films whose title, group or part holds every word of `text`.
  search(text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length === 0) return [];
    return this.films.filter((film) => {
      const hay = `${film.title}\n${film.group}\n${film.part}`.toLowerCase();
      return words.every((word) => hay.includes(word));
    });
  }

  // What a showing plays when `film` is chosen: {list, at}. Where a film
  // leads on to the next (an episode of a season) that is its whole part,
  // standing at the film; elsewhere the film alone.
  run(film) {
    if (!this.follows) return { list: [film], at: 0 };
    const group = this.groups.find((one) => one.name === film.group);
    const part = group && group.parts.find((one) => one.name === film.part);
    const list = part ? part.films : [film];
    return { list, at: Math.max(0, list.findIndex((one) => one.id === film.id)) };
  }
}

// "Group — Part", as far as the two are known and say more than the title.
export function credit(film) {
  return [film.group, film.part].filter((name) => name && name !== film.title).join(' — ');
}
