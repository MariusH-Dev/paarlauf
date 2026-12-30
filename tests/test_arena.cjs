const test = require('node:test')
const assert = require('node:assert/strict')
const { pairsFor, ballot, results, summarize, historyKey } = require('../paarlauf/web/arena.js')

function demo() {
  const variants = ['C', 'A', 'B'].map((id) => ({ id, model: 'private-' + id }))
  const slots = ['A1', 'B1', 'C1']
  return {
    source: 'live',
    studyIndex: 0,
    sourceSlots: slots,
    artifacts: { A1: 'solution.s', B1: 'solution.cpp', C1: 'solution.c' },
    report: { study_id: 'a'.repeat(32), report_id: 'b'.repeat(64), variants, complete: true },
    attempts: slots.map((slot_id) => ({
      slot_id,
      status: 'completed',
      evaluation: { ram: { capture: true } },
    })),
  }
}

test('offer every pair of terminal submissions, including additional series variants', () => {
  const item = demo()
  assert.deepEqual(pairsFor(item), [
    { ids: ['A', 'B'], code: true, av: true },
    { ids: ['A', 'C'], code: true, av: true },
    { ids: ['B', 'C'], code: true, av: true },
  ])
  item.artifacts.C1 = 'initial.js'
  item.attempts[2].evaluation.ram.capture = false
  assert.deepEqual(pairsFor(item), [{ ids: ['A', 'B'], code: true, av: true }])
  item.source = 'CLI 1'
  assert.equal(pairsFor(item)[0].av, false)
  item.attempts[1].status = 'failed'
  assert.deepEqual(pairsFor(item), [])
  item.attempts[1].status = 'completed'
  item.report.complete = false
  assert.deepEqual(pairsFor(item), [])
  assert.deepEqual(pairsFor({ source: 'store', report: demo().report }), [])
})

test('old recordings can be compared without sources', () => {
  const item = demo()
  delete item.sourceSlots
  delete item.artifacts
  assert.equal(
    pairsFor(item).every((row) => row.av && !row.code),
    true
  )
  item.source = 'store'
  assert.deepEqual(pairsFor(item), [])
})

test('map blind preferences and scores to stable ids, preserving an explicit tie', () => {
  const order = ['C', 'A']
  const scores = [
    [1, 2, 3, 4],
    [4, 3, 2, 1],
  ]
  const vote = ballot('av', order, scores, 'left')
  assert.equal(vote.pick, 'C')
  assert.deepEqual(vote.scores, { A: scores[1], C: scores[0] })
  const tie = ballot('av', order, scores, 'tie')
  assert.equal(tie.pick, 'tie')
  const second = ballot('av', ['A', 'C'], scores, 'right')
  assert.deepEqual(summarize([vote, tie, second], ['A', 'C']), { A: 0, C: 2, tie: 1 })
  assert.throws(() => ballot('av', order, scores, ''))
  assert.throws(() => ballot('av', order, [[0, 2, 3, 4], scores[1]], 'left'))
})

test('separate comparisons and report revisions, ignore tampered history and strip unrecognized fields', () => {
  const item = demo(),
    ids = ['A', 'B']
  const key = historyKey(item, 'av', ids)
  assert.equal(key, historyKey(item, 'av', ['B', 'A']))
  assert.notEqual(key, historyKey(item, 'code', ids))
  assert.notEqual(key, historyKey(item, 'av', ['A', 'C']))
  item.report.report_id = 'c'.repeat(64)
  assert.notEqual(key, historyKey(item, 'av', ids))
  const vote = ballot(
    'av',
    ids,
    [
      [1, 2, 3, 4],
      [4, 3, 2, 1],
    ],
    'left'
  )
  const rows = [
    { ...vote, pick: 'C' },
    null,
    { ...vote, scores: {} },
    { ...vote, scores: { A: [1], B: [2] } },
    { ...vote, at: 'oops' },
    { ...vote, secret: 'untrusted' },
  ]
  assert.deepEqual(results(JSON.stringify(rows), 'av', ids), [vote])
  assert.deepEqual(results('broken', 'av', ids), [])
  assert.deepEqual(results('null', 'av', ids), [])
  assert.deepEqual(results('{}', 'av', ids), [])
})

test('blind patch pairs stay in the same planned round and revision', () => {
  const item = demo()
  item.report.suite = 'agent-replay-v1'
  item.report.origin = 'local'
  item.plan = { ...item.report, slots: [] }
  item.attempts = []
  for (const repetition of [1, 2])
    for (const variant_id of ['B', 'A']) {
      const id = variant_id + repetition
      item.plan.slots.push({ variant_id, repetition, id })
      item.attempts.push({ slot_id: id, status: 'completed', patch: true, attempt_no: 1 })
    }
  assert.deepEqual(
    pairsFor(item),
    [1, 2].map((round) => ({ ids: ['A', 'B'], patch: true, round }))
  )
  assert.notEqual(historyKey(item, 'patch', ['A', 'B'], 1), historyKey(item, 'patch', ['A', 'B'], 2))
  item.attempts[2].patch = false
  assert.equal(pairsFor(item).length, 1)
  item.plan.study_id = 'different'
  assert.deepEqual(pairsFor(item), [])
})
