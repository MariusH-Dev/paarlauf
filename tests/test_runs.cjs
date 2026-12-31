const { test } = require('node:test')
const assert = require('node:assert/strict')
const { measure, phase, resumeSlots, eventText, interruptions } = require('../paarlauf/web/runs.js')
const queue = [
  { id: 'one', round: 1, state: 'done' },
  { id: 'two', round: 2, state: 'running' },
  { id: 'three', round: 3, state: 'pending' },
]
const series = { id: 'm', state: 'running', queue, contenders: [{}, {}], repeats: 3, remaining: 1 }
const job = { id: 'm', active: 'two', state: 'running', series: true }
const study = (id, attempts) => ({
  source: 'live',
  report: { study_id: id },
  plan: { slots: [{ id: 'A1' }, { id: 'B1' }] },
  attempts,
})
const first = study('one', [
  { slot_id: 'A1', status: 'completed', accepted: false },
  { slot_id: 'B1', status: 'completed', accepted: true },
])
const second = study('two', [
  { slot_id: 'A1', status: 'timeout' },
  { slot_id: 'B1', status: null, evaluation: { stages: ['implement', 'review'] } },
])

test('count terminal slots once and distinguish rejections from interruptions', () => {
  const results = measure(job, series, [first, second])
  assert.equal(results.total, 6)
  assert.equal(results.closed, 3)
  assert.equal(results.disruptions, 1)
  assert.equal(results.rejected, 1)
  assert.equal(results.accepted, 1)
  assert.equal(results.round, 2)
  assert.equal(results.active.slot_id, 'B1')
  assert.equal(phase(job, results.active), 'Test-Review')
  assert.deepEqual(measure(job, series, [first, second, { ...first, source: 'store' }]), results)
})

test('incomplete evidence is never inferred from a finished queue row', () => {
  const results = measure(job, series, [second])
  assert.equal(results.closed, 1)
  assert.equal(results.missing, 1)
  assert.equal(measure({ id: 'one', state: 'done' }, null, [first]).closed, 2)
  assert.equal(measure({ id: 'one', state: 'running' }, null, []).total, null)
})

test('timestamps, real phase transitions and terminal text stay separate from call internals', () => {
  const e = (message, at = 0) => ({ source: 'PL', message, at, raw: 'never' })
  const events = [e('Lösung anfordern'), e('Korrektur anfordern', 2), e('text_delta · 33 Zeichen', 2.4)]
  assert.equal(phase({ ...job, events }), 'Korrektur')
  assert.equal(phase({ ...job, events: [...events, e('Docker-Isolation prüfen')] }), 'Vorbereitung')
  assert.equal(phase({ ...job, events: [e('A1 · Verdeckte Akzeptanztests')] }), 'Akzeptanztests')
  assert.equal(phase({ ...job, events: [e('A1 · Sichtbare Tests')] }), 'Sichtbare Tests')
  const text = eventText(events)
  assert.match(text, /2,4 s/)
  assert.doesNotMatch(text, /never/)
})

test('manual resumptions are counted only from untouched queue rows', () => {
  assert.equal(resumeSlots(series), 0)
  assert.equal(resumeSlots({ ...series, state: 'paused' }), 2)
  assert.equal(resumeSlots({ ...series, state: 'paused', night: true }), 0)
  assert.equal(resumeSlots({ ...series, state: 'interrupted', budget_blocked: true }), 0)
  assert.equal(resumeSlots({ ...series, state: 'failed', remaining: 0, queue: queue.slice(0, 2) }), 0)
})

test('unfinished stand-alone runs remain inspectable after restart without duplicating series', () => {
  const standalone = study('old', [{ slot_id: 'A1', status: null }])
  assert.deepEqual(interruptions([first, second, standalone], [series], job), [standalone])
  assert.deepEqual(interruptions([standalone], [series], { id: 'old', state: 'running' }), [])
  assert.deepEqual(interruptions([first], [], null), [])
})

test('latest attempt wins independent of journal order and old provider labels cannot set a phase', () => {
  const next = study('two', [
    { slot_id: 'A1', attempt_no: 2, status: 'completed', accepted: true },
    { slot_id: 'A1', attempt_no: 1, status: 'timeout' },
    { slot_id: 'B1', attempt_no: 1, status: null },
  ])
  const r = measure(job, series, [first, next])
  assert.equal(r.closed, 3)
  assert.equal(r.disruptions, 0)
  assert.equal(r.accepted, 2)
  assert.equal(
    phase({ ...job, events: [{ source: 'Pi', message: 'Korrektur anfordern' }] }, r.active),
    'Bearbeitung'
  )
})

const vm = require('node:vm')
const { readFileSync } = require('node:fs')

// The existing monitor uses a recursive timeout. Drive its ticks explicitly with synthetic responses.
function monitor(request) {
  const calls = [],
    routes = [],
    nodes = new Map()
  const lifecycle = new EventTarget()
  const $ = (selector) => {
    if (!nodes.has(selector)) nodes.set(selector, { hidden: true, dataset: {}, setAttribute() {} })
    return nodes.get(selector)
  }
  const context = vm.createContext({
    $,
    items: [],
    refresh: async () => {},
    setTimeout() {},
    clearTimeout() {},
    api: async (path, body) => {
      calls.push(path)
      return request(path, body)
    },
    window: { PLShell: { go: (key) => routes.push(key) }, dispatchEvent() {}, confirm: () => true },
    CustomEvent: class {},
  })
  context.window.addEventListener = lifecycle.addEventListener.bind(lifecycle)
  for (const name of ['runs', 'live'])
    vm.runInContext(readFileSync(require.resolve('../paarlauf/web/' + name + '.js'), 'utf8'), context)
  assert.deepEqual(calls, [])
  lifecycle.dispatchEvent(new Event('DOMContentLoaded'))
  return { context, calls, routes, current: context.window.PLRuns.current }
}
const tick = () => new Promise((resolve) => setImmediate(resolve))

test('reload, lost contact and reconnect read status without replaying the interrupted request', async () => {
  let response = () => ({ job })
  const { context, calls, routes, current } = monitor(() => response())
  await tick()
  const before = current()
  assert.equal(before.job.id, job.id)
  assert.equal(before.connected, true)
  response = () => {
    throw new Error('unreachable')
  }
  await context.pollLive()
  assert.equal(current().lastContact, before.lastContact)
  assert.equal(current().connected, false)
  response = () => ({ job: { ...job, state: 'paused' } })
  await context.pollLive()
  assert.equal(current().connected, true)
  assert.equal(current().job.state, 'paused')
  response = () => ({ job: null })
  await context.pollLive()
  assert.equal(current().job, null)
  assert.deepEqual(routes, [])
  assert.deepEqual(calls, ['live', 'live', 'live', 'live'])
})

test('a late poll cannot override a newer snapshot or navigate away from another result', async () => {
  let release
  const old = new Promise((resolve) => {
    release = resolve
  })
  let first = true
  const { context, routes, current } = monitor(() => {
    if (first) {
      first = false
      return old
    }
    return { job: { ...job, state: 'done' } }
  })
  await context.pollLive()
  release({ job })
  await tick()
  assert.equal(current().job.state, 'done')
  assert.deepEqual(routes, [])
})

test('abort requires confirmation, ignores repeated clicks and waits for the stopping state', async () => {
  let active = job,
    release
  const { context, calls, current } = monitor(async (path, body) => {
    if (path === 'live') return { job: active }
    if (release) return active
    assert.equal(body.id, job.id)
    await new Promise((resolve) => {
      release = resolve
    })
    active = { ...job, state: 'stopping' }
    return active
  })
  await tick()
  context.window.confirm = () => false
  await context.changeRun('cancel', job.id)
  assert.deepEqual(calls, ['live'])
  context.window.confirm = () => true
  const requested = context.changeRun('cancel', job.id)
  await context.changeRun('cancel', job.id)
  assert.deepEqual(calls, ['live', 'live/cancel'])
  release()
  await requested
  await tick()
  assert.equal(current().job.state, 'stopping')
  await context.changeRun('cancel', job.id)
  assert.deepEqual(calls, ['live', 'live/cancel', 'live'])
})

test('Metal preparation and rendering supersede the model phase even without a deadline', () => {
  const events = [{ source: 'Metal', message: 'Apple-GPU prüfen' }]
  assert.equal(phase({ ...job, events }), 'Metal prüfen')
  events.push({ source: 'PL', message: 'A1 · codex · fixture · ohne Zeitlimit' })
  assert.equal(phase({ ...job, events }), 'Start')
  events.push({ source: 'PL', message: 'Lösung anfordern' })
  events.push({ source: 'Metal', message: 'Formeln prüfen und dreimal auf der GPU rendern' })
  assert.equal(phase({ ...job, events }), 'GPU-Rendering')
})
