// rooms/world/www/plans/screen/picture.js — what a screen shows, drawn into
// any rectangle of any picture: the countdown, the film's frame, and the
// few words a showing has to say (that it is paused, that it has ended).
// The screen in the world and the film's own window both draw with it, so
// the two always show the same.
//
// The film's frame keeps its shape: it is fitted into the rectangle and the
// rest stays dark, as on a real screen. Titles come from file names and are
// drawn as text, never as markup.

import { COUNTING, ENDED, FAILED, PLAYING } from './showing.js';

const DARK = '#101418';
const LEADER = '#2a2d33';
const PALE = '#f4f1e8';
const FETCHING = 'The film is being fetched…';
const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';

// The largest rectangle of the shape width:height inside `box`, in its middle.
export function fit(box, width, height) {
  const scale = Math.min(box.width / width, box.height / height);
  const fitted = { width: Math.round(width * scale), height: Math.round(height * scale) };
  return { ...fitted, x: Math.round(box.x + (box.width - fitted.width) / 2),
    y: Math.round(box.y + (box.height - fitted.height) / 2) };
}

// `text` cut into at most `most` lines no wider than `width`; what does not
// fit ends in an ellipsis.
export function lines(ctx, text, width, most) {
  const found = [];
  let line = '';
  for (const word of text.split(' ')) {
    const longer = line ? `${line} ${word}` : word;
    if (line && ctx.measureText(longer).width > width) {
      found.push(line);
      line = word;
    } else {
      line = longer;
    }
  }
  if (line) found.push(line);
  const kept = found.slice(0, most);
  if (kept.length === 0) return kept;
  let last = kept[kept.length - 1];
  let cut = found.length > most;
  while (last.length > 1 && ctx.measureText(cut ? `${last}…` : last).width > width) {
    last = last.slice(0, -1);
    cut = true;
  }
  kept[kept.length - 1] = cut ? `${last}…` : last;
  return kept;
}

function write(ctx, text, x, y, size, width, most = 1) {
  ctx.font = `600 ${Math.max(9, Math.round(size))}px ${FONT}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = PALE;
  const found = lines(ctx, text, width, most);
  found.forEach((line, index) => ctx.fillText(line, x, y + (index - (found.length - 1) / 2) * size * 1.3));
}

// An old film's leader: a ring, a cross, a hand that sweeps round once a
// second, the number, and under it the title of what is coming.
function leader(ctx, box, showing) {
  const middleX = box.x + box.width / 2;
  const middleY = box.y + box.height * 0.45;
  const radius = Math.min(box.width, box.height) * 0.3;
  ctx.fillStyle = LEADER;
  ctx.fillRect(box.x, box.y, box.width, box.height);
  const swept = 1 - (showing.left % 1);
  ctx.fillStyle = 'rgba(244, 241, 232, 0.14)';
  ctx.beginPath();
  ctx.moveTo(middleX, middleY);
  ctx.arc(middleX, middleY, radius, -Math.PI / 2, -Math.PI / 2 + swept * Math.PI * 2);
  ctx.closePath();
  ctx.fill();
  ctx.strokeStyle = 'rgba(244, 241, 232, 0.75)';
  ctx.lineWidth = Math.max(1.5, radius * 0.035);
  ctx.beginPath();
  ctx.arc(middleX, middleY, radius, 0, Math.PI * 2);
  ctx.moveTo(middleX + radius * 0.84, middleY);
  ctx.arc(middleX, middleY, radius * 0.84, 0, Math.PI * 2);
  ctx.moveTo(box.x, middleY);
  ctx.lineTo(box.x + box.width, middleY);
  ctx.moveTo(middleX, box.y);
  ctx.lineTo(middleX, box.y + box.height);
  ctx.stroke();
  write(ctx, String(showing.counter), middleX, middleY + radius * 0.06, radius * 1.25, box.width);
  write(ctx, showing.film.title, middleX, box.y + box.height * 0.9, box.height * 0.075, box.width * 0.9);
}

// Draw what `showing` (showing.js) shows into `box` ({x, y, width, height},
// in the picture's own pixels).
export function drawPicture(ctx, box, showing) {
  const { phase, video } = showing;
  ctx.save();
  ctx.beginPath();
  ctx.rect(box.x, box.y, box.width, box.height);
  ctx.clip();
  ctx.fillStyle = DARK;
  ctx.fillRect(box.x, box.y, box.width, box.height);
  if (phase === COUNTING) {
    leader(ctx, box, showing);
    ctx.restore();
    return;
  }
  const frame = video.videoWidth > 0 && video.readyState >= 2 && phase !== ENDED && phase !== FAILED;
  if (frame) {
    const to = fit(box, video.videoWidth, video.videoHeight);
    ctx.drawImage(video, to.x, to.y, to.width, to.height);
  }
  const words = showing.sentence || (phase === PLAYING && !frame ? FETCHING : '');
  if (words) {
    if (frame) {
      ctx.fillStyle = 'rgba(16, 20, 24, 0.62)';
      ctx.fillRect(box.x, box.y, box.width, box.height);
    }
    write(ctx, words, box.x + box.width / 2, box.y + box.height / 2, box.height * 0.085, box.width * 0.86, 3);
  }
  ctx.restore();
}
