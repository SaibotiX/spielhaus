// rooms/vlc/www/player/panels.js — the five sheets that open beside the
// picture: subtitles, sound, picture, how it is played, and what the file
// is. Each is drawn anew from how things stand whenever something changes;
// what a control does it does through the stage it is handed.

import { clock, el } from '../ui/dom.js';
import { icon } from '../ui/icons.js';
import { BANDS, PRESETS } from './presets.js';
import { RANGE } from './sound.js';
import { NEUTRAL, SHAPES, ZOOMS } from './picture.js';
import { LOOPS } from '../library/queue.js';

export const TITLES = { subtitles: 'Subtitles', sound: 'Sound', picture: 'Picture', playing: 'Playing',
  about: 'About this file' };
const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];
const HEIGHTS = [[360, '360 lines'], [480, '480 lines'], [720, '720 lines'], [1080, '1080 lines']];
const WAYS = [['auto', 'The best way (the room chooses)'], ['direct', 'As the file is'],
  ['copy', 'Through VLC, the picture untouched'], ['convert', 'Converted by VLC']];
const LOOP_WORDS = { none: 'Stop after the last one', all: 'Begin again after the last one', one: 'This one again and again' };
const FAMILIES = { h264: 'H.264', hevc: 'H.265 (HEVC)', av1: 'AV1', vp9: 'VP9', vp8: 'VP8', mpeg4: 'MPEG-4',
  mpeg2: 'MPEG-2', wmv: 'Windows Media Video', theora: 'Theora', mjpeg: 'Motion JPEG', aac: 'AAC', mp3: 'MP3',
  opus: 'Opus', vorbis: 'Vorbis', flac: 'FLAC', ac3: 'Dolby Digital (AC-3)', eac3: 'Dolby Digital Plus (E-AC-3)',
  dts: 'DTS', truehd: 'Dolby TrueHD', alac: 'Apple Lossless', wma: 'Windows Media Audio', pcm: 'uncompressed',
  other: 'a kind the room has no name for' };
export const WAY_WORDS = { direct: 'Played as the file is.', copy: 'Through VLC: the picture untouched, the sound converted.',
  convert: 'Converted by VLC, picture and sound.', sound: 'The sound is converted by VLC.' };

// How the film is being played, as a sentence.
export function wayWords(player) {
  if (player.way === 'convert' && player.own) return 'Converted by VLC; the film\'s own sound.';
  return WAY_WORDS[player.way] || '';
}

function row(label, control, note = '') {
  return el('label', { class: 'vl-row' }, [el('span', { class: 'vl-row-label', text: label }), control,
    note ? el('span', { class: 'vl-row-note', text: note }) : null]);
}

function slider(min, max, step, value, oninput) {
  const node = el('input', { class: 'vl-slider', type: 'range', min, max, step, value });
  node.addEventListener('input', () => oninput(Number(node.value)));
  return node;
}

function select(options, value, onchange) {
  const node = el('select', { class: 'vl-select' }, options.map(([key, words]) =>
    el('option', { value: key, text: words, selected: String(key) === String(value) })));
  node.addEventListener('change', () => onchange(node.value));
  return node;
}

function pick(words, on, onclick, note = '') {
  return el('button', { class: `vl-pick${on ? ' vl-pick-on' : ''}`, type: 'button', onclick }, [
    el('span', { class: 'vl-pick-mark' }, [on ? icon('check') : null]),
    el('span', { class: 'vl-pick-words' }, [el('span', { text: words }), note ? el('span', { class: 'vl-pick-note', text: note }) : null]),
  ]);
}

function plain(text) {
  return el('p', { class: 'vl-panel-note', text });
}

function subtitles(stage) {
  const { words } = stage;
  const parts = [pick('None', words.number === null, () => stage.subtitle(null))];
  for (const offer of words.offered) {
    const name = [offer.label, offer.language].filter(Boolean).join(' · ') || `Subtitle ${offer.n + 1}`;
    const note = offer.kind === 'text' ? '' : 'made of pictures: VLC draws it';
    parts.push(pick(name, words.number === offer.n, () => stage.subtitle(offer.n), note));
  }
  if (!words.offered.length) parts.push(plain('This file has no subtitles: none inside it, and no subtitle file beside it that carries its name.'));
  const chosen = words.offered.find((one) => one.n === words.number);
  if (chosen) {
    if (chosen.kind === 'text') {
      const drawn = el('input', { type: 'checkbox', checked: words.drawn });
      drawn.addEventListener('change', () => stage.subtitle(words.number, drawn.checked));
      parts.push(el('label', { class: 'vl-check' }, [drawn, el('span', { text: 'Let VLC draw it into the picture' })]));
      parts.push(plain(words.drawn ? 'VLC converts the picture for this, with the subtitle\'s own looks.'
        : 'The page writes the words over the picture; the film plays on untouched.'));
    }
    if (!words.drawn) {
      if (words.state === 'reading') parts.push(plain(`The words are being read from the film: ${Math.round(words.done * 100)} %.`));
      if (words.state === 'failed') parts.push(plain('The words could not be read. VLC can still draw this subtitle.'));
      parts.push(row('Size', slider(50, 250, 10, words.size, (value) => stage.wordsSize(value)), `${words.size} %`));
      parts.push(el('div', { class: 'vl-row' }, [
        el('span', { class: 'vl-row-label', text: 'Moment' }),
        el('span', { class: 'vl-steps' }, [
          el('button', { class: 'vl-button', type: 'button', text: 'earlier (G)', onclick: () => words.nudge(-1) }),
          el('button', { class: 'vl-button', type: 'button', text: 'later (H)', onclick: () => words.nudge(1) }),
          el('button', { class: 'vl-button', type: 'button', text: 'as written', onclick: () => words.nudge(0) }),
        ]),
        el('span', { class: 'vl-row-note', text: `${words.delay > 0 ? '+' : ''}${words.delay.toFixed(2)} s` }),
      ]));
      if (!stage.player.exact) parts.push(plain('This film is passed on from a wrapping whose entries the room cannot read, so its clock can be some seconds out: move the words, or let VLC draw them.'));
    }
  }
  return parts;
}

// A number of decibels as it is shown: +4.5, 0.0, −12.0.
function decibels(value) {
  const shown = Math.abs(value).toFixed(1);
  return value > 0 ? `+${shown}` : (value < 0 ? `−${shown}` : shown);
}

// The equalizer: what each slider stands for is written at it. Across: the
// ten bands from the low sounds to the high ones, each named by its pitch.
// Up and down: louder and quieter in decibels, with a line where a band is
// left as the film has it.
function equalize(stage) {
  const { equalizer } = stage;
  const off = !equalizer.on;
  const on = el('input', { type: 'checkbox', checked: equalizer.on });
  on.addEventListener('change', () => stage.equalize('turn', on.checked));
  const preset = select(Object.entries(PRESETS).map(([key, [words]]) => [key, words]), equalizer.preset,
    (value) => stage.equalize('choose', value));
  preset.disabled = off;
  const loud = el('span', { class: 'vl-eq-value', text: `${decibels(equalizer.preamp)} dB` });
  const preamp = slider(-RANGE, RANGE, 0.5, equalizer.preamp, (value) => {
    loud.textContent = `${decibels(value)} dB`;
    stage.equalize('preamp', value);
  });
  preamp.disabled = off;
  preamp.setAttribute('aria-label', 'Pre-amplifier, in decibels');
  const bands = BANDS.map((frequency, band) => {
    const pitch = frequency >= 1000 ? [String(frequency / 1000), 'kHz'] : [String(frequency), 'Hz'];
    const value = el('span', { class: 'vl-band-value', text: decibels(equalizer.bands[band]) });
    const input = slider(-RANGE, RANGE, 0.5, equalizer.bands[band], (level) => {
      value.textContent = decibels(level);
      stage.equalize('band', [band, level]);
    });
    input.disabled = off;
    input.setAttribute('aria-label', `${pitch.join(' ')}, in decibels`);
    input.setAttribute('orient', 'vertical');
    return el('label', { class: 'vl-band' }, [value, input,
      el('span', { class: 'vl-band-name' }, [el('span', { text: pitch[0] }), el('span', { text: pitch[1] })])]);
  });
  return [
    el('h3', { class: 'vl-panel-head', text: 'Equalizer' }),
    el('label', { class: 'vl-check' }, [on, el('span', { text: 'Equalizer on' })]),
    el('div', { class: `vl-eq${off ? ' vl-eq-off' : ''}` }, [
      row('Preset', preset),
      el('div', { class: 'vl-eq-row' }, [el('span', { class: 'vl-row-label', text: 'Pre-amplifier: all of the sound louder or quieter' }), loud]),
      preamp,
      el('div', { class: 'vl-eq-ends', 'aria-hidden': 'true' }, [el('span', { text: `−${RANGE} dB` }), el('span', { text: '0' }), el('span', { text: `+${RANGE} dB` })]),
      el('p', { class: 'vl-row-label', text: 'Bands: one pitch louder or quieter' }),
      el('div', { class: 'vl-eq-field' }, [
        el('div', { class: 'vl-eq-scale', 'aria-hidden': 'true' }, [`+${RANGE}`, `+${RANGE / 2}`, '0', `−${RANGE / 2}`, `−${RANGE}`]
          .map((text) => el('span', { text }))),
        el('div', { class: 'vl-bands' }, bands),
      ]),
      el('div', { class: 'vl-eq-ends vl-eq-ends-bands', 'aria-hidden': 'true' }, [el('span', { text: 'low sounds' }), el('span', { text: 'decibels (dB) up and down' }), el('span', { text: 'high sounds' })]),
      el('div', { class: 'vl-steps' }, [
        el('button', { class: 'vl-button', type: 'button', text: 'All bands to 0', disabled: off, onclick: () => stage.equalize('choose', 'flat') }),
      ]),
    ]),
    off ? plain('Switch the equalizer on to shape the sound. It is shaped in your browser: a slider is heard at once.') : null,
  ];
}

function sound(stage) {
  const { equalizer, player } = stage;
  const parts = [];
  const tracks = player.info && player.info.facts ? player.info.facts.sound : [];
  if (tracks.length > 1) {
    parts.push(el('h3', { class: 'vl-panel-head', text: 'Sound track' }));
    tracks.forEach((track, n) => {
      const name = [track.title, track.language, FAMILIES[track.family], track.channels].filter(Boolean).join(' · ');
      parts.push(pick(name || `Track ${n + 1}`, (player.choice.audio || 0) === n, () => stage.track(n)));
    });
    parts.push(plain('A track other than the first is played through VLC.'));
  }
  if (equalizer.broken) {
    parts.push(el('h3', { class: 'vl-panel-head', text: 'Equalizer' }));
    parts.push(plain('This browser cannot shape sound.'));
    return parts;
  }
  return parts.concat(equalize(stage));
}

function picture(stage) {
  const { looks } = stage;
  const shapes = SHAPES.map((shape) => [shape, shape || 'As the film is']);
  const light = [['brightness', 'Brightness', 0, 200], ['contrast', 'Contrast', 0, 200],
    ['saturation', 'Colour', 0, 300], ['hue', 'Hue', -180, 180]];
  return [
    ...light.map(([name, words, least, most]) => row(words, slider(least, most, 1, looks.light[name],
      (value) => stage.look(name, value)), name === 'hue' ? `${looks.light[name]}°` : `${looks.light[name]} %`)),
    row('Shape', select(shapes, looks.aspect, (value) => stage.look('aspect', value))),
    row('Cut to', select(shapes, looks.crop, (value) => stage.look('crop', value))),
    row('Size', select(ZOOMS.map((zoom) => [zoom, `${zoom} ×`]), looks.zoom, (value) => stage.look('zoom', Number(value)))),
    el('div', { class: 'vl-steps' }, [
      el('button', { class: 'vl-button', type: 'button', text: 'Turn', onclick: () => stage.look('turn') }),
      el('button', { class: 'vl-button', type: 'button', text: looks.mirrored ? 'Unmirror' : 'Mirror',
        onclick: () => stage.look('mirrored', !looks.mirrored) }),
      el('button', { class: 'vl-button', type: 'button', text: 'A snapshot (Shift+S)', onclick: () => stage.snapshot() }),
      el('button', { class: 'vl-button', type: 'button', text: 'All as it was', onclick: () => stage.look('reset') }),
    ]),
    Object.keys(NEUTRAL).length ? plain('These change how the picture is shown here; the film itself is not touched.') : null,
  ];
}

function playing(stage) {
  const { video, player, queue } = stage;
  const parts = [
    row('Speed', slider(0.25, 4, 0.05, video.playbackRate, (value) => stage.speed(value)), `${video.playbackRate.toFixed(2)} ×`),
    el('div', { class: 'vl-steps' }, SPEEDS.map((speed) => el('button', {
      class: `vl-button${Math.abs(video.playbackRate - speed) < 0.01 ? ' vl-button-on' : ''}`, type: 'button',
      text: `${speed}×`, onclick: () => stage.speed(speed) }))),
    row('After a file', select(LOOPS.map((loop) => [loop, LOOP_WORDS[loop]]), queue.loop, (value) => stage.loop(value))),
  ];
  const mixed = el('input', { type: 'checkbox', checked: queue.mixed });
  mixed.addEventListener('change', () => stage.mix(mixed.checked));
  parts.push(el('label', { class: 'vl-check' }, [mixed, el('span', { text: 'In an order drawn by lot (R)' })]));
  const follow = el('input', { type: 'checkbox', checked: stage.follow });
  follow.addEventListener('change', () => stage.setFollow(follow.checked));
  parts.push(el('label', { class: 'vl-check' }, [follow, el('span', { text: 'Go on with the next file by itself' })]));
  parts.push(el('h3', { class: 'vl-panel-head', text: 'How it is played' }));
  parts.push(row('Way', select(WAYS, player.choice.wanted, (value) => stage.way(value))));
  parts.push(row('A converted picture has at most', select(HEIGHTS, player.choice.height, (value) => stage.height(Number(value)))));
  parts.push(plain(`${wayWords(player)} Converting takes most of the server's processor; a smaller picture is easier on it and on a slow connection.`));
  if (queue.files.length > 1) {
    parts.push(el('h3', { class: 'vl-panel-head', text: 'What is played' }));
    queue.files.forEach((file, place) => parts.push(pick(file.title, place === queue.at, () => stage.jump(place))));
  }
  return parts;
}

function about(stage) {
  const { player, video } = stage;
  const info = player.info;
  if (!info) return [plain('Nothing is being played.')];
  const facts = info.facts;
  const lines = [['Name', info.title], ['Size', `${(info.size / 1048576).toFixed(info.size > 104857600 ? 0 : 1)} MB`]];
  if (facts) {
    lines.push(['Length', clock(facts.length)]);
    if (facts.picture) {
      lines.push(['Picture', `${FAMILIES[facts.picture.family] || facts.picture.family}, ${facts.picture.width} × ${facts.picture.height}`
        + (facts.picture.name ? ` (${facts.picture.name})` : '')]);
    }
    facts.sound.forEach((track, n) => lines.push([facts.sound.length > 1 ? `Sound ${n + 1}` : 'Sound',
      [FAMILIES[track.family] || track.family, track.channels, track.rate ? `${track.rate} Hz` : '', track.language, track.title]
        .filter(Boolean).join(', ')]));
    for (const [name, value] of Object.entries(facts.tags || {})) lines.push([name.replace('_', ' '), value]);
  } else {
    lines.push(['VLC', 'is not in the room: only what this browser plays by itself can be played.']);
  }
  lines.push(['Played', wayWords(player) || player.sentence || '-']);
  const quality = video.getVideoPlaybackQuality ? video.getVideoPlaybackQuality() : null;
  if (quality && quality.totalVideoFrames) lines.push(['Pictures', `${quality.totalVideoFrames} shown, ${quality.droppedVideoFrames} left out`]);
  let ahead = 0;
  for (let i = 0; i < video.buffered.length; i += 1) {
    if (video.buffered.start(i) <= video.currentTime && video.buffered.end(i) > video.currentTime) ahead = video.buffered.end(i) - video.currentTime;
  }
  lines.push(['Fetched ahead', `${Math.round(ahead)} s`]);
  return [el('dl', { class: 'vl-facts' }, lines.flatMap(([name, value]) =>
    [el('dt', { text: name }), el('dd', { text: value })]))];
}

const DRAW = { subtitles, sound, picture, playing, about };

// What the sheet `name` holds now.
export function sheet(name, stage) {
  return DRAW[name](stage).filter(Boolean);
}
