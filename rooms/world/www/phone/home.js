// rooms/world/www/phone/home.js — the phone's home screen: every app that is
// on the phone, as its sign on a plate with its name under it. A press
// opens the app. The plates lie like a honeycomb, three in a row and two in
// the row below, so that as many apps as will ever come find their place
// without anybody arranging them.

import { el } from '../ui/dom.js';
import { plate } from './kit.js';

// The home screen for `apps` ([{id, name, sign}], in the order they were put
// on the phone): what a screen is ({build(view)}).
export function homeScreen(apps) {
  return {
    build(view) {
      view.body.append(el('ul', { class: 'wd-phone-apps' }, apps.map((app) => el('li', {}, [
        el('button', { class: 'wd-phone-app', type: 'button', onclick: () => view.go(app.id) }, [
          plate(app.sign), el('span', { class: 'wd-phone-app-name', text: app.name }),
        ]),
      ]))));
    },
  };
}
