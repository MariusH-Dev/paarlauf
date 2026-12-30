'use strict'

// Escape both unmatched text and complete tokens. Never interpret file contents as markup.
function highlightLine(line) {
  if (line.length > 2000) return esc(line)
  const pattern =
    /\/\/.*|\/\*.*?\*\/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b(?:const|static|int|void|float|double|short|char|unsigned|long|auto|function|var|let|if|else|for|while|return|struct|class|break|continue|case|switch|true|false|null|size_t|mov|add|sub|ret|cmp|ldr|str)\b|\b(?:0x[\da-fA-F]+|\d+(?:\.\d+)?f?)\b/g
  let html = '',
    last = 0
  for (const match of line.matchAll(pattern)) {
    const value = match[0],
      type = value.startsWith('/')
        ? 'comment'
        : /^["']/.test(value)
          ? 'string'
          : /^\d/.test(value)
            ? 'number'
            : 'keyword'
    html += esc(line.slice(last, match.index)) + '<i class="' + type + '">' + esc(value) + '</i>'
    last = match.index + value.length
  }
  return html + esc(line.slice(last))
}

function openSource(slot, pair) {
  const study = current.studyIndex,
    id = current.report.study_id
  const files = pair.map((v) => {
    const slot = current.plan.slots.find((s) => s.variant_id === v.id && s.repetition === 1)?.id
    return {
      slot,
      variant: v.id,
      label: v.id + ' · ' + artifactTitle(v),
      name: current.artifacts[slot],
      names: current.artifactFiles?.[slot] ?? [],
      read: async (name) => (await api('live/file', { id, study, slot, name })).text,
    }
  })
  openExplorer(sourceGroups(files), slot)
}

// Each action retains its own immutable file descriptors and reader. Never
// resolve an already open explorer against a newly selected study or pair.
function sourceGroups(files) {
  const groups = []
  if (
    files.length === 2 &&
    files.every((f) => f.name?.startsWith('solution.') && f.names.includes(f.name))
  ) {
    const title = 'Code-Diff ' + files.map((f) => f.variant ?? f.label).join(' ↔ ')
    groups.push({ entries: [{ key: 'diff', title, files }] })
  }
  for (const file of files) {
    if (!file.names.length) continue
    const entries = file.names.map((name) => ({
      key: name === file.name ? file.slot : JSON.stringify([file.slot, name]),
      title: name,
      files: [{ ...file, name }],
    }))
    if (file.names.includes('initial.js') && file.name === 'solution.js') {
      entries.push({
        key: JSON.stringify([file.slot, 'diff']),
        title: 'Entwurf ↔ Lösung',
        files: [{ ...file, name: 'initial.js' }, file],
      })
    }
    groups.push({ label: file.label, entries })
  }
  return groups
}

function openExplorer(groups, initial, onSelect = () => {}) {
  showModal('Code-Explorer', $('#explorerTemplate'))
  const reader = $('#sourceReader'),
    tree = $('#fileTree'),
    body = $('#codeScroll'),
    meta = reader.querySelector('.sourceMeta')
  const copy = $('#copySource'),
    toggle = $('#treeToggle'),
    nav = $('#changeNav'),
    modes = $('#diffViews')
  const narrow = matchMedia('(max-width: 760px)')
  let layout = narrow.matches ? 'inline' : 'split',
    generation = 0,
    active,
    contents = [],
    diff,
    position = 0
  let manualLayout = false,
    manualTree = false
  const cache = new Map()
  function setTree(open) {
    tree.hidden = !open
    toggle.setAttribute('aria-expanded', open)
  }
  function fitWindow() {
    if (!manualTree && active) setTree(!narrow.matches)
    if (manualLayout) return
    layout = narrow.matches ? 'inline' : 'split'
    if (diff) drawDiff()
  }
  narrow.addEventListener('change', fitWindow)
  setTree(!narrow.matches)
  toggle.insertAdjacentHTML('afterbegin', icon('folder'))
  toggle.onclick = () => {
    manualTree = true
    setTree(tree.hidden)
  }
  $('#prevChange').innerHTML = icon('up')
  $('#nextChange').innerHTML = icon('down')
  copy.insertAdjacentHTML('afterbegin', icon('copy'))
  function navigationButton(parent, entry) {
    const { title, files } = entry
    const kind = files.length === 2 ? 'diff' : title.endsWith('.json') ? 'list' : 'code'
    const button = document.createElement('button')
    button.innerHTML = icon(kind) + esc(title)
    if (files.length === 1 && entry.key === files[0].slot) button.dataset.slot = files[0].slot
    button.onclick = () => {
      onSelect(entry.key)
      select(button, files)
    }
    parent.append(button)
    return button
  }
  let first
  for (const group of groups) {
    let parent = tree
    if (group.label) {
      parent = document.createElement('details')
      parent.open = true
      const heading = document.createElement('summary')
      heading.textContent = group.label
      parent.append(heading)
      tree.append(parent)
    }
    for (const entry of group.entries) {
      const button = navigationButton(parent, entry)
      if (entry.key === initial) first = button
    }
  }
  async function load(file) {
    const key = file.read ? JSON.stringify([file.slot, file.name]) : file
    if (!cache.has(key)) {
      const text = file.read ? await file.read(file.name) : file.text
      const lines = text === '' ? [] : text.split('\n', 24001)
      cache.set(key, { ...file, text, lines, bytes: new Blob([text]).size })
    }
    return cache.get(key)
  }
  async function select(button, selection) {
    const token = ++generation
    if (active) active.removeAttribute('aria-current')
    active = button
    active.setAttribute('aria-current', 'true')
    if (narrow.matches) {
      manualTree = false
      setTree(false)
    }
    diff = null
    position = 0
    nav.hidden = modes.hidden = copy.hidden = true
    copy.lastChild.textContent = 'Kopieren'
    error('#notice', '')
    meta.classList.remove('compared')
    meta.textContent = 'Wird geladen …'
    body.replaceChildren()
    try {
      const data = await Promise.all(selection.map(load))
      if (token !== generation || !reader.isConnected) return
      contents = data
      if (data.length === 2) {
        diff = lineDiff(data[0].lines, data[1].lines)
        drawDiff()
      } else drawSingle(data[0])
    } catch (e) {
      if (token !== generation || !reader.isConnected) return
      meta.textContent = 'Nicht verfügbar'
      body.textContent = e.message
    }
  }
  function fileHeader(f) {
    return '<div><b>' + esc(f.label) + '</b><strong>' + esc(f.name) + '</strong></div>'
  }
  function drawSingle(file) {
    copy.hidden = copy.disabled = false
    const { lines, text, bytes } = file
    const count =
      lines.length > 24000 ? '' : num(lines.length) + (lines.length === 1 ? ' Zeile' : ' Zeilen') + ' · '
    meta.innerHTML = fileHeader(file) + '<span>' + count + num(bytes) + ' B</span>'
    const code = document.createElement('code')
    if (lines.length > 10000) code.textContent = text
    else code.innerHTML = lines.map((line, i) => cell(file, i, '')).join('')
    body.replaceChildren(code)
    body.scrollTo(0, 0)
  }
  function cell(file, index, kind) {
    if (index === null) return '<span class="codeLine gap" aria-hidden="true"></span>'
    const text = file.lines[index]
    const formatted = file.bytes > 160000 ? esc(text) : highlightLine(text)
    const marker = kind === 'removed' ? '−' : kind === 'added' ? '+' : ''
    return (
      '<span class="codeLine ' +
      kind +
      '" data-number="' +
      (index + 1) +
      '" data-sign="' +
      marker +
      '">' +
      formatted +
      '</span>'
    )
  }
  function drawDiff() {
    const { rows, changes } = diff
    const [a, b] = contents
    modes.hidden = nav.hidden = false
    for (const button of modes.querySelectorAll('button'))
      button.setAttribute('aria-pressed', button.dataset.layout === layout)
    const changed = changes.length > 0
    $('#prevChange').disabled = $('#nextChange').disabled = !changed
    meta.innerHTML = fileHeader(a) + fileHeader(b)
    meta.classList.add('compared')
    const lines = [],
      starts = []
    for (let i = 0; i < rows.length;) {
      if (i === changes[starts.length]) starts.push(lines.length)
      const r = rows[i]
      if (layout === 'split') {
        lines.push(
          '<div class="aligned">' +
            cell(a, r.a, r.changed ? 'removed' : '') +
            cell(b, r.b, r.changed ? 'added' : '') +
            '</div>'
        )
        i++
      } else if (!r.changed) {
        lines.push(cell(b, r.b, ''))
        i++
      } else {
        const start = i
        while (i < rows.length && rows[i].changed) i++
        for (let j = start; j < i; j++) if (rows[j].a != null) lines.push(cell(a, rows[j].a, 'removed'))
        for (let j = start; j < i; j++) if (rows[j].b != null) lines.push(cell(b, rows[j].b, 'added'))
      }
    }
    body.innerHTML = '<code>' + lines.join('') + '</code>'
    body.scrollTo(0, 0)
    $('#changePosition').textContent = changed ? '' : 'Dateien identisch'
    if (changed) {
      const nodes = body.firstChild.children
      diff.targets = starts.map((index) => nodes[index])
      jump(0)
    }
  }
  function jump(direction) {
    if (!diff?.changes.length) return
    const { targets, added, removed } = diff
    targets[position].classList.remove('focusedChange')
    position = (position + direction + targets.length) % targets.length
    const target = targets[position]
    target.classList.add('focusedChange')
    body.scrollTop = target.offsetTop - 48
    $('#changePosition').innerHTML =
      '<b>−' +
      num(removed) +
      '</b><b>+' +
      num(added) +
      '</b> ' +
      num(position + 1) +
      ' / ' +
      num(targets.length)
  }
  $('#prevChange').onclick = () => jump(-1)
  $('#nextChange').onclick = () => jump(1)
  for (const button of modes.querySelectorAll('button'))
    button.onclick = () => {
      manualLayout = true
      layout = button.dataset.layout
      drawDiff()
    }
  copy.onclick = async () => {
    const token = generation
    try {
      await navigator.clipboard.writeText(contents[0].text)
      if (token === generation) copy.lastChild.textContent = 'Kopiert'
    } catch {
      if (token === generation && reader.isConnected)
        error('#notice', 'Bitte markiere und kopiere den Quelltext manuell.')
    }
  }
  $('#modal').addEventListener(
    'close',
    () => {
      generation++
      narrow.removeEventListener('change', fitWindow)
      reader.remove()
    },
    { once: true }
  )
  if (first) first.click()
  else {
    nav.hidden = modes.hidden = copy.hidden = true
    meta.textContent = 'Kein eindeutiges Artefakt für diesen Versuch'
    setTree(true)
  }
}

if (typeof module !== 'undefined') module.exports = { sourceGroups }
