// rooms/world/www/games/reading/reader/follow.js — follows the reader while
// the book lies open: is it there, does it show the right book, and how far
// has the stretch come that is being read for the task. It shows nothing
// itself (the window does) and reaches the reader and the server only
// through what it is handed, so a whole reading can be played in a test.
//
// The stretch begins at the task's mark (the place where the last one
// ended, or the top of the first page shown) and ends with the end of the
// furthest page reached. The reader says where that is; the server counts
// the sentences in between. Each look asks the reader for positions only,
// and for the text only when the end has moved.

import { NoReader } from './koreader.js';

const OPEN_AGAIN_AFTER = 6;      // looks at a wrong book before it is asked for again

export class Follow {
  // task: {book: {reader}, mark, far, sentences, goal}; reader: {reading,
  // open} (koreader.js); report(told): tells the server the stretch and
  // answers a promise of {sentences, goal, reached}; view: {trouble(code),
  // waiting(state), opening(), progress({sentences, goal, reached})}.
  constructor({ task, reader, report, view }) {
    Object.assign(this, { task, reader, report, view });
    this.mark = task.mark;
    this.far = task.far;
    this.told = null;            // the stretch as last told to the server
    this.looks = 0;              // looks at another book since it was asked for
    this.ready = false;          // the reader answered at least once
  }

  // One look at the reader. Never throws: what goes wrong is shown.
  async look() {
    try {
      await this.see();
    } catch (error) {
      if (!(error instanceof NoReader)) throw error;
      this.view.trouble(error.code);
    }
  }

  async see() {
    const now = await this.reader.reading({ from: this.mark, far: this.far, text: false });
    this.ready = true;
    if (now.state !== 'running') {
      this.view.waiting(now.state);
      return;
    }
    if (now.book !== this.task.book.reader) {
      // the reader starts in the book it had open last: ask for this one
      this.looks += 1;
      if (this.looks % OPEN_AGAIN_AFTER === 1) await this.reader.open(this.task.book.reader);
      this.view.opening();
      return;
    }
    this.looks = 0;
    if (!now.start) {
      this.view.trouble('no_text');     // shown in a way that has no text to count
      return;
    }
    if (!this.mark || now.lost) {
      this.mark = now.start;     // the first page, or a book that is no longer the same
      this.far = '';
    } else if (this.told && now.end === this.far) {
      return;                    // nothing new since the last look
    }
    await this.tell();
  }

  // Ask for the stretch with its text and tell the server.
  async tell() {
    const full = await this.reader.reading({ from: this.mark, far: this.far });
    if (full.state !== 'running' || full.book !== this.task.book.reader) return;
    this.far = full.end;
    const told = { book: full.book, mark: this.mark, end: full.end, text: full.text || '',
      page: full.page || 0, pages: full.pages || 0 };
    let counted;
    try {
      counted = await this.report(told);
    } catch (error) {
      if (!error.sentence) throw error;
      this.view.unheard(error.sentence);      // the server did not take it; the next look tries again
      return;
    }
    this.told = told;
    this.view.progress(counted);
  }

  // The book is closed: one last look, then the stretch as it was last
  // told, or null when nothing of this book was ever seen.
  async close() {
    try {
      const now = await this.reader.reading({ from: this.mark, far: this.far, text: false });
      if (this.mark && now.state === 'running' && now.book === this.task.book.reader
          && (!this.told || now.end !== this.far)) await this.tell();
    } catch (error) {
      if (!(error instanceof NoReader)) throw error;
    }
    return this.told;
  }
}
