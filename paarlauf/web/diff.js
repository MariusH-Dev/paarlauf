'use strict'

// Exact line alignment by longest common subsequence. Trim identical ends and
// bound both the alignment table and the number of rows sent to the DOM.
function lineDiff(a, b) {
  const tooLarge = () =>
    new RangeError('Für den direkten Diff sind die Dateien zu groß. Öffne sie einzeln im Explorer.')
  if (a.length + b.length > 24000) throw tooLarge()
  const rows = [],
    changes = []
  let left = 0,
    right = 0,
    endA = a.length,
    endB = b.length,
    added = 0,
    removed = 0
  function equal() {
    rows.push({ a: left++, b: right++, changed: false })
  }
  while (left < endA && right < endB && a[left] === b[right]) equal()
  while (endA > left && endB > right && a[endA - 1] === b[endB - 1]) {
    endA--
    endB--
  }
  const width = endB - right + 1,
    size = (endA - left + 1) * width
  if (size > 8000000) throw tooLarge()
  const lengths = new Uint16Array(size)
  const start = left
  const at = (i, j) => (i - start) * width + j - start
  // Intern long lines so repeated comparisons are constant time.
  const ids = new Map()
  function intern(line) {
    if (!ids.has(line)) ids.set(line, ids.size)
    return ids.get(line)
  }
  const x = a.map(intern),
    y = b.map(intern)
  for (let i = endA - 1; i >= start; i--) {
    for (let j = endB - 1; j >= start; j--) {
      const k = at(i, j)
      lengths[k] = x[i] === y[j] ? 1 + lengths[k + width + 1] : Math.max(lengths[k + width], lengths[k + 1])
    }
  }
  while (left < endA || right < endB) {
    if (left < endA && right < endB && x[left] === y[right]) {
      equal()
      continue
    }
    const fromA = left,
      fromB = right
    while (left < endA && right < endB && x[left] !== y[right]) {
      const k = at(left, right)
      if (lengths[k + width] >= lengths[k + 1]) left++
      else right++
    }
    if (left === endA || right === endB) {
      left = endA
      right = endB
    }
    changes.push(rows.length)
    removed += left - fromA
    added += right - fromB
    for (let i = fromA, j = fromB; i < left || j < right; i++, j++) {
      rows.push({ a: i < left ? i : null, b: j < right ? j : null, changed: true })
    }
  }
  while (left < a.length) equal()
  return { rows, changes, added, removed }
}

if (typeof module !== 'undefined') module.exports = { lineDiff }
