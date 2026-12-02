// rooms/vlc/www/player/picture.js — how the picture is shown: lighter or
// darker, in another shape, larger, turned. These are VLC's "Video effects"
// and its aspect ratio, crop and zoom, done by the browser on the element
// itself: the film plays on untouched, nothing is converted, and every
// change is seen at once.

// the shapes VLC offers for aspect ratio and for crop
export const SHAPES = ['', '16:9', '4:3', '1:1', '16:10', '2.21:1', '2.35:1', '2.39:1', '5:4'];
export const ZOOMS = [0.25, 0.5, 1, 2];
export const NEUTRAL = { brightness: 100, contrast: 100, saturation: 100, hue: 0 };

function ratio(shape) {
  const [width, height] = shape.split(':').map(Number);
  return width > 0 && height > 0 ? width / height : 0;
}

export class Picture {
  // video: the element; frame: the element around it that it is fitted into.
  constructor(video, frame) {
    this.video = video;
    this.frame = frame;
    this.light = { ...NEUTRAL };
    this.aspect = '';            // the picture is stretched to this shape
    this.crop = '';              // the picture is cut to this shape
    this.zoom = 1;
    this.turned = 0;             // quarter turns
    this.mirrored = false;
  }

  reset() {
    Object.assign(this, { light: { ...NEUTRAL }, aspect: '', crop: '', zoom: 1, turned: 0, mirrored: false });
    this.apply();
  }

  set(name, value) {
    if (name in this.light) this.light[name] = Number(value);
    else this[name] = value;
    this.apply();
  }

  // Go on to the next of a list (a key pressed again and again).
  cycle(name, list) {
    this[name] = list[(list.indexOf(this[name]) + 1) % list.length];
    this.apply();
    return this[name];
  }

  turn() {
    this.turned = (this.turned + 1) % 4;
    this.apply();
  }

  // Fit the element into its frame as chosen.
  apply() {
    const { video, frame, light } = this;
    const lit = Object.keys(NEUTRAL).some((name) => light[name] !== NEUTRAL[name]);
    video.style.filter = lit ? `brightness(${light.brightness}%) contrast(${light.contrast}%) `
      + `saturate(${light.saturation}%) hue-rotate(${light.hue}deg)` : '';
    const box = frame.getBoundingClientRect();
    const sideways = this.turned % 2 === 1;
    // the space the picture has, as it sees it (turned on its side, the frame's height is its width)
    const room = { width: sideways ? box.height : box.width, height: sideways ? box.width : box.height };
    const own = video.videoWidth > 0 ? video.videoWidth / video.videoHeight : 16 / 9;
    const shape = ratio(this.crop) || ratio(this.aspect) || own;
    let width = Math.min(room.width, room.height * shape);
    let height = width / shape;
    width *= this.zoom;
    height *= this.zoom;
    Object.assign(video.style, {
      width: `${Math.round(width)}px`,
      height: `${Math.round(height)}px`,
      objectFit: this.crop ? 'cover' : (this.aspect ? 'fill' : 'contain'),
      transform: `translate(-50%, -50%) rotate(${this.turned * 90}deg)${this.mirrored ? ' scaleX(-1)' : ''}`,
    });
  }
}
