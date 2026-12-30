const { test } = require('node:test')
const assert = require('node:assert/strict')
const { estimate, utcTime, summaryLine } = require('../paarlauf/web/nights.js')

test('each unpriced workflow occupies one run even if a repair is allowed', () => {
  const counts = estimate(
    [{ cli: 'claude-code' }, { cli: 'pi', workflow: 'test-review' }, { cli: 'codex' }],
    2,
    3,
    10,
    0.1
  )
  assert.deepEqual(counts, { runs: 18, tokens: 180, unpriced: 12, usd: 0.6 })
})

test('UTC wall-clock fields are independent of browser timezone', () => {
  assert.equal(utcTime('2030-07-07T01:00'), '2030-07-07T01:00:00.000Z')
})

test('unpriced summaries never imply zero spend', () => {
  const line = summaryLine({ tokens: null, work_usd: null, unpriced_runs: 2, priced_usd: 0, accepted: 1 })
  assert.match(line, /Tokens unbekannt/)
  assert.match(line, /Gesamtkosten unbekannt/)
  assert.doesNotMatch(line, /Gesamtkosten 0/)
})

test('night windows show local date changes and explicit UTC', () => {
  const { windowText } = require('../paarlauf/web/nights.js')
  const text = windowText('2030-01-02T22:30:00Z', '2030-01-02T23:30:00Z', 'Europe/Berlin')
  assert.match(text, /Europe\/Berlin/)
  assert.match(text, /03\.01\..*00:30/)
  assert.match(text, /22:30.*23:30.*UTC/)
})

test('deferred and expired approvals never change a draft state', () => {
  const { nightState } = require('../paarlauf/web/nights.js')
  const item = { start: '2030-01-02T22:30:00Z', end: '2030-01-02T23:30:00Z', state: 'approved' }
  const now = Date.parse('2030-01-02T23:00:00Z')
  assert.match(nightState(item, true, now), /Zurückgestellt/)
  assert.match(nightState(item, false, now), /Freigegeben/)
  assert.match(nightState(item, false, now + 3600000), /Abgelaufen/)
  assert.match(nightState({ ...item, state: 'draft' }, true, now + 3600000), /Entwurf/)
})
