// The REST API, and the outbox: writes made during a session wait on the phone until
// they are sent, in order, so a gym without signal loses nothing.
//
// An outbox entry may name a row it creates (`ref`, e.g. "@L3"); a later entry can use
// that name in its path or body before the row exists, and it is replaced by the row's
// id when the earlier entry has been sent.

const OUTBOX = 'fitbot.outbox';
const IDS = 'fitbot.ids';
const RETRY_MS = [2000, 5000, 15000, 30000];

export class ApiError extends Error {
  constructor(status, error) {
    super((error && error.message) || 'HTTP ' + status);
    this.status = status;
    this.code = error && error.code;
    this.field = error && error.field;
    this.error = error || {};
  }
}

function load(key, fallback) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage full or off */ }
}

async function request(method, path, body) {
  const init = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const reply = await fetch(path, init); // a network failure throws a TypeError
  let data = {};
  try { data = await reply.json(); } catch (e) { /* not JSON */ }
  if (!reply.ok) throw new ApiError(reply.status, data.error);
  return data;
}

export const get = (path) => request('GET', path);
export const post = (path, body) => request('POST', path, body || {});
export const patch = (path, body) => request('PATCH', path, body);
export const del = (path) => request('DELETE', path);

// Worth sending again later: no connection, or the server says it is busy or not there
// yet. Anything else would fail the same way again.
export function offline(err) { return !(err instanceof ApiError) || [408, 429, 502, 503, 504].includes(err.status); }

// ---- The outbox. ----
let entries = load(OUTBOX, []);
let ids = load(IDS, {});
let nextRef = Number(localStorage.getItem('fitbot.nextRef') || 1);
let flushing = false, timer = null, attempt = 0;
const listeners = new Set();
let lastError = null;

export function newRef() {
  const ref = '@L' + Date.now().toString(36) + (nextRef++);
  try { localStorage.setItem('fitbot.nextRef', String(nextRef)); } catch (e) { /* ignore */ }
  return ref;
}
export function resolved(ref) { return typeof ref === 'string' && ref.startsWith('@L') ? ids[ref] : ref; }
export function pending() { reload(); return entries.slice(); }
export function status() { return { waiting: entries.length, error: lastError }; }
export function onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }
export function clearError() { lastError = null; emit(); }
function emit(detail) { listeners.forEach((fn) => { try { fn(status(), detail); } catch (e) { console.error(e); } }); }

// A ref is a path segment, or a whole value in the body; text that merely contains one
// (an exercise named "Curl @Lunge") is text.
const REF = /^@L[0-9a-z]+$/;
function substitutePath(path) { return path.split('/').map((p) => (REF.test(p) && p in ids ? String(ids[p]) : p)).join('/'); }
function substitute(value) {
  if (typeof value === 'string') return REF.test(value) && value in ids ? ids[value] : value;
  if (Array.isArray(value)) return value.map(substitute);
  if (value && typeof value === 'object') {
    const out = {};
    for (const k of Object.keys(value)) out[k] = substitute(value[k]);
    return out;
  }
  return value;
}
function refsIn(value, out) {
  if (typeof value === 'string') { if (REF.test(value)) out.push(value); }
  else if (Array.isArray(value)) value.forEach((v) => refsIn(v, out));
  else if (value && typeof value === 'object') Object.values(value).forEach((v) => refsIn(v, out));
  return out;
}
// Entries go in order, so when one is first in line every row it names was created
// before it, unless that write was refused.
function unresolved(entry) {
  const refs = refsIn(entry.body, entry.path.split('/').filter((p) => REF.test(p)));
  return refs.some((r) => !(r in ids));
}

// Another tab (or the installed app beside a browser tab) shares the outbox: read it
// again before changing it, and let one tab at a time send it.
function reload() { entries = load(OUTBOX, []); ids = load(IDS, {}); }
window.addEventListener('storage', (event) => { if (event.key === OUTBOX || event.key === IDS) { reload(); emit(); } });

// Queue a write. `find` says how to recognise the row it creates in a session, so that
// after a reply was lost the write is not made twice: {session, exercise, time}.
export function queue(method, path, body, opts) {
  reload();
  const entry = { method, path, body, ref: opts && opts.ref, find: opts && opts.find, meta: (opts && opts.meta) || null, tried: false, at: Date.now() };
  entries.push(entry);
  save(OUTBOX, entries);
  emit({ queued: entry });
  flush();
  return entry;
}

// Replace a waiting PATCH to the same path instead of queueing another one.
export function queuePatch(path, body, meta) {
  reload();
  const waiting = entries.find((e, i) => i > 0 && e.method === 'PATCH' && e.path === path);
  if (waiting) { Object.assign(waiting.body, body); save(OUTBOX, entries); emit(); return waiting; }
  return queue('PATCH', path, body, { meta });
}

async function alreadyThere(entry) {
  const f = entry.find;
  if (!f) return null;
  const session = await get('/api/sessions/' + substitutePath(String(f.session)));
  const same = (session.performed_sets || []).find((s) => s.exercise.toLowerCase() === f.exercise.toLowerCase() && s.time === f.time);
  return same ? { id: same.id } : null;
}

export async function flush() {
  if (flushing) return;
  flushing = true;
  clearTimeout(timer);
  try {
    if (navigator.locks) await navigator.locks.request('fitbot-outbox', { ifAvailable: true }, (lock) => (lock ? send() : null));
    else await send();
  } finally {
    flushing = false;
  }
}

async function send() {
  reload();
  while (entries.length) {
    const entry = entries[0];
    if (unresolved(entry)) { // what it depends on was refused; it cannot be sent
      entries.shift(); save(OUTBOX, entries);
      lastError = 'A change was dropped: the set it belonged to was not saved.';
      emit({ dropped: entry });
      continue;
    }
    // Marked before sending: if the reply never comes (no signal, or the app closed),
    // the next attempt first looks for what this one may have written.
    const tried = entry.tried;
    entry.tried = true; save(OUTBOX, entries);
    let result;
    try {
      result = (tried && await alreadyThere(entry)) || await request(entry.method, substitutePath(entry.path), substitute(entry.body));
    } catch (err) {
      if (offline(err)) {
        timer = setTimeout(flush, RETRY_MS[Math.min(attempt++, RETRY_MS.length - 1)]);
        emit({ offline: true });
        return;
      }
      entries.shift(); save(OUTBOX, entries); // refused: sending it again would not help
      lastError = err.message;
      emit({ refused: entry, error: err });
      continue;
    }
    attempt = 0;
    entries.shift();
    if (entry.ref && result && result.id != null) { ids[entry.ref] = result.id; save(IDS, ids); }
    save(OUTBOX, entries);
    emit({ sent: entry, result });
  }
}

window.addEventListener('online', () => { attempt = 0; flush(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) flush(); });
