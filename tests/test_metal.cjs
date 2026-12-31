const test = require('node:test')
const assert = require('node:assert/strict')
const { metalContenders } = require('../paarlauf/web/metal.js')
const { libraryPage, measurementsFor, portableTask } = require('../paarlauf/web/library.js')

const claude = { cli: 'claude-code', model: 'sonnet', effort: 'medium', workflow: 'direct' }

test('solo sends one direct contender and uses server effort for local models and Pi', () => {
  assert.deepEqual(metalContenders(claude), [claude])
  for (const cli of ['lmstudio', 'ollama', 'pi']) {
    const model = cli === 'pi' ? 'provider/name' : 'local-model'
    const input = { cli, model, effort: 'high', workflow: 'self-check' }
    assert.deepEqual(metalContenders(input, null), [
      { cli, model, effort: 'server-default', workflow: 'direct' },
    ])
  }
})

test('Metal compares different models or effort levels and rejects duplicate or invalid variants', () => {
  for (const other of [
    { ...claude, cli: 'codex', model: 'gpt-6-sol' },
    { ...claude, effort: 'high' },
  ])
    assert.deepEqual(metalContenders(claude, other), [claude, other])
  assert.throws(() => metalContenders(claude, { ...claude, model: ' SONNET ' }))
  assert.throws(() => metalContenders({ cli: 'pi', model: 'missing-provider' }))
  assert.throws(() => metalContenders({ cli: 'ollama', model: 'model:cloud' }))
  assert.throws(() => metalContenders({ cli: 'lmstudio', model: ' ' }))
})

test('all Metal briefs are searchable but never join a series or a portable task', () => {
  const metal = [4, 16, 64].map((ram_kib) => ({
    category: 'Bild & Musik',
    id: 'lichtspur-' + ram_kib,
    settings: {
      renderer: 'ram-metal-v1',
      ram_kib,
      name: 'Lichtspur · Metal · ' + ram_kib + ' KiB',
      function: 'render',
      checks: '["source-size","frame-change","audio-variation"]',
      repo: null,
    },
  }))
  const rows = libraryPage
    .catalog({ saved: [], builtins: [], metal })
    .filter((row) =>
      libraryPage.matches(row, { query: 'solo', language: 'Lichtspur', metrics: ['gpu', 'image', 'audio'] })
    )
  assert.deepEqual(
    rows.map((r) => r.settings.ram_kib),
    [4, 16, 64]
  )
  const selection = new Set()
  libraryPage.addVisible(selection, rows)
  assert.equal(selection.size, 0)
  for (const { settings } of rows) {
    for (const key of ['cpu', 'code', 'binary']) assert.ok(!measurementsFor(settings).includes(key))
    assert.throws(() => portableTask(settings))
  }
})

test('switching back to solo discards B and requires fresh consent before a single start', async () => {
  const { readFileSync } = require('node:fs')
  const vm = require('node:vm')
  const { programDefaults } = require('../paarlauf/web/program.js')
  const requests = []
  const nodes = new Map()
  function element() {
    return {
      add() {},
      close() {},
      focus() {},
      replaceChildren() {},
      closest: element,
      querySelector: element,
    }
  }
  function $(selector) {
    if (!nodes.has(selector)) nodes.set(selector, element())
    return nodes.get(selector)
  }
  const form = $('#metal')
  const fields = Object.fromEntries(
    ['mode', 'ram_kib', 'wall_s', 'tokens', 'usd', 'confirm'].map((name) => [name, element()])
  )
  form.elements = fields
  form.isConnected = $('#modal').open = true
  const context = vm.createContext({
    $,
    window: { PLShell: {} },
    document: { createElement: element },
    Option: class {},
    showModal() {},
    displayJob() {},
    pollLive() {},
    programDefaults,
    programContender: (side, initial) => () => initial,
    error: (_, message) => {
      $('#metalError').textContent = message
    },
    providerName: String,
    modelName: String,
    effortName: String,
    isLocal: () => false,
    num: String,
    money: String,
    seconds: String,
    budgetLimits: () => ({}),
    previewGuard: () => () => true,
    async api(path, body) {
      requests.push([path, structuredClone(body)])
      if (path === 'live/start') return { id: body.id }
      const variants = body.contenders.map((v, i) => ({ ...v, id: i ? 'B' : 'A' }))
      return { id: 'preview-' + requests.length, variants, order: variants.map((v) => v.id), budget: body }
    },
  })
  vm.runInContext(readFileSync(require.resolve('../paarlauf/web/metal.js'), 'utf8'), context)
  const settings = { ram_kib: 16, wall_s: 300, renderer: 'ram-metal-v1', usd: 2 }
  await context.openMetal({ enabled: true, metal_available: true, metal: [{ settings }] })
  const submit = () => form.onsubmit({ preventDefault() {} })
  function mode(value) {
    fields.mode.value = value
    form.onchange({ target: fields.mode })
  }
  function consent() {
    fields.confirm.checked = true
    fields.confirm.onchange()
  }
  assert.equal(requests.length, 0)
  mode('pair')
  await submit()
  assert.equal(requests[0][1].contenders.length, 2)
  consent()
  $('#metalBack').onclick()
  mode('solo')
  fields.wall_s.value = ''
  await submit()
  assert.deepEqual(requests[1][1].contenders, [claude])
  assert.equal(requests[1][1].wall_s, null)
  assert.match($('#metalBudget').textContent, /kein Zeitlimit/)
  assert.equal(fields.confirm.checked, false)
  await submit()
  assert.equal(requests.length, 2)
  consent()
  await Promise.all([submit(), submit()])
  assert.deepEqual(requests.slice(2), [['live/start', { id: 'preview-2', confirm: true }]])
})
