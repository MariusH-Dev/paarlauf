const { test } = require('node:test')
const assert = require('node:assert/strict')
const { selectAttempt, patchGroups } = require('../paarlauf/web/evidence.js')
const { sourceGroups } = require('../paarlauf/web/explorer.js')

function demo() {
  const identity = { study_id: 'demo-review', task_id: 'test', suite: 'demo-v1', origin: 'synthetic' }
  return {
    source: 'demo',
    report: { ...identity, report_id: 'revision' },
    plan: {
      ...identity,
      slots: [
        { variant_id: 'C', id: 'other', repetition: 1 },
        { variant_id: 'C', id: 'slot-X', repetition: 2 },
      ],
    },
    attempts: [
      { slot_id: 'other', attempt_no: 1, accepted: true },
      { slot_id: 'slot-X', attempt_no: 2, accepted: false },
      { slot_id: 'slot-X', attempt_no: 1, accepted: false },
    ],
    demoEvidence: {
      'slot-X': { attempt_no: 1, files: { 'solution.js': '</code><script>' }, check: 'one' },
    },
  }
}
test('exact variant, repetition, task and attempt, including rejected attempts', () => {
  const item = demo()
  assert.equal(selectAttempt(item, 2, 'C', 1).demo.check, 'one')
  assert.equal(selectAttempt(item, 2, 'C', 1).row.accepted, false)
  assert.equal(selectAttempt(item, 2, 'C', 2).demo, null)
  assert.equal(selectAttempt(item, 2, 'C', 3).row, null)
  assert.equal(selectAttempt(item, 2, 'B'), null)
  assert.equal(selectAttempt(item, 3, 'C'), null)
  item.report.task_id = 'wrong'
  assert.equal(selectAttempt(item, 2, 'C'), null)
  item.report.task_id = 'test'
  item.plan.slots.push({ ...item.plan.slots.at(-1), id: 'third' })
  assert.equal(selectAttempt(item, 2, 'C'), null)
})
test('unregistered imports cannot request private text or impersonate a demo', () => {
  const item = demo()
  item.source = 'file'
  item.studyIndex = 0
  item.artifactFiles = { 'slot-X': ['solution.js'] }
  const selected = selectAttempt(item, 2, 'C', 1)
  assert.equal(selected.demo, null)
  assert.equal(selected.request, null)
  assert.deepEqual(selected.names, [])
})
test('retries require per-attempt patches or explicit matching demo files', () => {
  const item = demo()
  item.source = 'CLI 2'
  item.plan.origin = item.report.origin = 'local'
  item.studyIndex = 2
  item.artifactFiles = { 'slot-X': ['solution.js'] }
  assert.deepEqual(selectAttempt(item, 2, 'C', 2).names, [])
  item.plan.suite = item.report.suite = 'agent-replay-v1'
  item.attempts[1].patch = true
  assert.deepEqual(selectAttempt(item, 2, 'C', 2).request, {
    id: 'demo-review',
    study: 2,
    revision: 'revision',
    round: 2,
    slot: 'slot-X',
    variant: 'C',
    attempt: 2,
  })
  assert.equal(selectAttempt(item, 2, 'C', 1).patch, false)
})
test('patch explorer never substitutes a file from another variant', () => {
  const left = {
    label: 'A',
    patch: { 'old.py': { before: 'a', after: null }, 'one.py': { before: 'x', after: 'y' } },
  }
  const right = {
    label: 'C',
    patch: { 'new.py': { before: null, after: '<script>' }, 'one.py': { before: 'x', after: 'z' } },
  }
  const groups = patchGroups([left, right])
  const compared = groups.find((g) => g.label === 'A ↔ C')
  assert.equal(compared.entries.length, 1)
  assert.deepEqual(
    compared.entries[0].files.map((f) => f.text),
    ['y', 'z']
  )
  const all = groups.flatMap((g) => g.entries)
  assert.ok(all.some((e) => e.files.length === 1 && e.files[0].text === '<script>'))
  assert.ok(all.some((e) => e.files.length === 1 && e.files[0].text === 'a'))
  assert.deepEqual(patchGroups([{ label: 'A', patch: {} }]), [])
})
test('file tree uses exact slots, allows drafts separately and avoids diffing a draft against a final solution', () => {
  const a = { slot: 'A2', label: 'A', names: ['solution.js', 'initial.js'], name: 'solution.js' }
  const c = { slot: 'C2', label: 'C', names: ['solution.js'], name: 'solution.js' }
  const entries = sourceGroups([a, c]).flatMap((g) => g.entries)
  assert.deepEqual(
    entries.find((e) => e.key === 'diff').files.map((f) => f.slot),
    ['A2', 'C2']
  )
  assert.ok(entries.some((e) => e.title === 'Entwurf ↔ Lösung'))
  assert.equal(
    sourceGroups([a, { ...c, name: 'initial.js', names: ['initial.js'] }])
      .flatMap((g) => g.entries)
      .some((e) => e.key === 'diff'),
    false
  )
})

test('selecting A versus C opens the selected source and retains the file without reading on navigation', async () => {
  const { readFileSync } = require('node:fs')
  const vm = require('node:vm')
  const buttons = [],
    requests = [],
    dialogs = []
  function element(tag) {
    const node = { append() {}, setAttribute() {}, replaceChildren() {} }
    if (tag === 'button') buttons.push(node)
    return node
  }
  const context = vm.createContext({
    document: { createElement: element },
    window: {},
    sourceGroups,
    num: String,
    money: String,
    seconds: String,
    statusName: (r) => (r.accepted ? 'Bestanden' : 'Nicht bestanden'),
    api: async (path, body) => {
      requests.push([path, body])
      return { text: '</code><script>foo</script>' }
    },
    openExplorer: (groups, key, remember) => dialogs.push({ groups, key, remember }),
  })
  vm.runInContext(readFileSync(require.resolve('../paarlauf/web/evidence.js'), 'utf8'), context)
  const identity = { origin: 'local', suite: 'agent-function-v1', study_id: 'id', task_id: 'private task' }
  const variants = ['A', 'B', 'C'].map((id) => ({ id }))
  const item = {
    source: 'live',
    studyIndex: 0,
    plan: {
      ...identity,
      slots: variants.map((v) => ({ variant_id: v.id, id: v.id + '2', repetition: 2 })),
    },
    report: { ...identity, baseline_id: 'A', variants, report_id: 'revision' },
    attempts: variants.map((v) => ({
      slot_id: v.id + '2',
      attempt_no: 1,
      status: 'completed',
      accepted: v.id !== 'C',
    })),
    artifactFiles: { A2: ['solution.js'], B2: ['solution.js'], C2: ['solution.js', 'judgment.json'] },
  }
  const host = element('div')
  const render = () => {
    buttons.length = 0
    context.window.PLEvidence.render(host, item, 2, 'C', 'C')
  }
  render()
  assert.equal(requests.length, 0)
  buttons.find((b) => b.textContent === 'Code-Explorer').onclick()
  const { groups, key, remember } = dialogs[0]
  assert.equal(key, 'C2')
  const entries = groups.flatMap((g) => g.entries)
  const pair = entries.find((x) => x.key === 'diff').files
  assert.equal(pair.map((f) => f.slot).join(','), 'A2,C2')
  const note = entries.find((x) => x.title === 'judgment.json')
  remember(note.key)
  render()
  buttons.find((b) => b.textContent === 'Code-Explorer').onclick()
  assert.equal(dialogs[1].key, note.key)
  const result = await note.files[0].read('judgment.json')
  assert.equal(result, '</code><script>foo</script>')
  assert.deepEqual(JSON.parse(JSON.stringify(requests)), [
    [
      'live/evidence',
      {
        id: 'id',
        study: 0,
        revision: 'revision',
        round: 2,
        slot: 'C2',
        variant: 'C',
        attempt: 1,
        name: 'judgment.json',
      },
    ],
  ])
  delete item.artifactFiles.C2
  render()
  assert.equal(
    buttons.some((b) => ['Code-Explorer', 'Code-Diff öffnen'].includes(b.textContent)),
    false
  )
})
