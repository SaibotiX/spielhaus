// rooms/vlc/www/player/presets.js — VLC's equalizer presets and band
// frequencies, the data the equalizer (sound.js) offers.
//
// Data from VLC's modules/audio_filter/equalizer_presets.h
// (https://github.com/videolan/vlc):
// Copyright (C) 2004 VLC authors and VideoLAN
// Licensed under the GNU Lesser General
// Public License 2.1 or later (LGPL-2.1-or-later); the licence text is in
// LICENSE-presets.txt beside this file. The names and numbers are VLC's,
// except that VLC's -1.11022e-15 (a rounding remainder of zero) is written
// as 0; only their layout here is this file's own.

// the ten bands' frequencies in Hz
export const BANDS = [60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000];

// name -> [what VLC calls it, VLC's pre-amplifier, the ten bands in dB]
export const PRESETS = {
  flat: ['Flat', 12, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]],
  classical: ['Classical', 12, [0, 0, 0, 0, 0, 0, -7.2, -7.2, -7.2, -9.6]],
  club: ['Club', 6, [0, 0, 8, 5.6, 5.6, 5.6, 3.2, 0, 0, 0]],
  dance: ['Dance', 5, [9.6, 7.2, 2.4, 0, 0, -5.6, -7.2, -7.2, 0, 0]],
  fullbass: ['Full bass', 5, [-8, 9.6, 9.6, 5.6, 1.6, -4, -8, -10.4, -11.2, -11.2]],
  fullbasstreble: ['Full bass and treble', 4, [7.2, 5.6, 0, -7.2, -4.8, 1.6, 8, 11.2, 12, 12]],
  fulltreble: ['Full treble', 3, [-9.6, -9.6, -9.6, -4, 2.4, 11.2, 16, 16, 16, 16.8]],
  headphones: ['Headphones', 4, [4.8, 11.2, 5.6, -3.2, -2.4, 1.6, 4.8, 9.6, 12.8, 14.4]],
  largehall: ['Large Hall', 5, [10.4, 10.4, 5.6, 5.6, 0, -4.8, -4.8, -4.8, 0, 0]],
  live: ['Live', 7, [-4.8, 0, 4, 5.6, 5.6, 5.6, 4, 2.4, 2.4, 2.4]],
  party: ['Party', 6, [7.2, 7.2, 0, 0, 0, 0, 0, 0, 7.2, 7.2]],
  pop: ['Pop', 6, [-1.6, 4.8, 7.2, 8, 5.6, 0, -2.4, -2.4, -1.6, -1.6]],
  reggae: ['Reggae', 8, [0, 0, 0, -5.6, 0, 6.4, 6.4, 0, 0, 0]],
  rock: ['Rock', 5, [8, 4.8, -5.6, -8, -3.2, 4, 8.8, 11.2, 11.2, 11.2]],
  ska: ['Ska', 6, [-2.4, -4.8, -4, 0, 4, 5.6, 8.8, 9.6, 11.2, 9.6]],
  soft: ['Soft', 5, [4.8, 1.6, 0, -2.4, 0, 4, 8, 9.6, 11.2, 12]],
  softrock: ['Soft rock', 7, [4, 4, 2.4, 0, -4, -5.6, -3.2, 0, 2.4, 8.8]],
  techno: ['Techno', 5, [8, 5.6, 0, -5.6, -4.8, 0, 8, 9.6, 9.6, 8.8]],
};
