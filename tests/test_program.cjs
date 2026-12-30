const test = require('node:test')
const assert = require('node:assert/strict')
const { programDefaults } = require('../paarlauf/web/program.js')

test('new program pairs respect the chosen comparison goal', () => {
  for (const [goal, key] of ['effort', 'model', 'cli', 'workflow'].entries()) {
    const [a, b] = programDefaults(goal)
    assert.deepEqual(
      Object.keys(a).filter((k) => a[k] !== b[k]),
      [key]
    )
  }
  assert.deepEqual(
    programDefaults(4).map((v) => v.cli),
    ['claude-code', 'codex']
  )
})
