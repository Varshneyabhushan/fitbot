// The session screen: an overview of set chips and a focus mode that goes set by set; a
// session in progress opens on the set in hand. Start counts the working time, with the
// set's load and reps open to change until End set logs it; Log records a set as it
// stands, done without the timer. Either way the screen turns to the rest timer, which
// counts up from 00:00, so the person sees how long they have rested, and beeps when the
// planned rest is reached. Every write goes through the outbox, so a set is never lost for
// want of signal; reopened, the screen rebuilds from the session, from what is still
// waiting to be sent, and from the sets added on this phone that nothing has been logged
// in yet.
//
// The agent may change the session while it is open (a new plan for the day, a set the
// person told it about), so the screen reads it again every few seconds and redraws what
// changed, keeping what the person is doing: the set in hand, its timer, the values they
// typed, and the field under their fingers.

import * as api from './api.js';
import { esc, kg, clock, stopwatch, offset, range, icons, armed, duration } from './ui.js';

const CACHE = 'fitbot.session.';
const LAST = 'fitbot.last.';
const POLL_MS = 5000; // how often an open session is read again for changes made elsewhere
const CALM_MS = 1000; // no redraw this soon after a touch, so a tap lands where it was aimed
const FLASH_MS = 4000; // how long a set changed elsewhere stays marked

function load(key, fallback) { try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; } }
function save(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage full or off */ } }

// A set as a chip reads it: "70×8", or "15" with no load.
function setLabel(load, reps) { return load == null ? (reps == null ? '–' : String(reps)) : kg(load) + '×' + (reps == null ? '–' : reps); }
function setWords(load, reps) { return load == null ? (reps == null ? '–' : reps + ' reps') : kg(load) + ' × ' + (reps == null ? '–' : reps); }

// A beep (and a buzz where the phone can) when rest is over. Browsers allow sound only
// after a tap, so the first tap on the screen makes the audio context.
let audio = null;
function unlockAudio() {
  if (!audio) { try { audio = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { audio = null; } }
  if (audio && audio.state === 'suspended') audio.resume().catch(() => {});
}
function beep() {
  if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
  if (!audio) return;
  const t = audio.currentTime;
  [0, 0.25].forEach((d) => {
    const o = audio.createOscillator(), g = audio.createGain();
    o.frequency.value = 880;
    g.gain.setValueAtTime(0.0001, t + d);
    g.gain.exponentialRampToValueAtTime(0.3, t + d + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.18);
    o.connect(g).connect(audio.destination);
    o.start(t + d); o.stop(t + d + 0.2);
  });
}

export function sessionScreen(root, id) {
  const sid = Number(id);
  const EXTRA = CACHE + id + '.extra'; // sets added here: [{exercise, unilateral}]
  let S = null; // {id, workout, start, ended, end, slots, groups}
  const ui = { mode: 'overview', phase: 'ready', sel: 0, last: null, workStart: 0, restStart: 0, restPlan: null, alerted: true, error: null, adding: false, need: null, loggedAt: 0, paused: null,
    pressedAt: 0, updated: 0, flash: new Set() };
  let exercises = null, lock = null, alive = true;
  let seen = null, held = null, polling = false; // the server's session as last applied; a newer one not yet drawn
  let outboxMoves = 0; // counts the outbox's changes: a read that crossed one may be older than the screen
  let template = null; // the workout's own sets, by exercise, to tell its loads from a plan made for the day
  const saveTimers = new Map(); // slot → {timer, save}
  const lastTime = {}; // exercise, lower case → {date, sets} from its latest other session
  const asked = new Set(); // the exercises whose history the server has answered for

  // ---- Loading: the session as the server has it, then what is still waiting. ----
  async function open() {
    let session = null;
    try {
      session = await api.get('/api/sessions/' + id);
      save(CACHE + id, session);
      seen = JSON.stringify(session);
    } catch (err) {
      session = load(CACHE + id, null);
      if (!session) { root.innerHTML = '<div class="page full"><div class="loading">' + (err.status === 404 ? 'No such session.' : 'Could not load the session. Check your connection.') + ' <a href="#/" style="text-decoration:underline">Today</a></div></div>'; return; }
      ui.error = 'Offline: showing the session as last loaded.';
    }
    if (!alive) return;
    build(withWaiting(session));
    wake();
    fetchLast();
    fetchTemplate(session.workout_id);
  }

  // The workout the session was started from, as it is saved: a planned set the same as
  // the workout's is the template's, not a plan made for today.
  async function fetchTemplate(workoutId) {
    if (!workoutId) return;
    try {
      const w = await api.get('/api/workouts/' + workoutId);
      const byName = {};
      for (const p of w.sets || []) (byName[p.exercise.toLowerCase()] ||= []).push(p);
      template = byName;
      if (alive && S && !typing()) render();
    } catch (err) { /* offline, or the workout is gone: every plan reads as a plan */ }
  }

  const PLAN_FIELDS = ['set_type', 'repetitions_min', 'repetitions_max', 'amrap', 'load_min', 'load_max', 'load_percent_1rm'];
  function fromTemplate(slot) {
    if (!template || !slot.planned || !slot.prescribed) return false;
    const w = (template[slot.exercise.toLowerCase()] || [])[slot.planIndex];
    return !!w && PLAN_FIELDS.every((f) => (w[f] ?? null) === (slot.prescribed[f] ?? null));
  }

  function withWaiting(session) {
    const sets = (session.performed_sets || []).slice();
    let ended = session.end_time;
    for (const entry of api.pending()) {
      const m = entry.meta;
      if (!m || m.session !== id) continue;
      if (m.kind === 'log_set') {
        const s = m.set;
        if (sets.some((d) => d.exercise.toLowerCase() === s.exercise.toLowerCase() && d.time === s.time)) continue;
        sets.push({ id: entry.ref, exercise: s.exercise, side: s.side || null, set_type: s.set_type || 'working', repetitions: s.repetitions, load: s.load, duration_ms: s.duration_ms, time: s.time, waiting: true });
      } else if (m.kind === 'update_set') {
        const d = sets.find((x) => x.id === m.target || x.id === api.resolved(m.target));
        if (d) Object.assign(d, entry.body);
      } else if (m.kind === 'delete_set') {
        const i = sets.findIndex((x) => x.id === m.target || x.id === api.resolved(m.target));
        if (i >= 0) sets.splice(i, 1);
      } else if (m.kind === 'finish') {
        ended = entry.body.end_time;
      } else if (m.kind === 'reopen') {
        ended = null;
      }
    }
    return { ...session, performed_sets: sets, end_time: ended };
  }

  // The session's own plan becomes slots, one per set to do (one per side for an exercise
  // done one side at a time); its performed sets fill them in order. A set done beyond
  // the plan is a slot of its own, and so is a set added here and not done yet.
  function model(session) {
    const slots = [], groups = [], byName = {};
    const group = (name, unilateral) => {
      const key = name.toLowerCase();
      if (!byName[key]) { byName[key] = { name, unilateral: !!unilateral, slots: [], working: 0 }; groups.push(byName[key]); }
      return byName[key];
    };
    const add = (g, slot) => { slot.group = g; g.slots.push(slot); slot.index = slots.length; slots.push(slot); };
    const planCount = {};
    (session.prescribed_sets || []).forEach((p) => {
      const g = group(p.exercise, p.unilateral);
      const n = p.set_type === 'warmup' ? 'W' : String(++g.working);
      const key = p.exercise.toLowerCase(), planIndex = planCount[key] = (planCount[key] ?? -1) + 1;
      (p.unilateral ? ['left', 'right'] : [null]).forEach((side) => {
        const load = p.load_max != null ? p.load_max : p.load_min;
        add(g, { exercise: p.exercise, side, setType: p.set_type, label: n + (side ? side[0].toUpperCase() : ''), planned: true, prescribed: p, planIndex,
          planLoad: load, planReps: range(p.repetitions_min, p.repetitions_max) + (p.amrap ? '+' : ''),
          load, reps: p.repetitions_min != null ? p.repetitions_min : p.repetitions_max,
          note: p.notes, restMs: p.rest_ms, done: false, performedId: null, workMs: null, time: null });
      });
    });
    (session.performed_sets || []).forEach((d) => {
      const g = group(d.exercise, d.unilateral || !!d.side);
      let slot = g.slots.find((s) => !s.done && s.side === (d.side || null));
      if (!slot) {
        const n = d.set_type === 'warmup' ? 'W' : String(++g.working);
        slot = { exercise: d.exercise, side: d.side || null, setType: d.set_type, label: n + (d.side ? d.side[0].toUpperCase() : ''), planned: false, planLoad: null, planReps: '', restMs: lastRest(g) };
        add(g, slot);
      }
      Object.assign(slot, { done: true, performedId: d.id, load: d.load, reps: d.repetitions, workMs: d.duration_ms, time: d.time });
    });
    if (!session.end_time) {
      for (const e of load(EXTRA, [])) {
        const g = group(e.exercise, e.unilateral);
        const sides = g.unilateral ? ['left', 'right'] : [null];
        const want = load(EXTRA, []).filter((x) => x.exercise.toLowerCase() === g.name.toLowerCase()).length * sides.length;
        let have = g.slots.filter((s) => !s.planned).length;
        while (have < want) {
          const side = sides[have % sides.length];
          if (side !== 'right') g.working++;
          add(g, newSlot(g, side, String(g.working)));
          have++;
        }
      }
    }
    return { id: session.id, workout: session.workout || 'Training session', start: Date.parse(session.start_time),
      ended: !!session.end_time, end: session.end_time ? Date.parse(session.end_time) : null, slots, groups };
  }

  // Opened: a session in progress shows the set in hand, front and centre.
  function build(session) {
    S = model(session);
    ui.mode = !S.ended && nextOpen(-1) != null ? 'focus' : 'overview';
    settle(null);
    render();
  }

  // A slot's place in the session, the same before and after the session is read again.
  const keyOf = (s) => s.exercise.toLowerCase() + '|' + (s.side || '') + '|' + s.label;
  const findKey = (key) => (key == null ? null : S.slots.find((s) => keyOf(s) === key) || null);

  // The phase, the set in hand and the rest, from the session as it now is. `before` is
  // what the screen showed before the session was read again: the set in hand, its timer
  // and the rest go on where they still can.
  function settle(before) {
    const openSlot = nextOpen(-1);
    const sel = before ? findKey(before.sel) : null;
    const lastDone = S.slots.filter((s) => s.done && s.time).sort((a, b) => Date.parse(a.time) - Date.parse(b.time)).pop();
    if (before && before.phase === 'working' && sel && !sel.done && !S.ended) { // the set under way goes on
      ui.sel = sel.index;
      const last = findKey(before.last);
      ui.last = last ? last.index : null;
      return;
    }
    ui.sel = sel && (!sel.done || before.selDone) ? sel.index : openSlot != null ? openSlot : Math.max(0, S.slots.length - 1);
    ui.paused = null;
    if (S.ended) { ui.phase = 'ended'; ui.mode = 'overview'; release(); return; }
    if (before && before.phase === 'ended') wake();
    if (openSlot == null && S.slots.length) { ui.phase = 'finished'; return; }
    if (!lastDone) { ui.phase = 'ready'; ui.last = null; ui.restStart = 0; return; }
    const at = Date.parse(lastDone.time);
    ui.last = lastDone.index;
    if (before && (before.phase === 'rest' || before.phase === 'ready') && at === ui.restStart) {
      ui.phase = before.phase; // the same rest: its planned length, +30s included, stays
      return;
    }
    ui.phase = 'rest'; ui.restStart = at; ui.restPlan = lastDone.restMs;
    ui.alerted = !ui.restPlan || Date.now() - ui.restStart > ui.restPlan; // no beep for a rest that ended while away
  }

  // ---- Changes made elsewhere: the agent's, or another phone's. ----
  async function poll() {
    if (!alive || !S || S.ended || polling || document.hidden) return;
    polling = true;
    const moves = outboxMoves;
    try {
      const session = await api.get('/api/sessions/' + id);
      const text = JSON.stringify(session);
      if (!alive || text === seen || moves !== outboxMoves) return; // a write crossed it: read again next time
      seen = text;
      save(CACHE + id, session);
      held = session;
      applyHeld();
    } catch (err) {
      if (err.status === 404 && alive) { ui.error = 'This session was deleted elsewhere.'; S.ended = true; ui.phase = 'ended'; ui.mode = 'overview'; release(); render(); }
      /* otherwise offline: the next poll tries again */
    } finally { polling = false; }
  }

  // Not under the person's fingers: never while they type, or just after they touched the
  // screen; tick() tries again.
  function applyHeld() {
    if (!held || !S || typing() || ui.adding || Date.now() - ui.pressedAt < CALM_MS) return;
    const session = held;
    held = null;
    saveNow(); // edits waiting for the pause join the outbox, so the rebuild keeps them
    const old = new Map(S.slots.map((s) => [keyOf(s), s]));
    const selSlot = S.slots[ui.sel], lastSlot = ui.last != null ? S.slots[ui.last] : null;
    const before = { phase: ui.phase, sel: selSlot ? keyOf(selSlot) : null, selDone: !!(selSlot && selSlot.done), last: lastSlot ? keyOf(lastSlot) : null };
    S = model(withWaiting(session));
    const changed = new Set();
    let planned = [...old.keys()].some((k) => !findKey(k)), logged = false;
    for (const s of S.slots) {
      const o = old.get(keyOf(s));
      if (!o) { changed.add(keyOf(s)); if (s.done) logged = true; else planned = true; continue; }
      if (s.done && !o.done) { changed.add(keyOf(s)); logged = true; }
      if (!s.done && o.touched) { // what they typed stays theirs; the rest follows the new plan
        for (const f of Object.keys(o.touched)) s[f] = o[f];
        s.touched = o.touched;
      }
      if (!s.done && (o.planLoad !== s.planLoad || o.planReps !== s.planReps || o.note !== s.note || o.restMs !== s.restMs || o.setType !== s.setType)) { changed.add(keyOf(s)); planned = true; }
    }
    ui.need = null;
    settle(before);
    fill();
    if (planned || logged) {
      ui.updated = Date.now(); ui.flash = changed;
      ui.updateText = planned ? 'Today\'s plan was updated.' : 'A set logged elsewhere was added.';
    }
    render();
    fetchLast(); // an exercise new to the session
  }

  function newSlot(g, side, n) {
    const prev = g.slots.filter((s) => s.side === side).pop();
    return { exercise: g.name, side, setType: 'working', label: n + (side ? side[0].toUpperCase() : ''), planned: false, planLoad: null, planReps: '',
      load: prev ? prev.load : null, reps: prev ? prev.reps : null, restMs: lastRest(g), done: false, performedId: null, workMs: null, time: null };
  }

  function lastRest(g) { const s = g.slots.filter((x) => x.restMs).pop(); return s ? s.restMs : null; }

  function nextOpen(after) {
    if (!S) return null;
    const n = S.slots.length;
    for (let k = 1; k <= n; k++) { const i = (after + k + n) % n; if (!S.slots[i].done) return i; }
    return null;
  }

  // ---- What was done last time, per exercise; it also fills sets with no plan. ----
  async function fetchLast() {
    if (!S) return;
    for (const g of S.groups.slice()) {
      const key = g.name.toLowerCase();
      if (key in lastTime) continue;
      lastTime[key] = load(LAST + key, null);
      try {
        const h = await api.get('/api/history?exercise=' + encodeURIComponent(g.name) + '&sessions=3');
        const prev = h.sessions.find((x) => x.id !== sid);
        const sets = prev ? prev.sets.filter((x) => x.load != null || x.repetitions != null) : [];
        lastTime[key] = sets.length ? { date: prev.start_time, sets: sets.map((x) => ({ load: x.load, reps: x.repetitions, side: x.side || null, warmup: x.set_type === 'warmup' })) } : null;
        save(LAST + key, lastTime[key]);
        asked.add(key);
      } catch (err) { /* offline, or never done: what was kept, if anything */ }
    }
    if (!alive || !S) return;
    if (!fill()) render();
  }

  // Sets with no plan start from last time's numbers. Whether the person is typing.
  function fill() {
    const busy = typing();
    for (const s of S.slots) {
      if (s.done || (busy && s.index === ui.sel)) continue; // not under the person's fingers
      const l = lastFor(s);
      if (!l) continue;
      if (s.load == null && s.planLoad == null && l.load != null) s.load = l.load;
      if (s.reps == null && l.reps != null) s.reps = l.reps;
    }
    return busy;
  }

  function typing() { const a = document.activeElement; return !!(a && a.tagName === 'INPUT' && root.contains(a)); }

  // The set in the same place last time: same side, warm-up or not, nth of its kind.
  function lastFor(slot) {
    const l = lastTime[slot.exercise.toLowerCase()];
    if (!l) return null;
    const warm = slot.setType === 'warmup';
    const pool = l.sets.filter((x) => x.side === slot.side && x.warmup === warm);
    const k = slot.group.slots.filter((x) => x.side === slot.side && (x.setType === 'warmup') === warm).indexOf(slot);
    return pool.length ? pool[Math.min(Math.max(k, 0), pool.length - 1)] : null;
  }

  // ---- What the person does. Every write goes through the outbox. ----
  function start() { ui.paused = { phase: ui.phase, restStart: ui.restStart }; ui.phase = 'working'; ui.workStart = Date.now(); ui.restStart = 0; render(); }
  function stopTiming() { const p = ui.paused || { phase: 'ready', restStart: 0 }; ui.phase = p.phase; ui.restStart = p.restStart; ui.paused = null; render(); }

  function logSet(slot, timed) {
    const now = Date.now();
    if (now - ui.loggedAt < 700) return; // a double tap logs one set, not two
    if (timed && now - ui.workStart < 1000) return; // nor does a double tap on Start end the set it began
    if (!timed && slot.reps == null) { ui.need = slot.index; render(); return; }
    ui.loggedAt = now;
    const args = { exercise: slot.exercise, time: new Date(now).toISOString() };
    if (slot.setType) args.set_type = slot.setType;
    if (slot.side) args.side = slot.side;
    if (slot.reps != null) args.repetitions = slot.reps;
    if (slot.load != null) args.load = slot.load;
    if (timed) args.duration_ms = now - ui.workStart;
    const ref = api.newRef();
    Object.assign(slot, { done: true, performedId: ref, workMs: timed ? args.duration_ms : null, time: args.time });
    api.queue('POST', '/api/sessions/' + id + '/sets', args, { ref, find: { session: id, exercise: slot.exercise, time: args.time },
      meta: { session: id, kind: 'log_set', set: args } });
    copyChange((sets) => sets.concat({ id: ref, exercise: args.exercise, side: args.side || null, set_type: args.set_type || 'working', repetitions: args.repetitions, load: args.load, duration_ms: args.duration_ms, time: args.time }));
    const next = nextOpen(slot.index);
    ui.last = slot.index; ui.need = null;
    if (next != null) ui.sel = next;
    ui.phase = next == null ? 'finished' : 'rest';
    ui.restStart = now; ui.restPlan = slot.restMs; ui.alerted = false; ui.mode = 'focus';
    if (document.activeElement) document.activeElement.blur(); // the keyboard goes with the set
    render();
  }

  // The phone's copy of the session follows what is logged here and undone, so it is
  // right when read back with no signal (Today's count, a reload).
  function copyChange(change) {
    const copy = load(CACHE + id, null);
    if (copy) { copy.performed_sets = change(copy.performed_sets || []); save(CACHE + id, copy); }
  }

  function setPath(slot) { const real = api.resolved(slot.performedId); return '/api/sets/' + (real != null ? real : slot.performedId); }

  // A set's load or reps. One already logged is saved after a pause in the changes.
  function change(slot, field, value) {
    slot[field] = value;
    slot.touched = { ...slot.touched, [field]: true }; // the person's own value, kept over a new plan
    if (field === 'reps' && value != null && ui.need === slot.index) ui.need = null;
    if (!slot.performedId) return;
    const pending = () => {
      saveTimers.delete(slot);
      api.queuePatch(setPath(slot), { load: slot.load, repetitions: slot.reps }, { session: id, kind: 'update_set', target: slot.performedId });
    };
    if (saveTimers.has(slot)) clearTimeout(saveTimers.get(slot).timer);
    saveTimers.set(slot, { timer: setTimeout(pending, 600), save: pending });
  }

  // 1 kg steps for light weights, 2.5 kg for the rest; reps one at a time.
  function stepOf(slot, field) { return field === 'reps' ? 1 : (slot.load != null && Math.abs(slot.load) < 20 ? 1 : 2.5); }

  function step(slot, field, sign) {
    const cur = slot[field] == null ? 0 : slot[field];
    let value = Math.round((cur + sign * stepOf(slot, field)) * 100) / 100;
    if (field === 'reps') value = Math.max(0, value);
    change(slot, field, value);
    render();
  }

  // A logged set goes back to being open. The rest after it goes too.
  function undo(slot) {
    if (!slot.performedId) return;
    if (saveTimers.has(slot)) { clearTimeout(saveTimers.get(slot).timer); saveTimers.delete(slot); }
    api.queue('DELETE', setPath(slot), undefined, { meta: { session: id, kind: 'delete_set', target: slot.performedId } });
    const gone = slot.performedId, real = api.resolved(gone);
    copyChange((sets) => sets.filter((d) => d.id !== gone && d.id !== real));
    Object.assign(slot, { done: false, performedId: null, workMs: null, time: null });
    if (ui.last === slot.index) { ui.last = null; ui.restStart = 0; }
    ui.sel = slot.index;
    if (!S.ended && ui.phase !== 'working') ui.phase = ui.restStart ? 'rest' : 'ready';
    render();
  }

  // A set added here by mistake, not done: it goes, with its other side.
  function remove(slot) {
    if (slot.planned || slot.done) return;
    const g = slot.group, lastSlot = ui.last != null ? S.slots[ui.last] : null;
    const gone = g.slots.filter((s) => !s.done && !s.planned && s.label.replace(/[LR]$/, '') === slot.label.replace(/[LR]$/, ''));
    g.slots = g.slots.filter((s) => !gone.includes(s));
    S.slots = S.slots.filter((s) => !gone.includes(s));
    S.slots.forEach((s, i) => { s.index = i; });
    if (String(g.working) === slot.label.replace(/[LR]$/, '')) g.working--;
    if (!g.slots.length) S.groups.splice(S.groups.indexOf(g), 1);
    const extras = load(EXTRA, []);
    for (let i = extras.length - 1; i >= 0; i--) if (extras[i].exercise.toLowerCase() === g.name.toLowerCase()) { extras.splice(i, 1); break; }
    save(EXTRA, extras);
    ui.last = lastSlot ? lastSlot.index : null;
    const open = nextOpen(-1);
    ui.sel = open != null ? open : Math.max(0, S.slots.length - 1);
    if (open == null && S.slots.length && ui.phase !== 'working') ui.phase = 'finished';
    render();
  }

  // Edits still waiting for the pause after typing are queued now: before the session
  // ends, so what the agent reads then is final, and before the screen closes.
  function saveNow() { saveTimers.forEach((t) => { clearTimeout(t.timer); t.save(); }); }

  function finish() {
    saveNow();
    const now = new Date();
    api.queue('PATCH', '/api/sessions/' + id, { end_time: now.toISOString(), end_offset: offset(now) }, { meta: { session: id, kind: 'finish' } });
    S.ended = true; S.end = now.getTime(); ui.phase = 'ended'; ui.mode = 'overview';
    release();
    render();
  }

  function reopen() {
    api.queue('PATCH', '/api/sessions/' + id, { end_time: null, end_offset: null }, { meta: { session: id, kind: 'reopen' } });
    S.ended = false; S.end = null;
    ui.phase = nextOpen(-1) == null ? 'finished' : 'ready';
    wake();
    render();
  }

  // Nothing done yet: the session goes, rather than ending empty.
  function discard() {
    api.queue('DELETE', '/api/sessions/' + id, undefined, { meta: { session: sid, kind: 'discard' } });
    try { localStorage.removeItem(CACHE + id); localStorage.removeItem(EXTRA); } catch (e) { /* ignore */ }
    S.ended = true; release();
    location.hash = '#/';
  }

  function remember(g, count) {
    const extras = load(EXTRA, []);
    for (let i = 0; i < count; i++) extras.push({ exercise: g.name, unilateral: g.unilateral });
    save(EXTRA, extras);
  }

  // A set beyond the plan: another of the exercise's sets, both sides if it has them.
  function addSet(g, keep) {
    const n = String(++g.working);
    const sides = g.slots.some((s) => s.side) ? ['left', 'right'] : [null];
    let first = null;
    for (const side of sides) {
      const slot = newSlot(g, side, n);
      slot.group = g; slot.index = S.slots.length; g.slots.push(slot); S.slots.push(slot);
      if (first == null) first = slot.index;
    }
    remember(g, 1);
    if (ui.phase === 'finished') ui.phase = 'ready';
    if (ui.phase !== 'working' && (!keep || S.slots[ui.sel].done)) ui.sel = first;
    render();
  }

  function addExercise(name) {
    name = name.trim();
    if (!name) return;
    const known = (exercises || []).find((e) => e.name.toLowerCase() === name.toLowerCase());
    let g = S.groups.find((x) => x.name.toLowerCase() === name.toLowerCase());
    if (!g) { g = { name: known ? known.name : name, unilateral: !!(known && known.unilateral), slots: [], working: 0 }; S.groups.push(g); }
    ui.adding = false;
    addSet(g, true);
    const cards = root.querySelectorAll('.list section.card');
    if (cards.length) cards[S.groups.indexOf(g)].scrollIntoView({ block: 'nearest' });
    fetchLast();
  }

  // ---- Drawing. Actions render; the clock only updates the [data-tick] parts. ----
  const resting = () => !!(S && !S.ended && ui.restStart && ui.last != null && (ui.phase === 'rest' || ui.phase === 'ready'));
  const slotName = (s) => (s.label === 'W' ? 'warm-up' : 'set ' + s.label);
  const doneCount = () => S.slots.filter((x) => x.done).length;

  function planLine(s) {
    const l = lastFor(s);
    const history = l ? 'Last ' + setWords(l.load, l.reps) : asked.has(s.exercise.toLowerCase()) ? 'No comparable history' : '';
    const plan = s.planReps || s.planLoad != null ? (fromTemplate(s) ? 'Template ' : 'Plan ') + setWords(s.planLoad, s.planReps || null) : '';
    return [plan, history].filter(Boolean).join(' · ');
  }

  const chipText = (s) => (s.load == null && s.reps == null && s.workMs ? clock(s.workMs) : setLabel(s.load, s.reps));
  function chipLabel(s) {
    const waiting = s.done && typeof s.performedId === 'string' && api.resolved(s.performedId) == null;
    return s.exercise + ' ' + slotName(s) + ', ' + (s.done ? (waiting ? 'waiting to send' : 'done') : S.ended ? 'not done' : 'to do') + ', ' + setWords(s.load, s.reps);
  }

  function chipsView() {
    return S.groups.map((g, gi) => {
      const selected = S.slots[ui.sel] && S.slots[ui.sel].group === g;
      const working = g.slots.filter((s) => s.setType !== 'warmup' && s.restMs)[0] || g.slots[0];
      return '<section class="card' + (selected ? ' sel' : '') + '"><div class="card-head"><h2>' + esc(g.name) + '</h2><span class="sub">' +
        (working && working.restMs ? 'rest ' + clock(working.restMs) : '') + '</span></div><div class="chips">' +
        g.slots.map((s) => {
          const waiting = s.done && typeof s.performedId === 'string' && api.resolved(s.performedId) == null;
          const live = s.index === ui.sel && ui.phase === 'working';
          const cls = 'chip' + (s.done ? (waiting ? ' waiting' : ' done') : (S.ended ? ' skipped' : '')) + (s.index === ui.sel ? ' sel' : '') + (live ? ' live' : '') + (flashing(s) ? ' changed' : '');
          return '<button type="button" class="' + cls + '" data-act="pick" data-slot="' + s.index + '" aria-pressed="' + (s.index === ui.sel) + '" aria-label="' + esc(chipLabel(s)) +
            '"><b class="num">' + chipText(s) + '</b><span class="num">' + s.label + (s.workMs ? ' · ' + clock(s.workMs) : '') + '</span></button>';
        }).join('') + (S.ended ? '' : '<button type="button" class="chip add" data-act="add-set" data-group="' + gi + '" aria-label="Another set of ' + esc(g.name) + '">+</button>') +
        '</div></section>';
    }).join('');
  }

  function footView() {
    if (S.ended) return '';
    if (ui.adding) {
      const options = (exercises || []).map((e) => '<option value="' + esc(e.name) + '">').join('');
      return '<form class="add-exercise" data-form="exercise"><input class="input grow" name="name" list="ex-names" placeholder="Exercise" autocomplete="off" required aria-label="Exercise">' +
        '<datalist id="ex-names">' + options + '</datalist><button class="btn strong" type="submit">Add</button><button class="btn" type="button" data-act="not-adding">Cancel</button></form>';
    }
    return '<div class="row list-foot"><button type="button" class="btn" data-act="adding">+ Exercise</button><span class="grow"></span>' +
      (doneCount() ? (ui.phase === 'finished' ? '' : '<button type="button" class="btn" data-act="finish">Finish early</button>')
        : '<button type="button" class="link danger-link" data-act="discard">Discard session</button>') + '</div>';
  }

  function endedView() {
    const done = doneCount();
    return '<section class="card summary-card"><div class="card-head"><h2>Session finished</h2><span class="sub num">' + (S.end ? duration(S.end - S.start) : '') + '</span></div>' +
      '<span class="muted">' + done + ' of ' + S.slots.length + ' sets done</span><div class="row"><a class="btn strong" href="#/history/' + id + '">See it in History</a>' +
      '<button type="button" class="btn" data-act="reopen">Reopen</button></div></section>';
  }

  function stepper(slot, field, unit) {
    const value = slot[field] == null ? '' : slot[field];
    const name = field === 'load' ? 'load' : 'reps';
    const need = field === 'reps' && ui.need === slot.index;
    return '<div class="stepper' + (need ? ' need' : '') + '"><button type="button" data-act="step" data-field="' + field + '" data-d="-1" aria-label="Less ' + name + '">−</button>' +
      '<label><input class="num" inputmode="decimal" data-field="' + field + '" value="' + value + '" aria-label="' + name + '"' + (need ? ' aria-invalid="true"' : '') + '><small>' + unit + '</small></label>' +
      '<button type="button" data-act="step" data-field="' + field + '" data-d="1" aria-label="More ' + name + '">+</button></div>';
  }

  function headView(right) {
    return '<header class="session-head">' + right + '<button type="button" class="waiting-chip hidden" data-tick="waiting" data-act="flush" aria-label="Changes waiting to send; tap to retry"></button>' +
      '<span class="num muted count">' + doneCount() + '/' + S.slots.length + '</span>';
  }

  function panelView(s) {
    if (!s || (S.ended && !s.done)) return '';
    let clockHtml = '';
    if (ui.phase === 'working') clockHtml = '<div class="panel-clock"><span class="cap">Working</span><span class="num" data-tick="work"></span></div>';
    else if (resting()) clockHtml = '<div class="panel-clock"><span class="cap" data-tick="restlabel" aria-live="assertive">Rest</span><span class="num" data-tick="rest"></span></div>';
    const line = planLine(s);
    let actions;
    if (ui.phase === 'working') actions = '<button type="button" class="plain" data-act="stop">Cancel</button><button type="button" class="mid strong-bg grow" data-act="end">End set</button>';
    else if (ui.phase === 'finished' && !S.ended) actions = (s.done ? '<button type="button" class="plain" data-act="undo">Undo log</button>' : '') + '<button type="button" class="mid strong-bg grow" data-act="finish">Finish session</button>';
    else if (s.done) actions = '<span class="sub grow">Logged · changes save as you edit</span>' + (S.ended ? '' : '<button type="button" class="plain" data-act="undo">Undo log</button>');
    else actions = '<button type="button" class="plain" data-act="log">Log</button><button type="button" class="mid accent-bg grow" data-act="start">Start</button>';
    return '<div class="panel"><div class="panel-head"><div class="grow" style="min-width:0"><b>' + esc(s.exercise) + '</b> <span class="muted">· ' + slotName(s) + '</span>' +
      (line ? '<div class="sub num">' + esc(line) + '</div>' : '') + (s.note ? '<div class="sub">' + esc(s.note) + '</div>' : '') + justLogged() +
      (!s.planned && !s.done && !S.ended ? '<button type="button" class="link small-link" data-act="remove">Remove this set</button>' : '') + '</div>' + clockHtml + '</div>' +
      (ui.need === s.index ? '<div class="need-note" role="alert">Enter the reps first.</div>' : '') +
      '<div class="row">' + stepper(s, 'load', 'kg') + stepper(s, 'reps', 'reps') + '</div>' +
      '<div class="row">' + actions + '</div></div>';
  }

  // What the last tap logged, so a log never goes unseen.
  function justLogged() {
    const l = ui.last != null ? S.slots[ui.last] : null;
    if (!l || !l.done || Date.now() - ui.loggedAt > 60000) return '';
    return '<div class="sub logged-note num">✓ Logged ' + esc(l.exercise) + ' ' + slotName(l) + ': ' + esc(setWords(l.load, l.reps)) + '</div>';
  }

  function overviewView() {
    const s = S.slots[ui.sel];
    return '<div class="view">' + headView('<a class="back" href="#/" aria-label="Back to Today">' + icons.back + '</a>' +
      '<div class="grow" style="min-width:0"><h1 class="ellipsis">' + esc(S.workout) + '</h1><span class="sub num" data-tick="elapsed"></span></div>') +
      (!S.ended && S.slots.length ? '<button type="button" class="btn" data-act="focus">Focus</button>' : '') + '</header>' +
      errorView() + '<div class="list">' + (S.ended ? endedView() : '') + (S.slots.length ? chipsView() : '<div class="empty">No sets planned. Add an exercise to start.</div>') + footView() + '</div>' +
      panelView(s) + '</div>';
  }

  function focusView() {
    const s = S.slots[ui.sel], done = doneCount();
    const head = headView('<button type="button" class="btn" data-act="overview" style="padding:0 12px 0 6px">' + icons.back.replace('<svg', '<svg width="18" height="18"') + 'Overview</button><span class="grow"></span>' +
      '<span class="num muted" data-tick="elapsed"></span><span class="muted">·</span>') + '</header>' +
      '<div class="bar"><div style="width:' + (100 * done / Math.max(1, S.slots.length)) + '%"></div></div>' + errorView();
    const setText = (s.label === 'W' ? 'Warm-up' : 'Set ' + s.label) + ' · ' + (s.group.slots.indexOf(s) + 1) + ' of ' + s.group.slots.length;
    const stage = (body, actions, center) => '<div class="view">' + head + '<main class="stage"><div class="stage-body' + (center ? ' center' : '') + '">' + body + '</div><div class="actions">' + actions + '</div></main></div>';
    const line = planLine(s);
    // The set in hand: what it is, and its load and reps, open to change.
    const current = '<div class="title' + (flashing(s) ? ' changed' : '') + '"><span class="muted" style="font-size:13px">' + setText + '</span><h1>' + esc(s.exercise) + '</h1>' +
      (line ? '<span class="muted num" style="font-size:14px">' + esc(line) + '</span>' : '') +
      (s.note ? '<span class="muted" style="font-size:14px">' + esc(s.note) + '</span>' : '') +
      (ui.phase !== 'working' && resting() ? '<span class="num rest-line"><span data-tick="restlabel">Rest</span> <span data-tick="rest"></span></span>' : '') + '</div>' +
      (ui.need === s.index ? '<div class="need-note" role="alert">Enter the reps first.</div>' : '') +
      '<div class="pair">' + tile(s, 'load', 'kg') + tile(s, 'reps', 'reps') + '</div>';
    if (ui.phase === 'working') {
      return stage(current + '<div class="working"><span class="cap">Working</span><span class="clock num" data-tick="work" role="timer"></span></div>',
        '<button type="button" class="plain big-h" data-act="stop">Cancel</button><button type="button" class="big strong-bg" data-act="end">End set</button>', true);
    }
    if (ui.phase === 'rest' && resting()) {
      const last = S.slots[ui.last];
      return stage('<div class="ring"><svg viewBox="0 0 240 240" aria-hidden="true">' +
        '<circle cx="120" cy="120" r="110" fill="none" stroke="var(--line)" stroke-width="8"></circle>' +
        '<circle data-tick="ring" cx="120" cy="120" r="110" fill="none" stroke="var(--accent)" stroke-width="8" stroke-linecap="round" stroke-dasharray="691.15" stroke-dashoffset="0" transform="rotate(-90 120 120)"></circle></svg>' +
        '<div class="ring-in"><span class="cap" data-tick="restlabel" aria-live="assertive">Rest</span><span class="clock num" data-tick="rest" role="timer"></span><span class="muted num" style="font-size:13px">' +
        (ui.restPlan ? 'of ' + clock(ui.restPlan) : 'no rest planned') + '</span></div></div>' +
        (last ? '<button type="button" class="logged" data-act="edit-last"><span class="grow num">✓ ' + esc(last.exercise) + ' ' + slotName(last) + ' · ' + esc(setWords(last.load, last.reps)) +
          (last.workMs ? ' · ' + clock(last.workMs) : '') + '</span><span class="link">Edit</span></button>' : '') +
        '<div class="panel-head" style="font-size:14px;width:100%"><span><span class="muted">Next ·</span> ' + esc(s.exercise) + ' ' + slotName(s) + '</span><span class="muted num">' + esc(setWords(s.load, s.reps)) + '</span></div>',
        (ui.restPlan ? '<button type="button" class="plain big-h" data-act="more">+30s</button>' : '') + '<button type="button" class="big accent-bg" data-act="next">Next set</button>', true);
    }
    if (ui.phase === 'finished' || ui.phase === 'ended') {
      let work = 0; S.slots.forEach((x) => { work += x.workMs || 0; });
      return stage('<h1 style="margin:0;font-size:28px;font-weight:600">' + (ui.phase === 'ended' ? 'Session finished' : 'All sets done') + '</h1><span class="muted num">' +
        done + ' sets' + (work ? ' · ' + clock(work) + ' working' : '') + '</span>',
        (ui.phase === 'finished' ? '<button type="button" class="plain big-h" data-act="overview">Overview</button><button type="button" class="big strong-bg" data-act="finish">Finish session</button>'
          : '<button type="button" class="big strong-bg" data-act="overview">Overview</button>'), true);
    }
    const upcoming = S.slots.filter((x) => !x.done && x.index !== s.index).slice(0, 3);
    return stage(current +
      (upcoming.length ? '<div class="next"><span class="cap" style="padding-bottom:6px">Next</span>' + upcoming.map((u) =>
        '<div><span>' + esc(u.exercise) + ' <span class="muted">· ' + u.label + '</span></span><span class="muted num">' + esc(setWords(u.load, u.reps)) + '</span></div>').join('') + '</div>' : ''),
      '<button type="button" class="plain big-h" data-act="log">Log</button><button type="button" class="big accent-bg" data-act="start">Start</button>', false);
  }

  function tile(s, field, cap) {
    const value = s[field] == null ? '' : s[field];
    const need = field === 'reps' && ui.need === s.index;
    return '<div class="tile' + (need ? ' need' : '') + '"><span class="cap">' + cap + '</span>' +
      '<input class="num" inputmode="decimal" data-field="' + field + '" value="' + value + '" aria-label="' + cap + '"' + (need ? ' aria-invalid="true"' : '') + '>' +
      '<div class="tile-row"><button type="button" data-act="step" data-field="' + field + '" data-d="-1" aria-label="Less ' + cap + '">−</button>' +
      '<button type="button" data-act="step" data-field="' + field + '" data-d="1" aria-label="More ' + cap + '">+</button></div></div>';
  }

  function errorView() {
    const msg = ui.error || api.status().error;
    return (msg ? '<div class="notice" role="alert" style="margin:0 16px 8px"><span>' + esc(msg) + '</span><button type="button" data-act="dismiss">Dismiss</button></div>' : '') +
      '<div class="notice update' + (Date.now() - ui.updated < FLASH_MS * 2 ? '' : ' hidden') + '" role="status" data-tick="update" style="margin:0 16px 8px"><span>' + esc(ui.updateText || '') + '</span></div>';
  }

  const flashing = (s) => Date.now() - ui.updated < FLASH_MS && ui.flash.has(keyOf(s));

  function render() {
    if (!S || !alive) return;
    const focused = document.activeElement && document.activeElement.closest && document.activeElement.closest('form[data-form]');
    if (focused) return; // typing an exercise's name: do not redraw under the keyboard
    root.innerHTML = '<div class="page full">' + (ui.mode === 'focus' && S.slots.length ? focusView() : overviewView()) + '</div>';
    if (ui.adding) { const input = root.querySelector('form[data-form] input'); if (input) input.focus(); }
    tick();
  }

  function tick() {
    if (!S) return;
    const now = Date.now(), upTo = S.end || now;
    const restGone = now - ui.restStart, left = ui.restPlan ? ui.restPlan - restGone : null, over = left != null && left < 0;
    if (resting() && over && !ui.alerted) { ui.alerted = true; beep(); }
    if (held) applyHeld();
    const waiting = api.status().waiting;
    root.querySelectorAll('[data-tick]').forEach((el) => {
      switch (el.getAttribute('data-tick')) {
        case 'elapsed': el.textContent = S.ended ? 'Finished' : clock(upTo - S.start) + ' so far'; break;
        case 'clock': el.textContent = clock(upTo - S.start); break;
        case 'work': el.textContent = clock(now - ui.workStart); break;
        case 'rest': el.textContent = stopwatch(restGone); el.style.color = over ? 'var(--over)' : ''; break;
        case 'restlabel': el.textContent = over ? 'Rest over' : 'Rest'; el.style.color = over ? 'var(--over)' : ''; break;
        case 'waiting': el.textContent = waiting ? waiting + ' to send' : ''; el.classList.toggle('hidden', !waiting); break;
        case 'update': el.classList.toggle('hidden', now - ui.updated >= FLASH_MS * 2); break;
        case 'ring':
          el.setAttribute('stroke-dashoffset', left == null || over ? '0' : (691.15 * left / ui.restPlan).toFixed(1)); // fills as the rest goes on
          el.setAttribute('stroke', over ? 'var(--over)' : 'var(--accent)'); break;
      }
    });
  }

  // ---- The screen stays on during a session. ----
  async function wake() {
    if (!S || S.ended || !('wakeLock' in navigator) || document.hidden) return;
    try { lock = await navigator.wakeLock.request('screen'); } catch (e) { lock = null; }
  }
  function release() { if (lock) { lock.release().catch(() => {}); lock = null; } }
  const onVisible = () => { if (!document.hidden) { wake(); poll(); } };
  const onPress = () => { ui.pressedAt = Date.now(); };

  function onClick(event) {
    unlockAudio();
    const el = event.target.closest('[data-act]');
    if (!el || !S) return;
    const act = el.getAttribute('data-act');
    if (act === 'pick') { if (ui.phase !== 'working') { ui.sel = Number(el.getAttribute('data-slot')); ui.need = null; render(); } }
    else if (act === 'step') { const s = S.slots[ui.sel]; if (s) step(s, el.getAttribute('data-field'), Number(el.getAttribute('data-d'))); }
    else if (act === 'start') start();
    else if (act === 'stop') stopTiming();
    else if (act === 'flush') api.flush();
    else if (act === 'end') logSet(S.slots[ui.sel], true);
    else if (act === 'log') logSet(S.slots[ui.sel], false);
    else if (act === 'undo') { if (armed(el, 'Tap to undo')) undo(S.slots[ui.sel]); }
    else if (act === 'remove') { if (armed(el, 'Tap to remove')) remove(S.slots[ui.sel]); }
    else if (act === 'more') { ui.restPlan += 30000; ui.alerted = false; tick(); }
    else if (act === 'next') { ui.phase = 'ready'; render(); }
    else if (act === 'finish') { if (nextOpen(-1) == null || armed(el, 'Tap again to finish')) finish(); }
    else if (act === 'reopen') reopen();
    else if (act === 'discard') { if (armed(el, 'Tap again to discard')) discard(); }
    else if (act === 'focus') {
      // Focus is on a set still to do, not a logged one picked in the overview.
      const open = nextOpen(ui.last != null ? ui.last : -1);
      if (ui.phase !== 'working' && S.slots[ui.sel].done && open != null) ui.sel = open;
      ui.mode = 'focus'; render();
    }
    else if (act === 'edit-last') { ui.sel = ui.last; ui.mode = 'overview'; render(); }
    else if (act === 'overview') { ui.mode = 'overview'; render(); }
    else if (act === 'dismiss') { ui.error = null; api.clearError(); render(); }
    else if (act === 'add-set') addSet(S.groups[Number(el.getAttribute('data-group'))]);
    else if (act === 'adding') {
      ui.adding = true; render();
      if (!exercises) api.get('/api/exercises').then((r) => { exercises = r.exercises; const dl = root.querySelector('#ex-names'); if (dl) dl.innerHTML = exercises.map((e) => '<option value="' + esc(e.name) + '">').join(''); }, () => { exercises = []; });
    } else if (act === 'not-adding') { ui.adding = false; document.activeElement && document.activeElement.blur(); render(); }
  }
  function onSubmit(event) {
    const form = event.target.closest('form[data-form="exercise"]');
    if (!form) return;
    event.preventDefault();
    const name = form.elements.name.value;
    document.activeElement && document.activeElement.blur();
    addExercise(name);
  }
  const typed = (el) => {
    const raw = el.value.trim().replace('−', '-').replace(',', '.');
    return raw === '' ? null : Number(raw);
  };
  // Typing counts at once, so End set saves what is on the screen. Nothing is redrawn: a
  // redraw here would take the field, or the button about to be tapped, from under the
  // person's finger.
  function onInput(event) {
    const el = event.target;
    if (!el.matches('input[data-field]') || !S) return;
    const s = S.slots[ui.sel], value = typed(el);
    if (!s || (value != null && !isFinite(value))) return;
    const needed = ui.need === s.index;
    change(s, el.getAttribute('data-field'), value);
    if (needed && ui.need == null) {
      root.querySelectorAll('.need').forEach((x) => x.classList.remove('need'));
      root.querySelectorAll('.need-note').forEach((x) => x.remove());
      el.removeAttribute('aria-invalid');
    }
    const chip = root.querySelector('.chip[data-slot="' + s.index + '"]');
    if (chip) { chip.querySelector('b').textContent = chipText(s); chip.setAttribute('aria-label', chipLabel(s)); }
  }
  // Leaving a field: what could not be read gives way to the value kept.
  function onChange(event) {
    const el = event.target;
    if (!el.matches('input[data-field]') || !S) return;
    const s = S.slots[ui.sel], value = typed(el);
    if (s && value != null && !isFinite(value)) el.value = s[el.getAttribute('data-field')] ?? '';
  }

  root.addEventListener('pointerdown', onPress);
  root.addEventListener('click', onClick);
  root.addEventListener('submit', onSubmit);
  root.addEventListener('input', onInput);
  root.addEventListener('change', onChange);
  document.addEventListener('visibilitychange', onVisible);
  // Redraw when a set has been sent (its chip stops waiting), unless that would take a
  // field from under the person's fingers.
  const stopListening = api.onChange(() => {
    outboxMoves++;
    const active = document.activeElement;
    if (ui.mode === 'overview' && !(active && root.contains(active) && active.tagName === 'INPUT')) render();
  });
  const timerId = setInterval(tick, 250);
  const pollId = setInterval(poll, POLL_MS);
  root.innerHTML = '<div class="page full"><div class="loading">Loading the session…</div></div>';
  open();

  return function close() {
    alive = false;
    clearInterval(timerId);
    clearInterval(pollId);
    saveNow();
    root.removeEventListener('pointerdown', onPress);
    root.removeEventListener('click', onClick);
    root.removeEventListener('submit', onSubmit);
    root.removeEventListener('input', onInput);
    root.removeEventListener('change', onChange);
    document.removeEventListener('visibilitychange', onVisible);
    stopListening();
    release();
  };
}
