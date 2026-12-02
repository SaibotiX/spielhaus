// rooms/world/www/radio/catalogue.js — the music of the house as the page
// holds it: the server's answer (artists, their albums, their songs) turned
// into songs that each know where they belong, and the ways to pick some of
// them: everything, an artist, an album, a search, a list of ids.
//
// A song is {id, title, artist, album}; a list is {label, songs}. The names
// are shown as they are; a missing one (a song in no album, a file in no
// artist's folder) is the empty string.

export const UNKNOWN_ARTIST = 'Unknown artist';
export const EVERYTHING = 'All the music of the house';

export class Catalogue {
  // library: {"artists": [{"name", "albums": [{"name", "songs": [{"id", "title"}]}]}]}
  constructor(library = { artists: [] }) {
    this.artists = library.artists.map((artist) => ({
      name: artist.name,
      albums: artist.albums.map((album) => ({
        name: album.name,
        songs: album.songs.map((song) => ({ id: song.id, title: song.title, artist: artist.name, album: album.name })),
      })),
    }));
    this.songs = this.artists.flatMap((artist) => artist.albums.flatMap((album) => album.songs));
    this.byId = new Map(this.songs.map((song) => [song.id, song]));
  }

  song(id) {
    return this.byId.get(id);
  }

  everything() {
    return { label: EVERYTHING, songs: this.songs, all: true };
  }

  ofArtist(artist) {
    return { label: artist.name || UNKNOWN_ARTIST, songs: artist.albums.flatMap((album) => album.songs) };
  }

  ofAlbum(artist, album) {
    return { label: album.name || `Songs of ${artist.name || UNKNOWN_ARTIST}`, songs: album.songs };
  }

  // The songs whose title, artist or album holds every word of `text`.
  search(text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length === 0) return [];
    return this.songs.filter((song) => {
      const hay = `${song.title}\n${song.artist}\n${song.album}`.toLowerCase();
      return words.every((word) => hay.includes(word));
    });
  }

  // The songs with these ids that the house still has, in the ids' order.
  withIds(ids) {
    return ids.map((id) => this.byId.get(id)).filter(Boolean);
  }
}

// "Artist — Album", as far as the two are known.
export function credit(song) {
  return [song.artist || UNKNOWN_ARTIST, song.album].filter(Boolean).join(' — ');
}
