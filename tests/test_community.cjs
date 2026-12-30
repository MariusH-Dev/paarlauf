const { test } = require('node:test')
const assert = require('node:assert/strict')
const sharing = require('../paarlauf/web/community.js')
test('Filenames are never manifest inputs', () => {
  const values = {
    id: ' pack ',
    title: 'Public',
    version: '1.0.0',
    license: 'MIT',
    author: ' ',
    file: '/private/user',
  }
  assert.deepEqual(sharing.manifest(values), {
    id: 'pack',
    title: 'Public',
    version: '1.0.0',
    license: 'MIT',
  })
})
test('Portable file and collection caps are independent', () => {
  assert.ok(sharing.acceptable([{ size: 100 }]))
  assert.ok(!sharing.acceptable([]))
  assert.ok(!sharing.acceptable([{ size: 256 * 1024 + 1 }]))
  assert.ok(!sharing.acceptable(Array(17).fill({ size: 256 * 1024 })))
  assert.ok(!sharing.acceptable(Array(101).fill({ size: 5 })))
})
test('Missing measurements are explicit in the public preview', () => {
  const text = sharing.result({ id: 'B', rank: null, planned: 3, accepted: 1, work_usd: null, work_s: 5 })
  assert.match(text, /1 von 3/)
  assert.match(text, /unbekannt/)
  assert.match(text, /ohne Rang/)
})
