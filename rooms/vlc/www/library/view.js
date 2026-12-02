// rooms/vlc/www/library/view.js — the house's library on the page: the
// shelves (series, movies, tube, music), their folders and files, what was
// begun and not finished, and a search through a shelf.
//
// A shelf is fetched whole when it is opened and walked through in the
// page, so going into a folder and back costs nothing. Names come from
// folder and file names and are shown as text. A picture stands for a
// folder or a file where the library has one lying beside it (a poster, a
// cover); nothing is fetched from outside the house.

import { api, artAddress } from '../api.js';
import { clock, el, fill } from '../ui/dom.js';
import { icon } from '../ui/icons.js';

const FOUND_MOST = 200;      // files a search shows
const fold = (text) => text.toLowerCase().normalize('NFKD');

// Every file below a folder, with the names of the folders it lies in.
function* everyFile(folder, path = []) {
  for (const file of folder.files) yield { file, path, folder };
  for (const child of folder.folders) yield* everyFile(child, [...path, child.name]);
}

function countFiles(folder) {
  return folder.files.length + folder.folders.reduce((sum, child) => sum + countFiles(child), 0);
}

export class Library {
  // root: the element it fills; play(files, at, shelf): the visitor chose
  // the file at `at` of `files` (the files of one folder, in order).
  constructor(root, { play }) {
    Object.assign(this, { root, play });
    this.shelves = [];
    this.recent = [];
    this.note = '';
    this.sentence = '';
    this.catalogues = new Map();   // shelf -> what the room said it holds
    this.places = {};              // id -> [second, length, seen]
    this.shelf = '';               // '' is the first page
    this.path = [];                // the folders gone into
    this.sought = '';
    this.trouble = '';
  }

  async load() {
    try {
      const [told, places] = await Promise.all([api.shelves(), api.places()]);
      Object.assign(this, { shelves: told.shelves, recent: told.recent, note: told.note, sentence: told.sentence,
        places: places.places, trouble: '' });
    } catch (error) {
      this.trouble = error.sentence || 'The library could not be fetched.';
    }
    this.draw();
  }

  // Where things were left has changed (something was played).
  async refresh() {
    try {
      const [told, places] = await Promise.all([api.shelves(), api.places()]);
      Object.assign(this, { recent: told.recent, places: places.places });
      this.draw();
    } catch (error) {
      // the page shows what it knew
    }
  }

  async open(shelf, path = []) {
    this.shelf = shelf;
    this.path = path;
    this.sought = '';
    if (shelf && !this.catalogues.has(shelf)) {
      try {
        this.catalogues.set(shelf, await api.shelf(shelf));
        this.trouble = '';
      } catch (error) {
        this.trouble = error.sentence || 'The shelf could not be fetched.';
      }
    }
    this.draw();
  }

  search(text) {
    this.sought = text.trim();
    this.draw();
  }

  // The folder the visitor is in, or null when it is gone.
  folder() {
    const catalogue = this.catalogues.get(this.shelf);
    let folder = catalogue ? catalogue.root : null;
    for (const name of this.path) {
      folder = folder ? folder.folders.find((child) => child.name === name) : null;
    }
    return folder || (catalogue ? catalogue.root : null);
  }

  // The files of the folder that holds `id`, for playing on from it.
  async around(shelf, id) {
    if (!this.catalogues.has(shelf)) this.catalogues.set(shelf, await api.shelf(shelf));
    for (const { file, folder } of everyFile(this.catalogues.get(shelf).root)) {
      if (file.id === id) return { files: folder.files, at: folder.files.indexOf(file) };
    }
    return null;
  }

  start(files, at) {
    const catalogue = this.catalogues.get(this.shelf);
    // an episode leads on to the next one and a song to the next song; a
    // film and a clip stand alone
    const follows = catalogue ? catalogue.follows : false;
    if (follows) this.play(files, at, this.shelf);
    else this.play([files[at]], 0, this.shelf);
  }

  progress(id) {
    const place = this.places[id];
    if (!place) return null;
    if (place[2]) return el('span', { class: 'vl-seen', title: 'Seen' }, [icon('check')]);
    if (!(place[0] > 0 && place[1] > 0)) return null;
    const bar = el('span', { class: 'vl-progress', title: `${clock(place[0])} of ${clock(place[1])}` },
      [el('span', { class: 'vl-progress-done' })]);
    bar.firstChild.style.width = `${Math.min(100, Math.round(100 * place[0] / place[1]))}%`;
    return bar;
  }

  picture(id, kind) {
    const image = el('img', { class: 'vl-card-picture', src: artAddress(id), alt: '', loading: 'lazy' });
    // a picture that is gone leaves the sign of its kind
    image.addEventListener('error', () => image.replaceWith(el('span', { class: 'vl-card-sign' }, [icon(kind)])));
    return image;
  }

  fileRow(file, files, at, path = '') {
    return el('button', { class: 'vl-file', type: 'button', onclick: () => this.start(files, at) }, [
      file.picture ? this.picture(file.id, file.kind === 'audio' ? 'song' : 'film')
        : el('span', { class: 'vl-file-sign' }, [icon(file.kind === 'audio' ? 'song' : 'film')]),
      el('span', { class: 'vl-file-words' }, [
        el('span', { class: 'vl-file-title', text: file.title }),
        path ? el('span', { class: 'vl-file-path', text: path }) : null,
      ]),
      this.progress(file.id),
    ]);
  }

  drawHome() {
    const parts = [];
    if (this.note) parts.push(el('p', { class: 'vl-note', text: this.note }));
    if (this.recent.length) {
      parts.push(el('h2', { class: 'vl-heading', text: 'Go on watching' }));
      parts.push(el('div', { class: 'vl-cards' }, this.recent.map((file) => el('button', {
        class: 'vl-card', type: 'button',
        onclick: async () => {
          const found = await this.around(file.shelf, file.id).catch(() => null);
          const follows = (this.catalogues.get(file.shelf) || {}).follows;
          if (found && follows) this.play(found.files, found.at, file.shelf);
          else this.play([file], 0, file.shelf);
        },
      }, [
        file.picture ? this.picture(file.id, file.kind === 'audio' ? 'song' : 'film')
          : el('span', { class: 'vl-card-sign' }, [icon(file.kind === 'audio' ? 'song' : 'film')]),
        el('span', { class: 'vl-card-name', text: file.title }),
        this.progress(file.id),
      ]))));
    }
    parts.push(el('h2', { class: 'vl-heading', text: 'The library' }));
    if (this.sentence) parts.push(el('p', { class: 'vl-note', text: this.sentence }));
    parts.push(el('div', { class: 'vl-cards' }, this.shelves.map((shelf) => el('button', {
      class: 'vl-card vl-card-shelf', type: 'button', onclick: () => this.open(shelf.id),
    }, [
      el('span', { class: 'vl-card-sign' }, [icon(shelf.id === 'music' ? 'song' : 'film')]),
      el('span', { class: 'vl-card-name', text: shelf.label }),
      el('span', { class: 'vl-card-count', text: shelf.files === 1 ? '1 file' : `${shelf.files} files` }),
    ]))));
    return parts;
  }

  drawShelf() {
    const catalogue = this.catalogues.get(this.shelf);
    const folder = this.folder();
    if (!catalogue || !folder) return [el('p', { class: 'vl-note', text: this.trouble || 'This shelf is empty.' })];
    const crumbs = el('nav', { class: 'vl-crumbs' }, [
      el('button', { class: 'vl-crumb', type: 'button', text: catalogue.label, onclick: () => this.open(this.shelf) }),
      ...this.path.map((name, depth) => el('button', { class: 'vl-crumb', type: 'button', text: name,
        onclick: () => this.open(this.shelf, this.path.slice(0, depth + 1)) })),
    ]);
    if (this.sought) {
      const words = fold(this.sought).split(/\s+/).filter(Boolean);
      const found = [];
      for (const hit of everyFile(catalogue.root)) {
        const where = fold(`${hit.path.join(' ')} ${hit.file.title}`);
        if (words.every((word) => where.includes(word))) found.push(hit);
        if (found.length >= FOUND_MOST) break;
      }
      return [crumbs, found.length
        ? el('div', { class: 'vl-files' }, found.map((hit) => this.fileRow(hit.file, hit.folder.files,
          hit.folder.files.indexOf(hit.file), hit.path.join(' / '))))
        : el('p', { class: 'vl-note', text: 'Nothing on this shelf is called that.' })];
    }
    const parts = [crumbs];
    if (catalogue.cut) parts.push(el('p', { class: 'vl-note', text: 'This shelf holds more files than the room lists.' }));
    if (folder.folders.length) {
      parts.push(el('div', { class: 'vl-cards' }, folder.folders.map((child) => el('button', {
        class: 'vl-card', type: 'button', onclick: () => this.open(this.shelf, [...this.path, child.name]),
      }, [
        child.cover ? this.picture(child.cover, 'folder') : el('span', { class: 'vl-card-sign' }, [icon('folder')]),
        el('span', { class: 'vl-card-name', text: child.name }),
        el('span', { class: 'vl-card-count', text: String(countFiles(child)) }),
      ]))));
    }
    if (folder.files.length) {
      parts.push(el('div', { class: 'vl-files' }, folder.files.map((file, at) => this.fileRow(file, folder.files, at))));
    }
    if (!folder.folders.length && !folder.files.length) parts.push(el('p', { class: 'vl-note', text: 'Nothing lies here yet.' }));
    return parts;
  }

  draw() {
    const parts = this.trouble && !this.shelves.length ? [el('p', { class: 'vl-error', role: 'alert', text: this.trouble })]
      : (this.shelf ? this.drawShelf() : this.drawHome());
    fill(this.root, parts);
  }
}
