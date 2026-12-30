const { test } = require('node:test')
const assert = require('node:assert/strict')
const { pairedRounds, variantChanges, unitCosts } = require('../paarlauf/web/shell.js')
test('matrix matches by round and variant, preserves failures and unfinished slots', () => {
  const rows = [
    { variant_id: 'B', repetition: 12, rows: [{ status: 'timeout' }] },
    { variant_id: 'A', repetition: 1, rows: [{ status: 'completed', accepted: false }] },
    { variant_id: 'C', repetition: 1, rows: [{ status: 'completed', accepted: true }] },
    { variant_id: 'B', repetition: 1, rows: [{ status: null }] },
    { variant_id: 'A', repetition: 12, rows: [] },
  ]
  assert.deepEqual(pairedRounds(rows, ['A', 'B']), [
    { round: 1, cells: ['rejected', 'pending'] },
    { round: 12, cells: ['missing', 'timeout'] },
  ])
  assert.deepEqual(pairedRounds(rows, ['A', 'C'])[0].cells, ['rejected', 'accepted'])
})
test('unpriced and no success are distinct from zero', () => {
  assert.deepEqual(unitCosts({ work_usd: 0, started: 3, accepted: 0 }), [0, null])
  assert.deepEqual(unitCosts({ work_usd: null, started: 2, accepted: 1 }), [null, null])
  assert.deepEqual(unitCosts({ work_usd: 42, started: 10, accepted: 7 }), [4.2, 6])
})
test('a provider and model change is a bundle', () => {
  const a = { cli: 'codex', model: 'X', effort: 'medium', workflow: 'direct' }
  assert.deepEqual(variantChanges(a, { ...a, cli: 'pi', model: 'Y' }), ['cli', 'model'])
  assert.deepEqual(variantChanges(a, { ...a, effort: 'high' }), ['effort'])
})
