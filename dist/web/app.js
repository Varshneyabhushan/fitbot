// The app: a hash router over the screens, the tab bar, and what the outbox is doing.

import * as api from './api.js';
import { esc, icons, fit, leave } from './ui.js';
import * as screens from './screens.js';
import { sessionScreen } from './session.js';

const TABS = [['#/', 'Today', icons.today], ['#/programs', 'Programs', icons.programs], ['#/exercises', 'Exercises', icons.exercises], ['#/history', 'History', icons.history]];
const ROUTES = [
  [/^#?\/?$/, screens.today, '#/'],
  [/^#\/programs$/, screens.programs, '#/programs'],
  [/^#\/programs\/(\d+)$/, screens.program, '#/programs'],
  [/^#\/workouts\/(\d+)$/, screens.workout, '#/programs'],
  [/^#\/exercises$/, screens.exercises, '#/exercises'],
  [/^#\/exercises\/(\d+)$/, screens.exercise, '#/exercises'],
  [/^#\/history$/, screens.history, '#/history'],
  [/^#\/history\/(\d+)$/, screens.sessionDetail, '#/history'],
  [/^#\/session\/(\d+)$/, sessionScreen, null],
];

const app = document.getElementById('app');
let close = null;
let current = location.hash;

function route() {
  if (close) { try { close(); } catch (e) { console.error(e); } close = null; }
  leave.dirty = null;
  current = location.hash;
  const hash = location.hash || '#/';
  const found = ROUTES.map(([re, screen, tab]) => [hash.match(re), screen, tab]).find(([m]) => m);
  const screen = document.createElement('div');
  screen.id = 'screen';
  app.replaceChildren(screen);
  if (!found) { screen.innerHTML = '<div class="page"><div class="loading">No such page. <a href="#/" style="text-decoration:underline">Today</a></div></div>'; tabs('#/'); return; }
  const [match, draw, tab] = found;
  tabs(tab);
  document.body.classList.toggle('full', tab == null);
  const out = draw(screen, ...match.slice(1));
  if (typeof out === 'function') close = out;
  window.scrollTo(0, 0);
}

function tabs(current) {
  let nav = document.querySelector('nav.tabs');
  if (current == null) { if (nav) nav.remove(); return; }
  if (!nav) {
    nav = document.createElement('nav');
    nav.className = 'tabs';
    nav.setAttribute('aria-label', 'Sections');
    nav.innerHTML = '<div>' + TABS.map(([href, label, icon]) => '<a href="' + href + '">' + icon + '<span>' + label + '</span></a>').join('') + '</div>';
    document.body.appendChild(nav);
  }
  nav.querySelectorAll('a').forEach((a) => { if (a.getAttribute('href') === current) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
}

// What the outbox is doing, at the bottom of every screen.
const statusBox = document.createElement('div');
statusBox.className = 'status';
statusBox.setAttribute('role', 'status');
document.body.appendChild(statusBox);
function showStatus(s) {
  if (s.error) statusBox.innerHTML = '<span class="pill bad">' + esc(s.error) + ' <button type="button" data-clear>OK</button></span>';
  else if (s.waiting) statusBox.innerHTML = '<span class="pill">' + s.waiting + (s.waiting === 1 ? ' change' : ' changes') + ' waiting to send <button type="button" data-retry>Retry</button></span>';
  else statusBox.innerHTML = '';
}
statusBox.addEventListener('click', (event) => {
  if (event.target.closest('[data-clear]')) api.clearError();
  if (event.target.closest('[data-retry]')) api.flush();
});
api.onChange(showStatus);
showStatus(api.status());

document.addEventListener('input', (event) => { if (event.target.tagName === 'TEXTAREA') fit(event.target); });
// A pinch that starts on a control is a slip of the hand, not a wish to zoom; Safari
// ignores touch-action for it, so it is stopped here. A pinch anywhere else zooms, for
// anyone who needs it larger.
const CONTROLS = 'button, input, select, textarea, .tile, .stepper, .chips, .actions, .ring, .panel';
document.addEventListener('gesturestart', (event) => { if (event.target.closest && event.target.closest(CONTROLS)) event.preventDefault(); });
// Leaving a screen with unsaved edits asks first; staying puts the address back.
const unsaved = () => !!(leave.dirty && leave.dirty());
window.addEventListener('hashchange', () => {
  if (location.hash === current) return;
  if (unsaved() && !window.confirm('Leave without saving your changes?')) { history.replaceState(null, '', current || '#/'); return; }
  route();
});
window.addEventListener('beforeunload', (event) => { if (unsaved()) event.preventDefault(); });
route();
api.flush();

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => { /* works without it, online only */ });
