// The app's screens other than the session: Today, programs and their workouts,
// exercises, and the history of sessions. Each gets a fresh element to draw into, so its
// listeners go when it does. Writes here are made while connected and show their error.
//
// Programs, workouts, exercises and past sessions open to be read. Edit changes them in
// one way everywhere: Cancel at the top, Save at the bottom, nothing written until Save,
// and a question before leaving with unsaved edits.

import * as api from './api.js';
import { esc, kg, offset, day, time, range, number, icons, header, armed, errorText, parseRange, rangeInput, restText, parseRest, autosize, duration, leave, kept, keep } from './ui.js';
import { points, setText, progressChart } from './chart.js';

const PRESCRIBED = ['set_type', 'amrap', 'repetitions_min', 'repetitions_max', 'load_min', 'load_max', 'intensity_pct_1rm',
  'rpe_min', 'rpe_max', 'rir_min', 'rir_max', 'duration_ms', 'distance', 'rest_ms', 'superset', 'notes'];
const SET_TYPES = [['working', 'Working'], ['warmup', 'Warm-up'], ['top', 'Top'], ['backoff', 'Back-off'], ['drop', 'Drop']];
const TYPE_NAME = Object.fromEntries(SET_TYPES);
const TYPE_MARK = { warmup: 'W', top: 'T', backoff: 'B', drop: 'D' };
const EDIT_NEXT = 'fitbot.edit'; // "workout:<id>" or "program:<id>": open that one to edit
const TODAY = 'fitbot.today';

function loading(root, title, back) { root.innerHTML = '<div class="page">' + header(title, back) + '<div class="loading">Loading…</div></div>'; }
function failed(root, title, back, err) {
  root.innerHTML = '<div class="page">' + header(title, back) + '<div class="body"><div class="notice bad">' + esc(errorText(err)) + '</div>' +
    '<button class="btn" type="button" onclick="location.reload()">Try again</button></div></div>';
}
function notice(root, err) {
  const box = root.querySelector('[data-notice]');
  if (box) { box.innerHTML = err ? '<div class="notice bad" role="alert">' + esc(errorText(err)) + '</div>' : ''; if (err) box.scrollIntoView({ block: 'nearest' }); }
}
const go = (hash) => { location.hash = hash; };
const values = (form) => Object.fromEntries(new FormData(form).entries());
const orNull = (text) => (text == null || String(text).trim() === '' ? null : String(text).trim());
const cancel = '<button type="button" class="btn ghost" data-act="cancel">Cancel</button>';
const saveBar = (label) => '<div class="sticky-save"><button type="button" class="btn strong wide" data-act="save">' + (label || 'Save') + '</button></div>';
function editNext(kind, id) { try { sessionStorage.setItem(EDIT_NEXT, kind + ':' + id); } catch (e) { /* ignore */ } }
function wantsEdit(kind, id) {
  try { if (sessionStorage.getItem(EDIT_NEXT) === kind + ':' + id) { sessionStorage.removeItem(EDIT_NEXT); return true; } } catch (e) { /* ignore */ }
  return false;
}

function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }

// Sessions discarded on this phone whose deletion has not been sent yet.
function discarded() { return new Set(api.pending().filter((e) => e.meta && e.meta.kind === 'discard').map((e) => e.meta.session)); }
function finishedHere() { return new Set(api.pending().filter((e) => e.meta && e.meta.kind === 'finish').map((e) => Number(e.meta.session))); }

// Sessions open on this phone, from what the session screen kept: Today can offer them
// even when it cannot reach the server.
function openHere() {
  const out = [], done = finishedHere(), gone = discarded();
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const m = /^fitbot\.session\.(\d+)$/.exec(localStorage.key(i));
      if (!m) continue;
      const s = kept(m[0], null);
      const waiting = api.pending().filter((e) => e.meta && e.meta.kind === 'log_set' && e.meta.session === m[1]).length;
      if (s && !s.end_time && !done.has(s.id) && !gone.has(s.id)) out.push({ id: s.id, workout: s.workout, start_time: s.start_time, end_time: null, sets: (s.performed_sets || []).length + waiting });
    }
  } catch (e) { /* storage off */ }
  return out;
}

// One session at a time: Today offers no Start while one is open, and a Start from
// elsewhere says which one is.
// Online, the server says which sessions are open: the phone's copies of the others,
// with nothing of theirs waiting to send, are not needed any more.
function forgetClosed(open) {
  const waiting = new Set(api.pending().map((e) => e.meta && String(e.meta.session)));
  try {
    const keys = [];
    for (let i = 0; i < localStorage.length; i++) keys.push(localStorage.key(i));
    for (const k of keys) {
      const m = /^fitbot\.session\.(\d+)(\.extra)?$/.exec(k);
      if (m && !open.some((o) => String(o.id) === m[1]) && !waiting.has(m[1])) localStorage.removeItem(k);
    }
  } catch (e) { /* storage off */ }
}

async function startSession(workoutId) {
  const open = (await api.get('/api/sessions?limit=20')).sessions.find((x) => !x.end_time && !discarded().has(x.id) && !finishedHere().has(x.id));
  if (open) throw new api.ApiError(409, { message: (open.workout || 'A session') + ' is still in progress. Finish or discard it first.' });
  const body = { start_offset: offset(new Date()) };
  if (workoutId) body.workout_id = workoutId;
  const made = await api.post('/api/sessions', body);
  go('#/session/' + made.id);
}

// A session in a list: its day first, then what it was.
function sessionLine(s) {
  const what = [s.workout, plural(s.sets, 'set'), s.end_time ? duration(Date.parse(s.end_time) - Date.parse(s.start_time)) : 'in progress'].filter(Boolean).join(' · ');
  return '<a class="row-link" href="#/history/' + s.id + '"><div class="meta"><b>' + esc(day(s.start_time)) + '</b><span>' + esc(what) + '</span></div>' + icons.chev + '</a>';
}
function rowLink(href, title, sub) {
  return '<a class="row-link" href="' + href + '"><div class="meta"><b>' + esc(title) + '</b>' + (sub ? '<span>' + esc(sub) + '</span>' : '') + '</div>' + icons.chev + '</a>';
}

// The workout after the last one done from this program, in rotation order.
function upNext(program, sessions) {
  const ids = program.workouts.map((w) => w.id);
  const last = sessions.find((s) => ids.includes(s.workout_id));
  if (!last) return null;
  return program.workouts[(ids.indexOf(last.workout_id) + 1) % ids.length].id;
}

// ---- Today: what is in progress, what to start, what was done lately. ----
export async function today(root) {
  loading(root, 'Today');
  let sessions, programs, stale = false;
  try {
    [sessions, programs] = await Promise.all([api.get('/api/sessions?limit=12'), api.get('/api/programs')]);
    keep(TODAY, { sessions, programs });
  } catch (err) {
    const copy = kept(TODAY, null);
    if (!copy && !openHere().length) return failed(root, 'Today', null, err);
    ({ sessions, programs } = copy || { sessions: { sessions: [] }, programs: { programs: [] } });
    stale = true;
  }
  const gone = discarded(), done = finishedHere();
  const open = sessions.sessions.filter((s) => !s.end_time && !gone.has(s.id) && !done.has(s.id));
  if (stale) { for (const s of openHere()) if (!open.some((o) => o.id === s.id)) open.push(s); }
  else forgetClosed(open);
  const recent = sessions.sessions.filter((s) => s.end_time).slice(0, 5);
  const progs = programs.programs;
  const busy = open[0];
  root.innerHTML = '<div class="page">' + header('Today') + '<div class="body"><div data-notice></div>' +
    (stale ? '<div class="notice">No connection: showing what was last loaded.</div>' : '') +
    (open.length ? '<div class="section"><h2>In progress</h2>' + open.map((s) =>
      '<a class="card sel" href="#/session/' + s.id + '"><div class="card-head"><h3>' + esc(s.workout || 'Training session') + '</h3><span class="sub">Started ' +
      (day(s.start_time) === day(new Date().toISOString()) ? '' : day(s.start_time) + ', ') + time(s.start_time) +
      '</span></div><div class="row"><span class="muted grow" style="font-size:14px">' + plural(s.sets, 'set') + ' logged</span><span class="btn accent">Resume</span></div></a>').join('') + '</div>' : '') +
    '<div class="section"><h2>Start a workout</h2>' +
    (busy ? '<p class="sub" style="margin:0">Finish or discard ' + esc(busy.workout || 'the open session') + ' to start another.</p>' : '') +
    (progs.length ? progs.map((p) => {
      const next = p.id ? upNext(p, sessions.sessions) : null;
      return '<div class="card"><div class="card-head"><h3>' + esc(p.name || 'Workouts on their own') + '</h3>' +
        (p.id ? '<a class="sub" href="#/programs/' + p.id + '" style="text-decoration:underline">Program</a>' : '') + '</div>' +
        (p.workouts.length ? '<div class="chips">' + p.workouts.map((w) => '<button type="button" class="btn' + (w.id === next ? ' accent' : '') + '" data-start="' + w.id + '"' + (busy ? ' disabled' : '') +
          (w.id === next ? ' aria-label="' + esc(w.name) + ', up next"' : '') + '>' + esc(w.name) + (w.id === next ? ' <span class="next-tag">next</span>' : '') + '</button>').join('') + '</div>'
          : '<span class="muted" style="font-size:14px">No workouts yet.</span>') + '</div>';
    }).join('')
      : '<div class="empty">No programs yet. <a href="#/programs" style="text-decoration:underline">Make one</a>, or start an empty session.</div>') +
    (busy ? '' : '<button type="button" class="link" data-start="" style="align-self:flex-start;padding:8px 0">Start an empty session</button>') + '</div>' +
    (recent.length ? '<div class="section"><h2>Lately</h2><div class="list-group">' + recent.map(sessionLine).join('') + '</div><a class="sub" href="#/history" style="text-decoration:underline;padding:4px 0">All sessions</a></div>' : '') +
    '</div></div>';
  root.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-start]');
    if (!button || button.disabled) return;
    button.disabled = true;
    try { await startSession(Number(button.getAttribute('data-start')) || null); } catch (err) { button.disabled = false; notice(root, err); }
  });
}

// ---- Programs. ----
export async function programs(root) {
  loading(root, 'Programs');
  let data;
  try { data = await api.get('/api/programs'); } catch (err) { return failed(root, 'Programs', null, err); }
  const list = data.programs;
  const named = list.filter((p) => p.id), loose = list.find((p) => !p.id);
  root.innerHTML = '<div class="page">' + header('Programs', null, '<button type="button" class="btn strong" data-act="new">New</button>') + '<div class="body"><div data-notice></div>' +
    '<form class="card hidden" data-form="program"><label class="field">Name<input name="name" required autocomplete="off" placeholder="e.g. Push / pull / legs"></label>' +
    '<div class="row"><button class="btn strong" type="submit">Create</button><button class="btn" type="button" data-act="cancel">Cancel</button></div></form>' +
    (named.length ? '<div class="list-group">' + named.map((p) => rowLink('#/programs/' + p.id, p.name,
      [plural(p.workouts.length, 'workout'), p.starts_on && ('from ' + day(p.starts_on)), p.ends_on && ('to ' + day(p.ends_on)), p.goal].filter(Boolean).join(' · '))).join('') + '</div>'
      : '<div class="empty">No programs yet.</div>') +
    (loose && loose.workouts.length ? '<div class="section"><h2>Workouts on their own</h2><div class="list-group">' + loose.workouts.map((w) => rowLink('#/workouts/' + w.id, w.name)).join('') + '</div></div>' : '') +
    '</div></div>';
  const form = root.querySelector('form[data-form="program"]');
  root.addEventListener('click', (event) => {
    const act = event.target.closest('[data-act]');
    if (!act) return;
    if (act.dataset.act === 'new') { form.classList.remove('hidden'); form.elements.name.focus(); }
    if (act.dataset.act === 'cancel') form.classList.add('hidden');
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    try { const made = await api.post('/api/programs', { name: form.elements.name.value }); editNext('program', made.id); go('#/programs/' + made.id); } catch (err) { notice(root, err); }
  });
}

function exerciseNames(sets) {
  const names = [];
  for (const s of sets) if (!names.includes(s.exercise)) names.push(s.exercise);
  return names.join(', ');
}

export async function program(root, id) {
  loading(root, 'Program', '#/programs');
  let p;
  try { p = await api.get('/api/programs/' + id); } catch (err) { return failed(root, 'Program', '#/programs', err); }
  let editing = wantsEdit('program', id), order = null, dirty = false;
  leave.dirty = () => editing && dirty;

  function view() {
    const when = [p.starts_on && 'From ' + day(p.starts_on), p.ends_on && 'to ' + day(p.ends_on)].filter(Boolean).join(' ');
    root.innerHTML = '<div class="page">' + header(p.name, '#/programs', '<button type="button" class="btn" data-act="edit">Edit</button>') + '<div class="body"><div data-notice></div>' +
      (p.goal || when || p.notes ? '<div class="card">' + (p.goal ? '<div class="fact"><span>Goal</span><p>' + esc(p.goal) + '</p></div>' : '') +
        (when ? '<div class="fact"><span>Dates</span><p>' + esc(when) + '</p></div>' : '') +
        (p.notes ? '<div class="fact"><span>Notes</span><p class="notes">' + esc(p.notes) + '</p></div>' : '') + '</div>' : '') +
      '<div class="section"><h2>Workouts, in rotation order</h2>' + (p.workouts.length ? '<div class="list-group">' + p.workouts.map((w) =>
        rowLink('#/workouts/' + w.id, w.name, [plural(w.sets.length, 'set'), exerciseNames(w.sets)].filter(Boolean).join(' · '))).join('') + '</div>'
        : '<div class="empty">No workouts yet.<br><button type="button" class="btn" data-act="edit" style="margin-top:10px">Add a workout</button></div>') + '</div></div></div>';
  }

  function editor() {
    root.innerHTML = '<div class="page">' + header('Edit program', null, '', cancel) + '<div class="body"><div data-notice></div>' +
      '<form class="card" data-form="details"><label class="field">Name<input name="name" required value="' + esc(p.name) + '"></label>' +
      '<label class="field">Goal<input name="goal" value="' + esc(p.goal) + '" placeholder="In your words"></label>' +
      '<div class="pair"><label class="field">Starts<input type="date" name="starts_on" value="' + esc(p.starts_on) + '"></label>' +
      '<label class="field">Ends<input type="date" name="ends_on" value="' + esc(p.ends_on) + '"></label></div>' +
      '<label class="field">Notes<textarea name="notes" rows="2">' + esc(p.notes) + '</textarea></label></form>' +
      '<div class="section"><h2>Workouts, in rotation order</h2>' + (order.length ? '<div class="list-group">' + order.map((w, i) =>
        '<div class="row-link"><div class="meta"><b>' + esc(w.name) + '</b><span>' + plural(w.sets.length, 'set') + '</span></div><div class="row" style="gap:6px">' +
        '<button type="button" class="icon-btn" data-move="' + i + '" data-d="-1" aria-label="Move ' + esc(w.name) + ' up"' + (i === 0 ? ' disabled' : '') + '>↑</button>' +
        '<button type="button" class="icon-btn" data-move="' + i + '" data-d="1" aria-label="Move ' + esc(w.name) + ' down"' + (i === order.length - 1 ? ' disabled' : '') + '>↓</button></div></div>').join('') + '</div>' : '') +
      '<form class="add-exercise" data-form="workout"><input class="input grow" name="name" required placeholder="New workout, e.g. Push" autocomplete="off" aria-label="New workout name">' +
      '<button class="btn" type="submit">Add</button></form><span class="sub">Adding a workout saves the program and opens the new workout.</span></div>' +
      saveBar() +
      '<button type="button" class="btn danger" data-act="delete" style="align-self:flex-start">Delete program</button>' +
      '<span class="sub">Deleting a program keeps its workouts, on their own.</span></div></div>';
    autosize(root);
  }
  const draw = () => (editing ? editor() : view());

  async function saveAll() {
    const v = values(root.querySelector('form[data-form="details"]'));
    const fields = { name: v.name, goal: orNull(v.goal), starts_on: orNull(v.starts_on), ends_on: orNull(v.ends_on), notes: orNull(v.notes) };
    await api.patch('/api/programs/' + id, fields);
    Object.assign(p, fields);
    // The new order, by giving each workout the position its new place had.
    const positions = p.workouts.map((w) => w.position);
    for (let i = 0; i < order.length; i++) {
      if (order[i].position !== positions[i]) { await api.patch('/api/workouts/' + order[i].id, { position: positions[i] }); order[i].position = positions[i]; }
    }
    p.workouts = order.slice();
    dirty = false;
  }

  if (editing) order = p.workouts.slice();
  draw();
  root.addEventListener('input', () => { dirty = true; });
  root.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (event.target.dataset.form !== 'workout') return;
    try {
      await saveAll();
      const made = await api.post('/api/workouts', { program_id: Number(id), name: event.target.elements.name.value });
      editNext('workout', made.id); go('#/workouts/' + made.id);
    } catch (err) { notice(root, err); }
  });
  root.addEventListener('click', async (event) => {
    const act = event.target.closest('[data-act]');
    if (act && act.dataset.act === 'edit') { editing = true; dirty = false; order = p.workouts.slice(); editor(); return; }
    if (act && act.dataset.act === 'cancel') { editing = false; dirty = false; view(); return; }
    if (act && act.dataset.act === 'save') { try { await saveAll(); editing = false; view(); } catch (err) { notice(root, err); } return; }
    if (act && act.dataset.act === 'delete' && armed(act)) {
      try { await api.del('/api/programs/' + id); dirty = false; go('#/programs'); } catch (err) { notice(root, err); }
      return;
    }
    const move = event.target.closest('[data-move]');
    if (move) {
      const form = root.querySelector('form[data-form="details"]'), kept1 = values(form);
      const i = Number(move.dataset.move), j = i + Number(move.dataset.d);
      [order[i], order[j]] = [order[j], order[i]];
      dirty = true; editor();
      const again = root.querySelector('form[data-form="details"]');
      for (const k in kept1) if (again.elements[k]) again.elements[k].value = kept1[k];
    }
  });
}

// ---- A workout: its plan to read and start, and an editor for it. ----

// How a planned set reads: "8–12 reps · 60 kg · rest 1:30".
function setPlan(s) {
  const reps = range(s.repetitions_min, s.repetitions_max) + (s.amrap ? '+' : '');
  const load = range(s.load_min, s.load_max, ' kg');
  return [load && reps ? load + ' × ' + reps : load || (reps ? reps + ' reps' : (s.amrap ? 'As many as possible' : '')), (s.rpe_min != null || s.rpe_max != null) && 'RPE ' + range(s.rpe_min, s.rpe_max),
    s.rest_ms != null && 'rest ' + restText(s.rest_ms)].filter(Boolean).join(' · ') || 'No target';
}
// Consecutive sets that read the same are one line: 3 × "8–12 reps · 60 kg".
function planLines(sets) {
  const lines = [];
  for (const s of sets) {
    const text = setPlan(s), type = s.set_type && s.set_type !== 'working' ? s.set_type : null;
    const last = lines[lines.length - 1];
    if (last && last.text === text && last.type === type) last.n++; else lines.push({ n: 1, text, type });
  }
  return lines.map((l) => '<div class="plan-line"><span class="count num">' + l.n + ' ×</span><span class="grow">' + esc(l.text) + '</span>' +
    (l.type ? '<span class="tag">' + esc(TYPE_NAME[l.type] || l.type) + '</span>' : '') + '</div>').join('');
}
// Sets by exercise. A plan keeps runs as they are (the order is the plan); what was done
// puts all of an exercise's sets together, in the order the exercises were first done.
function byExercise(sets, copy, merge) {
  const groups = [];
  for (const s of sets) {
    const set = copy ? copy(s) : s;
    const into = merge ? groups.find((g) => g.exercise.toLowerCase() === s.exercise.toLowerCase()) : groups[groups.length - 1];
    if (into && (merge || into.exercise === s.exercise)) into.sets.push(set); else groups.push({ exercise: s.exercise, sets: [set] });
  }
  return groups;
}
// Each set's mark: 1, 2, 3 for working sets; W, T, B, D for the others.
function marks(sets) { let n = 0; return sets.map((s) => { const t = s.set_type || 'working'; return t === 'working' ? String(++n) : TYPE_MARK[t] || '?'; }); }

export async function workout(root, id) {
  loading(root, 'Workout', '#/programs');
  let w, progs, known;
  try {
    [w, progs, known] = await Promise.all([api.get('/api/workouts/' + id), api.get('/api/programs'), api.get('/api/exercises')]);
  } catch (err) { return failed(root, 'Workout', '#/programs', err); }
  const back = w.program_id ? '#/programs/' + w.program_id : '#/programs';
  const copy = (s) => { const set = {}; for (const k of PRESCRIBED) set[k] = s[k]; return set; };
  // Consecutive sets of one exercise are one card, so the order is kept exactly.
  let groups = byExercise(w.sets, copy);
  let editing = wantsEdit('workout', id), dirty = false, bad = null;
  leave.dirty = () => editing && dirty;

  function view() {
    const prog = progs.programs.find((p) => p.id && p.id === w.program_id);
    root.innerHTML = '<div class="page">' + header(w.name, back, '<div class="row"><button type="button" class="btn" data-act="edit">Edit</button><button type="button" class="btn accent" data-act="start">Start</button></div>') +
      '<div class="body"><div data-notice></div>' +
      (prog || w.notes ? '<div class="card">' + (prog ? '<div class="fact"><span>Program</span><p><a href="#/programs/' + prog.id + '" style="text-decoration:underline">' + esc(prog.name) + '</a></p></div>' : '') +
        (w.notes ? '<div class="fact"><span>Notes</span><p class="notes">' + esc(w.notes) + '</p></div>' : '') + '</div>' : '') +
      (groups.length ? groups.map((g) => '<div class="card"><h3>' + esc(g.exercise) + '</h3><div class="plan">' + planLines(g.sets) + '</div></div>').join('')
        : '<div class="empty">No exercises yet.<br><button type="button" class="btn" data-act="edit" style="margin-top:10px">Add exercises</button></div>') + '</div></div>';
  }

  function setRows(g, gi) {
    const mk = marks(g.sets);
    return '<div class="set-row head"><span>Set</span><span>kg</span><span>Reps</span><span>Rest</span><span></span></div>' + g.sets.map((s, si) => {
      const type = s.set_type || 'working';
      const at = 'data-g="' + gi + '" data-s="' + si + '"';
      const wrong = (k) => (bad && bad.g === gi && bad.s === si && bad.k === k ? ' aria-invalid="true" class="bad"' : '');
      // A field not understood shows what was typed, not the NaN it parsed to.
      const shown = (k, text, parsed) => esc(parsed.some((v) => typeof v === 'number' && isNaN(v)) && s.typed ? s.typed[k] : text);
      return '<div class="set-row"><label class="badge t-' + type + '" title="' + esc(TYPE_NAME[type]) + '"><span>' + mk[si] + '</span><select ' + at + ' data-k="set_type" aria-label="Set ' + mk[si] + ' type">' +
        SET_TYPES.map(([v, t]) => '<option value="' + v + '"' + (type === v ? ' selected' : '') + '>' + t + '</option>').join('') + '</select></label>' +
        '<input ' + at + ' data-k="load" inputmode="decimal" value="' + shown('load', range(s.load_min, s.load_max), [s.load_min, s.load_max]) + '" aria-label="Load in kg, e.g. 60 or 60–70" autocomplete="off"' + wrong('load') + '>' +
        '<input ' + at + ' data-k="reps" value="' + shown('reps', rangeInput(s.repetitions_min, s.repetitions_max, s.amrap), [s.repetitions_min, s.repetitions_max]) + '" aria-label="Reps, e.g. 8, 8–12 or 8+ for as many as possible" autocomplete="off"' + wrong('reps') + '>' +
        '<input ' + at + ' data-k="rest" value="' + shown('rest', restText(s.rest_ms), [s.rest_ms]) + '" aria-label="Rest, e.g. 90, 1:30 or 2m" autocomplete="off"' + wrong('rest') + '>' +
        '<button type="button" class="icon-btn" data-act="remove-set" ' + at + ' aria-label="Remove set ' + mk[si] + '">×</button></div>';
    }).join('');
  }

  function editor() {
    const options = progs.programs.filter((p) => p.id).map((p) => '<option value="' + p.id + '"' + (p.id === w.program_id ? ' selected' : '') + '>' + esc(p.name) + '</option>').join('');
    root.innerHTML = '<div class="page">' + header('Edit workout', null, '', cancel) + '<div class="body"><div data-notice></div>' +
      '<div class="card"><label class="field">Name<input data-w="name" value="' + esc(w.name) + '" required></label>' +
      '<label class="field">Program<select data-w="program_id"><option value="">None, on its own</option>' + options + '</select></label>' +
      '<label class="field">Notes<textarea data-w="notes" rows="2">' + esc(w.notes) + '</textarea></label></div>' +
      '<p class="sub hint">kg: 60 or 60–70. Reps: 8, 8–12, or 8+ for as many as possible. Rest: 90, 1:30 or 2m. Tap a set number for warm-up, top, back-off or drop.</p>' +
      groups.map((g, gi) => '<div class="card"><div class="card-head"><h3>' + esc(g.exercise) + '</h3><div class="row" style="gap:6px">' +
        '<button type="button" class="icon-btn" data-act="up" data-g="' + gi + '" aria-label="Move ' + esc(g.exercise) + ' up"' + (gi === 0 ? ' disabled' : '') + '>↑</button>' +
        '<button type="button" class="icon-btn" data-act="down" data-g="' + gi + '" aria-label="Move ' + esc(g.exercise) + ' down"' + (gi === groups.length - 1 ? ' disabled' : '') + '>↓</button>' +
        '<button type="button" class="icon-btn" data-act="remove-group" data-g="' + gi + '" aria-label="Remove ' + esc(g.exercise) + '">×</button></div></div>' +
        '<div class="sets">' + setRows(g, gi) + '</div><button type="button" class="btn small" data-act="add-set" data-g="' + gi + '" style="align-self:flex-start">+ Set</button></div>').join('') +
      '<form class="add-exercise" data-form="exercise"><input class="input grow" name="name" list="ex-names" required placeholder="Add an exercise" autocomplete="off" aria-label="Exercise to add">' +
      '<datalist id="ex-names">' + known.exercises.map((e) => '<option value="' + esc(e.name) + '">').join('') + '</datalist><button class="btn" type="submit">Add</button></form>' +
      saveBar('Save workout') +
      '<button type="button" class="btn danger" data-act="delete" style="align-self:flex-start">Delete workout</button>' +
      '<span class="sub">Sessions that followed this workout keep their sets.</span></div></div>';
    autosize(root);
    const wrong = root.querySelector('[aria-invalid="true"]');
    if (wrong) { wrong.scrollIntoView({ block: 'center' }); wrong.focus(); }
  }
  const draw = () => (editing ? editor() : view());

  function readInto() {
    if (!editing) return;
    root.querySelectorAll('[data-g][data-s][data-k]').forEach((el) => {
      const s = groups[Number(el.dataset.g)].sets[Number(el.dataset.s)];
      const k = el.dataset.k;
      s.typed = s.typed || {};
      s.typed[k] = el.value;
      if (k === 'set_type') s.set_type = el.value;
      else if (k === 'reps') { const r = parseRange(el.value); s.repetitions_min = r.min; s.repetitions_max = r.max; s.amrap = r.plus || null; }
      else if (k === 'load') { const r = parseRange(el.value); s.load_min = r.min; s.load_max = r.max; if (r.plus) s.load_min = s.load_max = NaN; }
      else if (k === 'rest') s.rest_ms = parseRest(el.value);
    });
    const name = root.querySelector('[data-w="name"]'), prog = root.querySelector('[data-w="program_id"]'), notes = root.querySelector('[data-w="notes"]');
    w.name = name.value; w.program_id = prog.value ? Number(prog.value) : null; w.notes = notes.value;
  }

  const FIELD = { repetitions_min: 'reps', repetitions_max: 'reps', load_min: 'load', load_max: 'load', rest_ms: 'rest' };
  const WORD = { reps: 'Reps', load: 'kg', rest: 'Rest' };
  const HINT = { reps: 'Try 8, 8–12 or 8+.', load: 'Try 60 or 60–70.', rest: 'Try 90, 1:30 or 2m.' };
  function prescription() {
    const out = [];
    groups.forEach((g, gi) => {
      const mk = marks(g.sets);
      g.sets.forEach((s, si) => {
        const set = { exercise: g.exercise };
        for (const k of PRESCRIBED) {
          const v = s[k];
          if (typeof v === 'number' && isNaN(v)) {
            bad = { g: gi, s: si, k: FIELD[k] };
            throw new api.ApiError(400, { message: g.exercise + ', set ' + mk[si] + ': ' + (WORD[FIELD[k]] || k) + ' not understood. ' + (HINT[FIELD[k]] || '') });
          }
          if (v != null && v !== '') set[k] = v;
        }
        if (set.set_type === 'working') delete set.set_type;
        out.push(set);
      });
    });
    bad = null;
    return out;
  }

  draw();
  root.addEventListener('input', () => { dirty = true; });
  root.addEventListener('change', (event) => {
    dirty = true;
    if (event.target.dataset.k === 'set_type') { readInto(); editor(); } // the badge shows the new type
  });
  root.addEventListener('submit', (event) => {
    event.preventDefault();
    readInto();
    const name = event.target.elements.name.value.trim();
    if (!name) return;
    const known1 = known.exercises.find((e) => e.name.toLowerCase() === name.toLowerCase());
    groups.push({ exercise: known1 ? known1.name : name, sets: [{ repetitions_min: null, repetitions_max: null, load_min: null, load_max: null, rest_ms: null }] });
    dirty = true; editor();
  });
  root.addEventListener('click', async (event) => {
    const el = event.target.closest('[data-act]');
    if (!el) return;
    const act = el.dataset.act, gi = Number(el.dataset.g), si = Number(el.dataset.s);
    if (act === 'edit') { editing = true; dirty = false; editor(); return; }
    if (act === 'cancel') { groups = byExercise(w.sets, copy); editing = false; dirty = false; bad = null; view(); return; }
    if (['add-set', 'remove-set', 'remove-group', 'up', 'down'].includes(act)) {
      readInto();
      if (act === 'add-set') { const last = groups[gi].sets[groups[gi].sets.length - 1]; groups[gi].sets.push({ ...last, set_type: last.set_type === 'warmup' ? 'working' : last.set_type }); }
      if (act === 'remove-set') { groups[gi].sets.splice(si, 1); if (!groups[gi].sets.length) groups.splice(gi, 1); }
      if (act === 'remove-group') groups.splice(gi, 1);
      if (act === 'up' || act === 'down') { const j = gi + (act === 'up' ? -1 : 1); [groups[gi], groups[j]] = [groups[j], groups[gi]]; }
      dirty = true; bad = null; editor();
      return;
    }
    if (act === 'save') {
      readInto();
      let sets;
      try { sets = prescription(); } catch (err) { editor(); notice(root, err); return; }
      try {
        if (dirty) await api.patch('/api/workouts/' + id, { name: w.name, program_id: w.program_id, notes: orNull(w.notes), sets });
        w = await api.get('/api/workouts/' + id);
        groups = byExercise(w.sets, copy);
        editing = false; dirty = false; view();
      } catch (err) { notice(root, err); }
      return;
    }
    if (act === 'start') {
      el.disabled = true;
      try { await startSession(Number(id)); } catch (err) { el.disabled = false; notice(root, err); }
      return;
    }
    if (act === 'delete' && armed(el)) {
      try { await api.del('/api/workouts/' + id); dirty = false; go(back); } catch (err) { notice(root, err); }
    }
  });
}

// ---- Exercises. ----
export async function exercises(root) {
  loading(root, 'Exercises');
  let data;
  try { data = await api.get('/api/exercises'); } catch (err) { return failed(root, 'Exercises', null, err); }
  const all = data.exercises;
  root.innerHTML = '<div class="page">' + header('Exercises', null, '<button type="button" class="btn strong" data-act="new">New</button>') + '<div class="body"><div data-notice></div>' +
    '<form class="card hidden" data-form="exercise"><label class="field">Name<input name="name" required autocomplete="off"></label>' +
    '<label class="check"><input type="checkbox" name="unilateral"> One side at a time</label>' +
    '<div class="row"><button class="btn strong" type="submit">Create</button><button class="btn" type="button" data-act="cancel">Cancel</button></div></form>' +
    '<input class="input search" type="search" placeholder="Search ' + all.length + ' exercises" aria-label="Search exercises" data-search>' +
    '<div data-list></div></div></div>';
  const list = root.querySelector('[data-list]');
  function show(filter) {
    const f = filter.trim().toLowerCase();
    const shown = all.filter((e) => !f || e.name.toLowerCase().includes(f));
    list.innerHTML = shown.length ? '<div class="list-group">' + shown.map((e) => rowLink('#/exercises/' + e.id, e.name,
      [plural(e.performed_sets, 'set'), e.last_session_start && ('last ' + day(e.last_session_start)), e.unilateral && 'one side at a time'].filter(Boolean).join(' · '))).join('') + '</div>'
      : '<div class="empty">' + (all.length ? 'No exercise matches.' : 'No exercises yet. They are made when a workout or a set first names them.') + '</div>';
  }
  show('');
  root.querySelector('[data-search]').addEventListener('input', (event) => show(event.target.value));
  const form = root.querySelector('form[data-form="exercise"]');
  root.addEventListener('click', (event) => {
    const act = event.target.closest('[data-act]');
    if (!act) return;
    if (act.dataset.act === 'new') { form.classList.remove('hidden'); form.elements.name.focus(); }
    if (act.dataset.act === 'cancel') form.classList.add('hidden');
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    try {
      const made = await api.post('/api/exercises', { name: form.elements.name.value, unilateral: form.elements.unilateral.checked });
      go('#/exercises/' + made.id);
    } catch (err) { notice(root, err); }
  });
}

export async function exercise(root, id) {
  loading(root, 'Exercise', '#/exercises');
  let e;
  try {
    const all = await api.get('/api/exercises');
    e = all.exercises.find((x) => String(x.id) === String(id));
    if (!e) throw new api.ApiError(404, { message: 'No such exercise' });
  } catch (err) { return failed(root, 'Exercise', '#/exercises', err); }
  let history = null;
  try { history = e.performed_sets ? await api.get('/api/history?exercise=' + encodeURIComponent(e.name) + '&sessions=200') : null; } catch (err) { history = null; }
  const sessions = history ? history.sessions : [];
  let editing = false, dirty = false, shown = 10;
  leave.dirty = () => editing && dirty;

  function sessionCard(s) {
    return '<a class="card" href="#/history/' + s.id + '"><div class="card-head"><h3 style="font-size:14px">' + day(s.start_time) + '</h3><span class="sub">' + plural(s.sets.length, 'set') + '</span></div>' +
      '<div class="history-sets num">' + s.sets.map((x) => '<span>' + esc(x.load == null ? (x.repetitions == null ? '–' : x.repetitions + ' reps') : kg(x.load) + ' × ' + (x.repetitions == null ? '–' : x.repetitions)) +
        (x.side ? ' ' + x.side[0].toUpperCase() : '') + (x.set_type === 'warmup' ? ' <span class="muted">W</span>' : '') + '</span>').join('') + '</div></a>';
  }

  function view() {
    const data = points(sessions), pts = data.points;
    const best = pts.reduce((a, p) => (!a || p.v > a.v ? p : a), null), last = pts[pts.length - 1];
    const facts = [e.unilateral && 'One side at a time', plural(e.performed_sets, 'set') + ' in ' + plural(sessions.length, 'session'), e.last_session_start && 'last ' + day(e.last_session_start)].filter(Boolean);
    root.innerHTML = '<div class="page">' + header(e.name, '#/exercises', '<button type="button" class="btn" data-act="edit">Edit</button>') + '<div class="body"><div data-notice></div>' +
      '<p class="sub" style="margin:0">' + esc(facts.join(' · ')) + '</p>' +
      (e.notes ? '<div class="card"><p class="notes" style="margin:0">' + esc(e.notes) + '</p></div>' : '') +
      (pts.length >= 2 ? '<div class="card"><div class="card-head"><h3>' + (data.byLoad ? 'Heaviest set, kg' : 'Most reps in a set') + '</h3><span class="sub">per session</span></div>' +
        '<div class="stats"><div><span>Latest</span><b class="num">' + esc(setText(last.set)) + '</b></div><div><span>Best</span><b class="num">' + esc(setText(best.set)) + '</b><span>' + esc(day(best.start)) + '</span></div></div>' +
        '<div class="chart" data-chart></div></div>' : '') +
      '<div class="section"><h2>History</h2>' + (sessions.length ? sessions.slice(0, shown).map(sessionCard).join('') +
        (sessions.length > shown ? '<button type="button" class="btn" data-act="more" style="align-self:center">Show more</button>' : '') : '<div class="empty">Not done yet.</div>') + '</div></div></div>';
    const box = root.querySelector('[data-chart]');
    if (box) progressChart(box, data);
  }

  function editor() {
    root.innerHTML = '<div class="page">' + header('Edit exercise', null, '', cancel) + '<div class="body"><div data-notice></div>' +
      '<form class="card" data-form="exercise"><label class="field">Name<input name="name" required value="' + esc(e.name) + '"></label>' +
      '<label class="check"><input type="checkbox" name="unilateral"' + (e.unilateral ? ' checked' : '') + '> One side at a time (each side is its own set)</label>' +
      '<label class="field">Notes<textarea name="notes" rows="2">' + esc(e.notes) + '</textarea></label></form>' +
      saveBar() +
      (e.performed_sets ? '<span class="sub">An exercise with sets cannot be deleted.</span>' : '<button type="button" class="btn danger" data-act="delete" style="align-self:flex-start">Delete exercise</button>') + '</div></div>';
    autosize(root);
  }

  async function saveIt() {
    const f = root.querySelector('form[data-form="exercise"]').elements;
    try {
      const done = await api.patch('/api/exercises/' + id, { name: f.name.value, unilateral: f.unilateral.checked, notes: orNull(f.notes.value) });
      Object.assign(e, { name: done.name || f.name.value, unilateral: f.unilateral.checked, notes: orNull(f.notes.value) });
      editing = false; dirty = false; view();
    } catch (err) { notice(root, err); }
  }

  view();
  root.addEventListener('input', () => { dirty = true; });
  root.addEventListener('change', () => { dirty = true; });
  root.addEventListener('submit', (event) => { event.preventDefault(); saveIt(); });
  root.addEventListener('click', async (event) => {
    const el = event.target.closest('[data-act]');
    if (!el) return;
    if (el.dataset.act === 'edit') { editing = true; dirty = false; editor(); }
    if (el.dataset.act === 'cancel') { editing = false; dirty = false; view(); }
    if (el.dataset.act === 'save') saveIt();
    if (el.dataset.act === 'more') { shown += 20; view(); }
    if (el.dataset.act === 'delete' && armed(el)) {
      try { await api.del('/api/exercises/' + id); dirty = false; go('#/exercises'); } catch (err) { notice(root, err); }
    }
  });
}

// ---- History: sessions, newest first, a page at a time. ----
export async function history(root) {
  loading(root, 'History');
  const PAGE = 30;
  let first;
  try { first = await api.get('/api/sessions?limit=' + PAGE); } catch (err) { return failed(root, 'History', null, err); }
  root.innerHTML = '<div class="page">' + header('History', null, '<button type="button" class="btn" data-act="log">Log past</button>') + '<div class="body"><div data-notice></div>' +
    '<form class="card hidden" data-form="past"><label class="field">When<input type="datetime-local" name="start" required></label>' +
    '<span class="sub">A session done earlier; add its sets once it is made.</span><div class="row"><button class="btn strong" type="submit">Create</button>' +
    '<button class="btn" type="button" data-act="cancel">Cancel</button></div></form><div class="list-group" data-list></div>' +
    '<button type="button" class="btn hidden" data-act="more" style="align-self:center">Load more</button></div></div>';
  const list = root.querySelector('[data-list]'), more = root.querySelector('[data-act="more"]');
  let oldest = null;
  function add(sessions) {
    if (!sessions.length && !list.children.length) list.outerHTML = '<div class="empty">No sessions yet.</div>';
    list.insertAdjacentHTML('beforeend', sessions.map(sessionLine).join(''));
    if (sessions.length) oldest = sessions[sessions.length - 1].start_time;
    more.classList.toggle('hidden', sessions.length < PAGE);
  }
  add(first.sessions);
  const form = root.querySelector('form[data-form="past"]');
  root.addEventListener('click', async (event) => {
    const act = event.target.closest('[data-act]');
    if (!act) return;
    if (act.dataset.act === 'more') {
      act.disabled = true;
      try { add((await api.get('/api/sessions?limit=' + PAGE + '&until=' + encodeURIComponent(oldest))).sessions); } catch (err) { notice(root, err); }
      act.disabled = false;
    }
    if (act.dataset.act === 'log') { form.classList.remove('hidden'); form.elements.start.focus(); }
    if (act.dataset.act === 'cancel') form.classList.add('hidden');
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const when = new Date(form.elements.start.value);
    try {
      const made = await api.post('/api/sessions/logged', { start_time: when.toISOString(), start_offset: offset(when), sets: [] });
      go('#/history/' + made.id);
    } catch (err) { notice(root, err); }
  });
}

// ---- One session, after the fact: read it; edit it on request. ----
export async function sessionDetail(root, id) {
  loading(root, 'Session', '#/history');
  let s, known;
  try { [s, known] = await Promise.all([api.get('/api/sessions/' + id), api.get('/api/exercises')]); } catch (err) { return failed(root, 'Session', '#/history', err); }
  // While editing: changes to sets by id, sets to delete, sets to add. Sent on Save.
  let editing = false, dirty = false, edits = new Map(), deleting = new Set(), adding = [];
  leave.dirty = () => editing && dirty;
  const local = (iso) => { if (!iso) return ''; const d = new Date(iso); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
  // One-side sets count in pairs, as in the session: 1L 1R 2L 2R.
  function numbered(sets) {
    const n = { left: 0, right: 0, none: 0 };
    return sets.map((d) => {
      const side = d.side || 'none';
      return { d, mark: (d.set_type === 'warmup' ? 'W' : String(++n[side])) + (d.side ? d.side[0].toUpperCase() : '') };
    });
  }
  const title = s.workout || 'Training session';

  function view() {
    const groups = byExercise(s.performed_sets, null, true);
    const span = time(s.start_time) + (s.end_time ? '–' + time(s.end_time) : '');
    const open = s.end_time ? '' : '<a class="btn accent" href="#/session/' + id + '">Open</a>';
    root.innerHTML = '<div class="page">' + header(title, '#/history', '<div class="row">' + open + '<button type="button" class="btn" data-act="edit">Edit</button></div>') + '<div class="body"><div data-notice></div>' +
      '<p class="summary num">' + esc(day(s.start_time) + ' · ' + span) + '</p><div class="stats">' +
      '<div><span>Length</span><b class="num">' + (s.end_time ? esc(duration(Date.parse(s.end_time) - Date.parse(s.start_time))) : 'In progress') + '</b></div>' +
      '<div><span>Sets</span><b class="num">' + s.performed_sets.length + '</b></div>' + (s.rpe != null ? '<div><span>RPE</span><b class="num">' + esc(s.rpe) + '</b></div>' : '') + '</div>' +
      (s.notes ? '<div class="card"><p class="notes" style="margin:0">' + esc(s.notes) + '</p></div>' : '') +
      (groups.length ? groups.map((g) => '<div class="card"><h3>' + esc(g.exercise) + '</h3><div class="plan">' +
        numbered(g.sets).map(({ d, mark }) => '<div class="plan-line"><span class="count num' + (d.set_type === 'warmup' ? ' warm' : '') + '">' + mark + '</span><span class="grow num">' + esc(setText(d, true)) + '</span>' +
          (d.rpe != null ? '<span class="sub">RPE ' + esc(d.rpe) + '</span>' : '') + (d.set_type && d.set_type !== 'working' && d.set_type !== 'warmup' ? '<span class="tag">' + esc(TYPE_NAME[d.set_type] || d.set_type) + '</span>' : '') + '</div>').join('') +
        '</div></div>').join('') : '<div class="empty">No sets logged.</div>') +
      (s.prescribed_sets.length ? '<details class="card"><summary class="sub" style="cursor:pointer">The plan for the day</summary>' +
        byExercise(s.prescribed_sets).map((g) => '<div class="fact"><span>' + esc(g.exercise) + '</span><div class="plan">' + planLines(g.sets) + '</div></div>').join('') + '</details>' : '') +
      '</div></div>';
  }

  // The sets as they would be after Save.
  function current() {
    const sets = s.performed_sets.filter((d) => !deleting.has(d.id)).map((d) => ({ ...d, ...(edits.get(d.id) || {}) }));
    return sets.concat(adding);
  }

  function editor() {
    const groups = byExercise(current(), null, true);
    root.innerHTML = '<div class="page">' + header('Edit session', null, '', cancel) + '<div class="body"><div data-notice></div>' +
      '<form class="card" data-form="session"><div class="section"><label class="field">Started<input type="datetime-local" name="start" value="' + local(s.start_time) + '" required></label>' +
      '<label class="field">Ended<input type="datetime-local" name="end" value="' + local(s.end_time) + '"></label></div>' +
      '<label class="field">Session RPE (0–10)<input name="rpe" inputmode="decimal" value="' + esc(s.rpe) + '"></label>' +
      '<label class="field">Notes<textarea name="notes" rows="2">' + esc(s.notes) + '</textarea></label></form>' +
      groups.map((g) => '<div class="card"><h3>' + esc(g.exercise) + '</h3><div class="done-row head"><span></span><span>kg</span><span>Reps</span><span>RPE</span><span></span></div>' +
        numbered(g.sets).map(({ d, mark }) => '<div class="done-row" data-set="' + d.id + '"><span class="n">' + mark + '</span>' +
          '<input inputmode="decimal" data-k="load" value="' + esc(d.load) + '" aria-label="Load in kg"><input inputmode="numeric" data-k="repetitions" value="' + esc(d.repetitions) + '" aria-label="Reps">' +
          '<input inputmode="decimal" data-k="rpe" value="' + esc(d.rpe) + '" aria-label="RPE"><button type="button" class="icon-btn" data-act="delete-set" aria-label="Delete set ' + mark + '">×</button></div>').join('') + '</div>').join('') +
      '<form class="card" data-form="add"><h3>Add a set</h3><input class="input" name="exercise" list="ex-names" required placeholder="Exercise" autocomplete="off" aria-label="Exercise">' +
      '<datalist id="ex-names">' + known.exercises.map((e) => '<option value="' + esc(e.name) + '">').join('') + '</datalist>' +
      '<div class="pair"><input class="input" name="load" inputmode="decimal" placeholder="kg" aria-label="Load in kg"><input class="input" name="repetitions" inputmode="numeric" placeholder="Reps" aria-label="Reps"></div>' +
      '<button class="btn" type="submit" style="align-self:flex-start">Add set</button></form>' +
      saveBar() +
      '<button type="button" class="btn danger" data-act="delete" style="align-self:flex-start">Delete session</button></div></div>';
    autosize(root);
  }

  // The session's fields as typed, so a redraw (a set added or deleted) keeps them.
  function sessionFields() {
    const form = root.querySelector('form[data-form="session"]');
    return form ? { start: form.elements.start.value, end: form.elements.end.value, rpe: form.elements.rpe.value, notes: form.elements.notes.value } : null;
  }
  function redrawEditor() {
    const f = sessionFields();
    editor();
    if (f) { const el = root.querySelector('form[data-form="session"]').elements; el.start.value = f.start; el.end.value = f.end; el.rpe.value = f.rpe; el.notes.value = f.notes; }
  }
  const numeric = (raw) => { const v = number(raw); return isNaN(v) ? raw : v; };

  async function saveAll() {
    const f = sessionFields();
    // The time fields hold minutes: a time is sent only if it was changed, so saving
    // does not cut the seconds off the times as they were recorded.
    const change = { rpe: f.rpe === '' ? null : numeric(f.rpe), notes: orNull(f.notes) };
    if (f.start !== local(s.start_time)) { const start = new Date(f.start); change.start_time = start.toISOString(); change.start_offset = offset(start); }
    if (f.end !== local(s.end_time)) { const end = f.end ? new Date(f.end) : null; change.end_time = end ? end.toISOString() : null; change.end_offset = end ? offset(end) : null; }
    await api.patch('/api/sessions/' + id, change);
    for (const [sid, change] of edits) if (!deleting.has(sid)) { await api.patch('/api/sets/' + sid, change); edits.delete(sid); }
    for (const sid of deleting) { await api.del('/api/sets/' + sid); deleting.delete(sid); }
    while (adding.length) {
      const a = adding[0], body = { exercise: a.exercise };
      if (a.load != null) body.load = a.load;
      if (a.repetitions != null) body.repetitions = a.repetitions;
      if (a.rpe != null) body.rpe = a.rpe;
      await api.post('/api/sessions/' + id + '/sets', body);
      adding.shift();
    }
    s = await api.get('/api/sessions/' + id);
    dirty = false;
  }

  view();
  root.addEventListener('input', () => { dirty = true; });
  root.addEventListener('change', (event) => {
    dirty = true;
    const input = event.target.closest('[data-set] input[data-k]');
    if (!input) return;
    const sid = input.closest('[data-set]').dataset.set;
    const added = adding.find((a) => a.id === sid);
    const value = numeric(input.value);
    if (added) { added[input.dataset.k] = value; return; }
    const key = Number(sid);
    edits.set(key, { ...(edits.get(key) || {}), [input.dataset.k]: value === '' ? null : value });
  });
  root.addEventListener('submit', (event) => {
    event.preventDefault();
    if (event.target.dataset.form !== 'add') return;
    const f = event.target.elements;
    const name = f.exercise.value.trim();
    if (!name) return;
    const found = known.exercises.find((e) => e.name.toLowerCase() === name.toLowerCase());
    adding.push({ id: 'new' + Date.now(), exercise: found ? found.name : name, load: f.load.value === '' ? null : numeric(f.load.value), repetitions: f.repetitions.value === '' ? null : numeric(f.repetitions.value), set_type: 'working' });
    dirty = true; redrawEditor();
  });
  root.addEventListener('click', async (event) => {
    const el = event.target.closest('[data-act]');
    if (!el) return;
    const act = el.dataset.act;
    if (act === 'edit') { editing = true; dirty = false; edits = new Map(); deleting = new Set(); adding = []; editor(); }
    if (act === 'cancel') { editing = false; dirty = false; view(); }
    if (act === 'save') {
      el.disabled = true;
      try { await saveAll(); editing = false; view(); } catch (err) { el.disabled = false; notice(root, err); }
    }
    if (act === 'delete-set') {
      const sid = el.closest('[data-set]').dataset.set;
      const i = adding.findIndex((a) => a.id === sid);
      if (i >= 0) adding.splice(i, 1); else deleting.add(Number(sid));
      dirty = true; redrawEditor();
    }
    if (act === 'delete' && armed(el)) {
      try { await api.del('/api/sessions/' + id); dirty = false; go('#/history'); } catch (err) { notice(root, err); }
    }
  });
}
