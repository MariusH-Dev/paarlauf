const test = require('node:test')
const assert = require('node:assert/strict')
const { formatReading, measurementRows } = require('../paarlauf/web/hardware.js')

test('zero, missing and binary units remain distinct', () => {
  assert.equal(formatReading('ram_bytes', 1024 ** 3), '1 GiB')
  assert.equal(formatReading('cpu_pct', 0), '0 %')
  assert.equal(formatReading('energy_j', null), 'unbekannt')
})

test('inference timings are per call and never program timings', () => {
  const rows = measurementRows([
    {
      slot_id: 'A1',
      evaluation: {
        provider: 'ollama',
        inference: [{ ttft_s: 0.25, load_s: 1, tokens_s: 5 }, { ttft_s: 0.5 }],
        ram: { cpu_us: 30 },
      },
    },
    { slot_id: 'B1', evaluation: { provider: 'codex', ram: { cpu_us: 300 } } },
  ])
  assert.equal(rows.length, 3)
  assert.equal(rows[1][3], '0,5 s')
  assert.match(rows[2][1], /Cloud/)
  assert.equal(rows[2][3], 'unbekannt')
})

test('empty logs do not invent calls and both rates use tokens per second', () => {
  assert.deepEqual(
    measurementRows([{ slot_id: 'A', evaluation: { provider: 'ollama', inference: [] } }]),
    []
  )
  assert.equal(formatReading('overall_tokens_s', 2), '2 Tokens/s')
})
