const test = require('node:test')
const assert = require('node:assert/strict')
const vm = require('node:vm')
const { readFileSync } = require('node:fs')
const { singleBoard } = require('../paarlauf/web/leaderboard.js')
const { pairsFor } = require('../paarlauf/web/arena.js')

// Exercise the real result templates and artifact controls without a browser, device or provider.
function results(factor = 'solo', failure) {
  const variants = (factor === 'solo' ? ['A'] : ['A', 'B']).map((id) => ({
    id,
    model: 'model-' + id,
    cli: 'codex',
    config: 'effort-high',
    workflow: 'direct',
    by_status: { completed: 1 },
    planned: 1,
    started: 1,
    accepted: failure ? 0 : 1,
    work_s: 2,
  }))
  const report = {
    suite: 'ram-metal-v1',
    factor,
    variants,
    baseline_id: 'A',
    base: 'inline-score',
    study_id: 'lichtspur',
    task_id: 'Lichtspur',
    origin: 'local',
    complete: true,
  }
  const slots = variants.map(({ id }) => ({ id: id + '1', variant_id: id, repetition: 1 }))
  const ram = {
    language: 'metal',
    bytes: 890,
    limit: 4096,
    device: 'Apple Test',
    ...(failure
      ? { failure, error_line: 7 }
      : {
          gpu_ns: 1500000,
          render_ns: 3000000,
          buffer_bytes: 4096,
          capture: true,
          movement: true,
          sound: true,
        }),
  }
  const item = {
    source: 'live',
    studyIndex: 0,
    report,
    plan: { ...report, slots, conditions: {}, budget: { wall_s: null } },
    attempts: slots.map(({ id }) => ({
      slot_id: id,
      attempt_no: 1,
      elapsed_s: 2,
      status: 'completed',
      accepted: !failure,
      defects: failure ? 1 : 0,
      evaluation: { ram, provider: 'codex', stages: ['implement'], checks: 3 },
    })),
    artifacts: Object.fromEntries(slots.map(({ id }) => [id, 'solution.txt'])),
    artifactFiles: Object.fromEntries(slots.map(({ id }) => [id, ['solution.txt']])),
    sourceSlots: slots.map(({ id }) => id),
    captureSlots: failure ? [] : slots.map(({ id }) => id),
  }
  const nodes = {},
    buttons = []
  function element(tag) {
    const node = {
      append() {},
      setAttribute() {},
      replaceChildren() {},
      insertAdjacentHTML(_, html) {
        this.innerHTML += html
      },
    }
    if (tag === 'button') buttons.push(node)
    return node
  }
  const context = vm.createContext({
    item,
    window: { addEventListener() {} },
    setInterval() {},
    location: {},
    document: {
      createElement: element,
      querySelector: (key) => (nodes[key] ??= element()),
      querySelectorAll: () => [],
    },
  })
  const run = (code) => vm.runInContext(code, context)
  for (const script of ['app', 'playback', 'explorer', 'evidence', 'hardware', 'program'])
    run(readFileSync(require.resolve('../paarlauf/web/' + script + '.js'), 'utf8'))
  context.PLHardware = context.window.PLHardware
  run('choose(item)')
  context.window.PLEvidence.render(element(), item, 1, 'A')
  return { item, nodes, run, buttons: buttons.map((b) => b.textContent) }
}

test('solo Lichtspur keeps the recording, source and checks without a comparison', () => {
  const { item, nodes, run, buttons } = results()
  assert.match(nodes['#view'].innerHTML, /3\/3 Prüfungen bestanden/)
  assert.doesNotMatch(nodes['#view'].innerHTML, /Vergleich|Code-Diff|Erfolgsquote|model-B/)
  assert.match(nodes['#ramPanel'].innerHTML, /Apple Test.*1,50 ms.*4\.096 B/s)
  assert.doesNotMatch(nodes['#ramPanel'].innerHTML, /CPU|RSS|Objektdatei|Docker/)
  assert.equal(nodes['#watch'].textContent, 'Aufnahme ansehen')
  assert.ok(buttons.includes('Quelltext öffnen') && buttons.includes('Aufnahme A öffnen'))
  assert.ok(!buttons.includes('Code-Diff öffnen'))
  assert.deepEqual(pairsFor(item), [])
  assert.equal(singleBoard(item).comparable, false)
  run('page = "plan"; renderStudy()')
  assert.match(nodes['#view'].innerHTML, /Kein Zeitlimit/)
  run('page = "attempts"; renderStudy()')
  assert.match(nodes['#view'].innerHTML, /GPU-Zeit/)
  assert.doesNotMatch(nodes['#view'].innerHTML, /Docker|CPU-Zeit|Spitzen-RAM/)
})

test('a rejected formula still exposes the source and its line number', () => {
  const { nodes, buttons } = results('solo', 'formula')
  assert.match(nodes['#view'].innerHTML, /Ungültige Formel · Zeile 7/)
  assert.ok(buttons.includes('Quelltext öffnen'))
  assert.ok(!buttons.includes('Aufnahme A öffnen'))
})

test('paired Lichtspur retains the blind comparison, chart and GPU metrics', () => {
  const { nodes, item, buttons } = results('model')
  assert.match(nodes['#view'].innerHTML, /Messwerte im Vergleich/)
  assert.match(nodes['#chart'].innerHTML, /model-B/)
  assert.equal(nodes['#watch'].textContent, 'Aufnahmen vergleichen')
  assert.ok(buttons.includes('Code-Diff öffnen'))
  assert.equal(pairsFor(item)[0].av, true)
  assert.deepEqual(
    singleBoard(item).rows.map((r) => r.gpuNs),
    [1500000, 1500000]
  )
})
