const test = require('node:test')
const assert = require('node:assert/strict')
const { measurementsFor, matchesTemplate } = require('../paarlauf/web/library.js')

const native = { ram_kib: 4, renderer: 'ram-native-v1' }
const entry = { settings: native, category: 'Bild & Musik' }
test('difficulty combines with category, measurement and searchable criteria', () => {
  const task = { ...entry, difficulty: 4, id: 'demo-1', criteria: ['Bildwechsel'], requires: ['Compiler'] }
  for (const query of ['bildwechsel', 'compiler', 'demo-1']) {
    assert.ok(matchesTemplate(task, query, 'Bild & Musik', ['binary'], '4'))
  }
  assert.ok(!matchesTemplate(task, '', '', ['binary'], '3'))
  assert.ok(!matchesTemplate({ settings: {} }, '', '', [], '1'))
  assert.ok(matchesTemplate({ settings: {} }, '', '', [], ''))
})
test('English search terms find German practice topics', () => {
  for (const [category, query] of [
    ['Spiele', 'games'],
    ['Demoszene', 'demoscene'],
    ['Benutzeroberfläche', 'ui'],
  ]) {
    assert.ok(matchesTemplate({ settings: {}, category }, query, '', []))
    assert.ok(!matchesTemplate({ settings: {}, category: 'Daten' }, query, '', []))
  }
})
test('only native recordings have binary, CPU and peak memory readings', () => {
  for (const key of ['binary', 'cpu', 'memory']) {
    assert.ok(measurementsFor(native).includes(key))
    assert.ok(!measurementsFor({ ram_kib: 4 }).includes(key))
    assert.ok(!measurementsFor({}).includes(key))
  }
  assert.ok(matchesTemplate(entry, 'image gen', 'Bild & Musik', ['memory', 'cpu']))
  assert.ok(!matchesTemplate(entry, '', 'Bild & Musik', ['image', 'tests']))
  assert.ok(!matchesTemplate(entry, '', 'Daten', ['image']))
})
test('measurements follow saved settings, independent of title or topic', () => {
  const settings = { name: 'Musik', local_provider: 'ollama', codex_model: 'example' }
  assert.ok(matchesTemplate({ settings }, 'musik', '', ['tests']))
  assert.ok(!matchesTemplate({ settings }, '', '', ['audio']))
  assert.ok(!measurementsFor(settings).includes('usd'))
  assert.ok(measurementsFor(native).includes('usd'))
  assert.ok(!measurementsFor(settings).includes('graded'))
  assert.ok(measurementsFor({ ...settings, code_review: {} }).includes('graded'))
})

const { portableTask, parseTask } = require('../paarlauf/web/library.js')
const example = {
  name: 'Beispiel',
  source: 'function solve(x) { return x }',
  function: 'solve',
  task: 'Gib das Argument zurück.',
  checks: '[{"input":"<b>","expected":"<b>"}]',
  repo: null,
  local_provider: 'lmstudio',
  local_model: 'private',
  code_review: { guidelines: ['private'] },
  usd: null,
  tokens: null,
}
test('portable templates include only task data and leave markup as text', () => {
  const data = portableTask(example)
  assert.deepEqual(Object.keys(data).sort(), ['checks', 'format', 'function', 'name', 'source', 'task'])
  const task = parseTask(JSON.stringify(data))
  assert.equal(task.checks, example.checks)
  assert.equal(task.source, example.source)
  assert.equal(task.repo, null)
  for (const key of ['local_provider', 'local_model', 'code_review', 'usd', 'tokens', 'format']) {
    assert.equal(Object.hasOwn(task, key), false)
  }
  assert.throws(() => portableTask({ ...example, repo: 0 }))
})
test('unknown controls and malformed tasks are rejected before setup', () => {
  const data = portableTask(example)
  for (const patch of [
    { format: 'future' },
    { repo: 1 },
    { confirm: true },
    { code_review: {} },
    { usd: 50 },
    { url: 'example' },
    { function: 'solve()' },
    { name: '\n' },
    { source: '' },
    { task: '🍋'.repeat(1025) },
    { checks: '[]' },
    { checks: '[{"expected":0}]' },
    { checks: '[{"expected":0,"input":0,"extra":false}]' },
    { checks: '[{"expected":0,"input":1e999}]' },
    { checks: '{}' },
    { renderer: 'ram-native-v1' },
    { ram_kib: 4 },
    { ram_kib: 0 },
    { task: '\0' },
    { name: '  ' },
  ]) {
    assert.throws(() => parseTask(JSON.stringify({ ...data, ...patch })), JSON.stringify(patch))
  }
  for (const raw of ['null', '[]', '{', '{"__proto__":{}}']) assert.throws(() => parseTask(raw))
})
test('recording templates preserve their exact worker protocol', () => {
  for (const renderer of [undefined, 'ram-native-v1']) {
    const checks = JSON.stringify([
      renderer ? 'object-size' : 'source-size',
      'frame-change',
      'audio-variation',
    ])
    const settings = { ...example, renderer, ram_kib: 16, function: 'render', checks }
    const data = portableTask(settings)
    const result = parseTask(JSON.stringify(data))
    assert.equal(result.renderer, renderer)
    assert.equal(result.ram_kib, 16)
    assert.equal(result.checks, checks)
    for (const patch of [{ function: 'other' }, { ram_kib: 8 }, { renderer: 'other' }, { checks: '[]' }]) {
      assert.throws(() => parseTask(JSON.stringify({ ...data, ...patch })))
    }
  }
})

const { libraryPage } = require('../paarlauf/web/library.js')
const { readFileSync } = require('node:fs')
const sample = { ...example, code_review: { provider: 'codex', model: 'test', guidelines: ['A'] } }
const local = { id: 'sample', category: 'Algorithmen', difficulty: 2, runtime_s: 45, settings: sample }
const agent = {
  ...local,
  id: 'agent-log',
  category: 'Agenten',
  difficulty: 3,
  runtime_s: 75,
  settings: { ...sample, task: 'Einträge prüfen.' },
}
const demo = {
  ...entry,
  id: 'demo',
  difficulty: 5,
  runtime_s: 240,
  settings: {
    ...sample,
    ...native,
    name: 'MorphDemo',
    function: 'render',
    checks: '["object-size","frame-change","audio-variation"]',
  },
}
function catalog() {
  return libraryPage.catalog({ builtins: [local, agent, demo], saved: [{ ...sample, name: 'Kopie' }] })
}
test('full library combines capability, metrics, environment, language, effort, duration and origin', () => {
  const rows = catalog()
  const matching = (filters) => rows.filter((r) => libraryPage.matches(r, filters)).map((r) => r.id)
  const filters = {
    query: 'morph',
    category: 'Bild & Musik',
    metrics: ['memory', 'cpu', 'binary', 'audio'],
    environment: 'Nativ',
    language: 'C++',
    difficulty: '5',
    duration: 'long',
    origin: 'Mitgeliefert',
    status: 'Ausführbar',
  }
  assert.deepEqual(matching(filters), ['demo'])
  for (const incompatible of [
    { duration: 'short' },
    { language: 'JavaScript' },
    { metrics: ['audio', 'tests'] },
    { origin: 'Eigene Vorlagen' },
    { category: 'Agenten' },
    { difficulty: '4' },
    { status: 'Nur Verweis' },
  ]) {
    assert.deepEqual(matching({ ...filters, ...incompatible }), [])
  }
  assert.deepEqual(matching({ status: 'Simulation', metrics: ['tests'], duration: 'medium' }), [
    'agent-log',
  ])
  assert.equal(matching({ query: 'Kopie', duration: 'unknown', origin: 'Eigene Vorlagen' }).length, 1)
  assert.equal(matching({ metrics: ['graded'] }).length, 4)
})
test('external research matches reviewed sources and stays outside dispatch, even in bulk', () => {
  const rows = catalog()
  const references = rows.filter((r) => !r.settings)
  const radar = readFileSync(require.resolve('../docs/BENCHMARK_RADAR.md'), 'utf8')
  assert.equal(references.length, 17)
  for (const ref of references) {
    assert.ok(radar.includes(ref.url), ref.name)
    assert.ok(ref.stage && ref.blocker && ref.license && ref.exposure)
    assert.equal(libraryPage.matches(ref, { metrics: ['time'] }), false)
    assert.ok(!libraryPage.selectable(ref, new Set()))
  }
  assert.ok(references.some((r) => libraryPage.matches(r, { query: 'webarena', status: 'Nur Verweis' })))
  assert.equal(references.filter((r) => libraryPage.matches(r, { status: 'Archiviert' })).length, 1)
  const tray = new Set()
  libraryPage.addVisible(tray, references)
  assert.equal(tray.size, 0)
})
test('selection retains hidden rows, prevents duplicate conditions, and stops at 64 tasks', () => {
  const rows = catalog()
  const tray = new Set()
  libraryPage.addVisible(
    tray,
    rows.filter((r) => r.id === 'sample')
  )
  libraryPage.addVisible(
    tray,
    rows.filter((r) => r.category === 'Agenten')
  )
  assert.deepEqual(
    [...tray].map((r) => r.id),
    ['sample', 'agent-log']
  )
  libraryPage.addVisible(tray, rows)
  assert.equal(tray.size, 3)
  assert.equal([...tray][0].settings.code_review, sample.code_review)
  const many = Array.from({ length: 80 }, (_, i) => ({
    ...local,
    id: 'extra' + i,
    settings: { ...sample, task: String(i) },
  }))
  libraryPage.addVisible(tray, libraryPage.catalog({ saved: [], builtins: many }))
  assert.equal(tray.size, 64)
  assert.ok([...tray].every((r) => !!r.settings))
  assert.equal([...tray][0].id, 'sample')
})
test('bulk deduplication follows evaluator inputs, including grading rules and recording checks', () => {
  const review = { provider: 'codex', model: 'test', guidelines: ['A'] }
  const graded = { ...example, code_review: review }
  const recording = { ...demo.settings, code_review: review }
  const copies = [
    graded,
    { ...graded, task: graded.task + ' ' },
    { ...graded, code_review: { ...review, guidelines: ['B'] } },
    { ...graded, code_review: { guidelines: [' A '], model: 'test', provider: 'codex' } },
    recording,
    { ...recording, checks: JSON.stringify(JSON.parse(recording.checks), null, 2) },
  ]
  const tray = new Set()
  libraryPage.addVisible(tray, libraryPage.catalog({ saved: copies, builtins: [] }))
  assert.deepEqual(
    [...tray].map((row) => row.settings),
    [copies[0], copies[1], copies[2], copies[4]]
  )
})

test('private program copies have their own languages and stay outside export and series', () => {
  const task = {
    name: 'Zahlen',
    repo: null,
    task: 'Verdoppeln',
    source: '{}',
    program: { languages: ['python', 'cpp'] },
    checks: '[{"weight":3},{"weight":1}]',
    contenders: [{ cli: 'ollama' }, { cli: 'lmstudio' }],
  }
  const [row] = libraryPage.catalog({ builtins: [], saved: [task] })
  assert.deepEqual(row.languages, ['Python', 'C++'])
  assert.match(row.pass, /4 Punkte/)
  assert.ok(libraryPage.matches(row, { metrics: ['cpu', 'memory'], language: 'Python' }))
  assert.ok(!measurementsFor(task).includes('usd'))
  const taskWith = (languages) => ({ ...task, program: { languages } })
  assert.ok(!measurementsFor(taskWith(['python', 'js'])).includes('binary'))
  for (const options of [['c'], ['cpp', 'c'], ['python', 'cpp']]) {
    const [compiled] = libraryPage.catalog({ builtins: [], saved: [taskWith(options)] })
    assert.ok(libraryPage.matches(compiled, { metrics: ['binary'] }))
    assert.match(compiled.pass, /Programmgröße/)
  }
  const tray = new Set()
  libraryPage.addVisible(tray, [row])
  assert.equal(tray.size, 0)
  assert.throws(() => portableTask(task))
})
