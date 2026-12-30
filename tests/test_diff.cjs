const test = require('node:test')
const assert = require('node:assert/strict')
const { lineDiff } = require('../paarlauf/web/diff.js')

test('a change block aligns replacements, additions and removals', () => {
  const { rows, changes, added, removed } = lineDiff(
    ['first', 'old', 'same', 'last'],
    ['first', 'new', 'extra', 'same']
  )
  assert.deepEqual(
    rows.map((r) => [r.a, r.b, r.changed]),
    [
      [0, 0, false],
      [1, 1, true],
      [null, 2, true],
      [2, 3, false],
      [3, null, true],
    ]
  )
  assert.deepEqual(changes, [1, 4])
  assert.deepEqual([added, removed], [2, 2])
})

test('repeated lines, whitespace and empty files round trip', () => {
  for (const a of [[], ['a', 'b', 'b', ''], ['a', ' a'], ['', 'b'], ['<b>']]) {
    for (const b of [a, [], ['b', 'b', 'a', ''], ['a', 'b'], ['<br>']]) {
      const { rows, changes } = lineDiff(a, b)
      assert.deepEqual(
        rows.filter((r) => r.a != null).map((r) => a[r.a]),
        a
      )
      assert.deepEqual(
        rows.filter((r) => r.b != null).map((r) => b[r.b]),
        b
      )
      for (const row of rows.filter((r) => !r.changed)) assert.equal(a[row.a], b[row.b])
      assert.equal(!changes.length, JSON.stringify(a) === JSON.stringify(b))
    }
  }
})

test('bounds work on large unrelated inputs and trims unchanged ranges', () => {
  const lines = Array(5000).fill('x')
  assert.throws(() => lineDiff(lines, Array(5000).fill('y')), RangeError)
  assert.deepEqual(lineDiff([...lines, 'a', ...lines], [...lines, 'b', ...lines]).changes, [5000])
})
