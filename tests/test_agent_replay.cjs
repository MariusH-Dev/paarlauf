const { test } = require('node:test')
const assert = require('node:assert/strict')
const replay = require('../paarlauf/web/agent_replay.js')

test('Separate action and review allowance for each repetition', () => {
  const request = {
    max_steps: 6,
    pairs: 3,
    contenders: { contenders: [{ review: true }, { review: false }] },
  }
  assert.equal(replay.callLimit(request), 39)
})
test('Local IDs never inherit CLI effort', () => {
  const local = replay.agent('A', 'ollama', ' local:test ', 'high', 'Policy', 'Skill', true)
  assert.deepEqual(local, {
    id: 'A',
    provider: 'ollama',
    model: 'local:test',
    rules: 'Policy',
    skills: 'Skill',
    review: true,
  })
  const cloud = replay.agent('B', 'codex', 'model', 'medium', '', '', false)
  assert.equal(cloud.effort, 'medium')
})
test('Unknown outcome and price stay explicit', () => {
  assert.match(replay.outcome({ status: 'failed', error: 'step limit' }), /Schrittlimit/)
  assert.match(replay.outcome({ status: 'completed', accepted: false }), /Abgelehnt/)
  assert.equal(replay.measure(null, 'USD'), 'unbekannt')
  assert.match(replay.measure(0, 'USD'), /0 USD/)
})
