// Small helpers every screen shares: escaping, formatting, icons, two-tap deletes.

export function esc(text) {
  return String(text == null ? '' : text).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

export function kg(n) { return n == null ? '–' : (n < 0 ? '−' + Math.abs(n) : String(n)); }

export function clock(ms) {
  const s = Math.max(0, Math.floor(ms / 1000)), m = Math.floor(s / 60), r = s % 60;
  if (m >= 60) return Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0') + ':' + String(r).padStart(2, '0');
  return m + ':' + String(r).padStart(2, '0');
}

// A stopwatch's face: "00:00", "01:30", "1:02:05".
export function stopwatch(ms) {
  const s = Math.max(0, Math.floor(ms / 1000)), m = Math.floor(s / 60), r = s % 60;
  if (m >= 60) return Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0') + ':' + String(r).padStart(2, '0');
  return String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0');
}

export function offset(date) {
  let min = -date.getTimezoneOffset();
  const sign = min < 0 ? '-' : '+';
  min = Math.abs(min);
  return sign + String(Math.floor(min / 60)).padStart(2, '0') + ':' + String(min % 60).padStart(2, '0');
}

// A local date ("2026-11-28") is that day here, not midnight UTC.
function date(iso) { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso); return m ? new Date(+m[1], m[2] - 1, +m[3]) : new Date(iso); }
export function day(iso) {
  return iso ? date(iso).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: sameYear(iso) ? undefined : 'numeric' }) : '';
}
export function time(iso) { return iso ? new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }) : ''; }
function sameYear(iso) { return date(iso).getFullYear() === new Date().getFullYear(); }

export function range(lo, hi, suffix) {
  if (lo == null && hi == null) return '';
  const text = lo == null || hi == null || lo === hi ? kg(lo == null ? hi : lo) : kg(lo) + '–' + kg(hi);
  return text + (suffix || '');
}

export function planText(p) {
  const reps = range(p.repetitions_min, p.repetitions_max) + (p.amrap ? '+' : '');
  const load = range(p.load_min, p.load_max);
  return (load ? load + ' kg × ' : '') + (reps || '–');
}

// A number typed by hand: blank is none; a comma or a typographic minus is understood.
export function number(raw) {
  const text = String(raw == null ? '' : raw).trim().replace('−', '-').replace(',', '.');
  if (text === '') return null;
  const n = Number(text);
  return isFinite(n) ? n : NaN;
}

export const icons = {
  back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>',
  chev: '<svg class="chev" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>',
  today: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.5 6.5v11M17.5 6.5v11M3.5 9v6M20.5 9v6M6.5 12h11"/></svg>',
  programs: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/></svg>',
  exercises: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h10"/></svg>',
  history: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></svg>',
};

// A screen's header: a back link (or, while editing, `left`: a Cancel), the title, and
// what goes on the right.
export function header(title, backHref, right, left) {
  return '<header class="top"><div class="row grow" style="gap:4px">' +
    (left || (backHref ? '<a class="back" href="' + backHref + '" aria-label="Back">' + icons.back + '</a>' : '')) +
    '<h1 class="grow" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(title) + '</h1></div>' + (right || '') + '</header>';
}

// A delete button asks for a second tap instead of a dialog.
export function armed(button, ask) {
  if (button.classList.contains('armed')) return true;
  const text = button.textContent;
  button.classList.add('armed');
  button.textContent = ask || 'Tap again to delete';
  setTimeout(() => { button.classList.remove('armed'); button.textContent = text; }, 3000);
  return false;
}

export function errorText(err) {
  if (!err) return '';
  if (err.code === 'in_use') return err.message;
  if (err.status === 503 || !err.status) return 'Could not reach fitbot. Check your connection and try again.';
  return err.message + (err.field ? ' (' + err.field + ')' : '');
}

// ---- Plans typed as text: "8–12", "8+", "60", "60–70", "1:30". ----
const NUM = '[−-]?\\d+(?:[.,]\\d+)?';
const RANGE = new RegExp('^(' + NUM + ')(?:\\s*[-–]\\s*(' + NUM + '))?(\\+)?$');
// {min, max, plus} from a range as typed; null when blank; NaN fields when not understood.
export function parseRange(raw) {
  const text = String(raw == null ? '' : raw).trim();
  if (!text) return { min: null, max: null, plus: false };
  const m = text.match(RANGE);
  if (!m) return { min: NaN, max: NaN, plus: false };
  const min = number(m[1]), max = m[2] == null ? min : number(m[2]);
  return { min, max, plus: !!m[3] };
}
export function rangeInput(lo, hi, plus) { return range(lo, hi) + (plus ? '+' : ''); }
// Seconds as "1:30"; typed as "90", "90s" or "1:30".
export function restText(ms) {
  if (ms == null) return '';
  const s = Math.round(ms / 1000);
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}
export function parseRest(raw) {
  const text = String(raw == null ? '' : raw).trim().toLowerCase();
  if (!text) return null;
  let m = text.match(/^(\d+):(\d{1,2})$/);
  if (m) return (Number(m[1]) * 60 + Number(m[2])) * 1000;
  m = text.match(/^(\d+)\s*(?:m|min|mins|')\s*(?:(\d{1,2})\s*(?:s|sec|")?)?$/);
  if (m) return (Number(m[1]) * 60 + Number(m[2] || 0)) * 1000;
  m = text.match(/^(\d+)\s*(?:s|sec|secs)?$/);
  return m ? Number(m[1]) * 1000 : NaN;
}

// A textarea as tall as what is in it (app.js keeps it so as it is typed in).
export function fit(textarea) { textarea.style.height = 'auto'; textarea.style.height = (textarea.scrollHeight + 2) + 'px'; }
export function autosize(root) { root.querySelectorAll('textarea').forEach(fit); }

// How long a session took, as "1 h 05 min" or "48 min".
export function duration(ms) {
  const min = Math.round(ms / 60000);
  return min >= 60 ? Math.floor(min / 60) + ' h ' + String(min % 60).padStart(2, '0') + ' min' : min + ' min';
}

// Unsaved edits: a screen that has some sets `leave.dirty` to a function saying so, and
// app.js asks before leaving it. Each new screen starts without.
export const leave = { dirty: null };

// What was last loaded, for when there is no signal.
export function kept(key, fallback) { try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; } }
export function keep(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage full or off */ } }
