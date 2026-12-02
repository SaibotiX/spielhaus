// rooms/world/www/ui/dates.js — how a moment and a day are written for the
// player, the same wherever one is shown: a date with the month as a short
// word, a time when it is a moment, and lengths like "3 days". Dates are
// written in the browser's own language. A moment is milliseconds since
// 1970 and is written in this device's own time; a day is a name like
// 2030-05-20 (a day of studying, say) and is written as it is, whatever the
// device's clock. The examples below are for an English browser that
// writes the day first, on a device set to UTC; other languages order and
// spell the parts their own way.

const DAY = { day: 'numeric', month: 'short', year: 'numeric' };

// 1893456000000 -> "1 Jan 2030, 00:00"
export function moment(milliseconds) {
  return new Date(milliseconds).toLocaleString(undefined, { ...DAY, hour: '2-digit', minute: '2-digit' });
}

// 1893456000000 -> "1 Jan 2030"
export function date(milliseconds) {
  return new Date(milliseconds).toLocaleDateString(undefined, DAY);
}

// "2030-05-20" -> "20 May 2030"
export function dayWords(day) {
  const [year, month, number] = day.split('-').map(Number);
  return new Date(Date.UTC(year, month - 1, number)).toLocaleDateString(undefined, { ...DAY, timeZone: 'UTC' });
}

// How long it is from one moment to another, in the largest unit that fits:
// "20 minutes", "5 hours", "3 days".
export function lasted(from, to) {
  const minutes = Math.max(0, Math.round((to - from) / 60000));
  const count = (number, word) => `${number} ${word}${number === 1 ? '' : 's'}`;
  if (minutes < 60) return count(Math.max(1, minutes), 'minute');
  if (minutes < 60 * 48) return count(Math.round(minutes / 60), 'hour');
  return count(Math.round(minutes / 1440), 'day');
}
