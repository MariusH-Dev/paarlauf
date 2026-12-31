'use strict'
const $ = (selector) => document.querySelector(selector)
const $$ = (selector) => [...document.querySelectorAll(selector)]
const icons = {
  sidebar: 'M5 4h14q3 0 3 3v10q0 3-3 3H5q-3 0-3-3V7q0-3 3-3ZM9 4v16M5 8h1m-1 3h1m-1 3h1',
  lock: 'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2ZM7 10V7a5 5 0 1 1 10 0v3M12 14v3',
  draft: 'M10 3c0 6-2 9-8 9 6 0 8 3 8 9 0-6 2-9 8-9-6 0-8-3-8-9ZM19 2v6m-3-3h6M19 16v5m-2.5-2.5h5',
  diff: 'M3 3h18v18H3zM12 3v18M5.5 12h4m5 0h4m-2-2v4',
  code: 'M7 6l-6 6 6 6M17 6l6 6-6 6M14 4l-4 16',
  copy: 'M9 9h12v12H9zM15 6V3H3v12h3',
  play: 'M6 4l13 8-13 8z',
  folder: 'M2 19V5a1 1 0 0 1 1-1h6l3 3h8a2 2 0 0 1 2 2v2M2 19l3-8h17l-3 9H3z',
  plus: 'M12 5v14M5 12h14',
  close: 'M6 6l12 12M6 18L18 6',
  chart: 'M4 20v-8m8 8V4m8 16V9',
  rows: 'M3 5h18v14H3zM3 10h18M3 15h18M9 5v14',
  list: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  gear: 'M4 7h3m5 0h8M4 17h8m5 0h3M7 4h5v6H7zM12 14h5v6h-5z',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 16v-5m0-4v.5',
  download: 'M4 15v5h16v-5M12 3v12m-5-5 5 5 5-5',
  branch: 'M6 3v12m0 0a3 3 0 1 1 0 6 3 3 0 1 1 0-6Zm12-6a3 3 0 1 1 0-6 3 3 0 1 1 0 6ZM6 15c7 0 12-1 12-6',
  layers: 'M2 8l10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  check: 'M5 12l5 5L20 7',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  up: 'M12 20V4m-6 6 6-6 6 6',
  down: 'M12 4v16m-6-6 6 6 6-6',
}
const icon = (name) =>
  '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="' + icons[name] + '"/></svg>'
for (const el of $$('[data-icon]')) el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon))
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  )
const num = (n, dec = 0) =>
  n == null ? '–' : n.toLocaleString('de-DE', { minimumFractionDigits: dec, maximumFractionDigits: dec })
function budgetLimits(usd, tokens) {
  if (usd !== '' && !Number.isFinite(+usd)) throw Error('Bitte gib einen gültigen USD-Betrag ein.')
  if (tokens !== '' && !Number.isSafeInteger(+tokens))
    throw Error('Bitte gib eine darstellbare ganze Tokenzahl ein.')
  return { usd: usd === '' ? null : +usd, tokens: tokens === '' ? null : +tokens }
}
const money = (n) =>
  n == null ? '–' : n > 0 && n < 0.00005 ? '< 0,0001 $' : num(n, n > 0 && n < 0.1 ? 4 : 2) + ' $'
const seconds = (n) => (n == null ? '–' : num(n, n % 1 ? 2 : 0) + ' s')
const percent = (n) => num(n, Number.isInteger(n) ? 0 : 1) + ' %'
const ratio = (v) => (100 * v.accepted) / v.planned
const average = (v, k) => (v[k] == null || !v.started ? null : v[k] / v.started)
const names = { workflow: 'workflow', model: 'model', cli: 'cli', bundle: 'id' }
const workflows = { direct: 'Direkt', 'test-review': 'Mit Test-Review', 'self-check': 'Mit Selbstprüfung' }
const modelName = (id) =>
  ['sonnet', 'opus', 'fable', 'haiku'].includes(id) ? id[0].toUpperCase() + id.slice(1) : id
const techNames = { c: 'C17', cpp: 'C++17', asm: 'GNU Assembler' }
const isLocal = (id) => ['lmstudio', 'ollama'].includes(id)
const providerName = (id) =>
  ({ 'claude-code': 'Claude Code', codex: 'Codex', pi: 'Pi', lmstudio: 'LM Studio', ollama: 'Ollama' })[id]
const providerId = (v) =>
  isLocal(v.cli)
    ? v.cli
    : /^pi( |$)/i.test(v.cli)
      ? 'pi'
      : /^codex([ -]|$)/i.test(v.cli)
        ? 'codex'
        : 'claude-code'
const pairName = (r) => r.variants.map((v) => providerName(providerId(v))).join(' ↔ ')
const effortName = (v) => (v.config === 'server-default' ? 'Standard' : v.config.replace(/^effort-/, ''))
function liveFactor(report) {
  if (report.factor !== 'model') return report.factor
  return report.variants.every((v) => v.model === report.variants[0].model) ? 'effort' : 'model'
}
const metalDemo = (report) => report?.suite === 'ram-metal-v1'
const soloRun = (report) => report?.factor === 'solo'
const ramDemo = (report) => metalDemo(report) || ['ram-av-v1', 'ram-native-v1'].includes(report?.suite)
const replay = (report) => report?.suite === 'agent-replay-v1'
const crossAgent = (report) =>
  replay(report) ||
  report?.suite === 'stdio-program-v1' ||
  report?.suite === 'agent-function-v1' ||
  (ramDemo(report) && report.variants.some((v) => providerId(v) !== 'claude-code'))
const isLive = (report) => ramDemo(report) || crossAgent(report) || report?.suite === 'claude-function-v1'
const liveTitles = { bundle: 'Kombination', workflow: 'Workflow', model: 'Modell', effort: 'Effort' }
const modelConflict = () => current.attempts?.some((r) => r.evaluation?.model_conflict)
const failedLivePair = () =>
  isLive(current.report) &&
  current.report.variants.some((v) => v.by_status.failed || v.by_status.timeout || v.by_status.cancelled)
const tag = (i, id) => '<span class="tag color' + i + '">' + esc(id) + '</span>'
const entryName = (item) => item.legacy?.task ?? item.report.task_id
const statusName = (row) =>
  ({
    failed: 'Ausführungsfehler',
    timeout: 'Zeitlimit',
    cancelled: 'Abgebrochen',
    completed: row.accepted ? 'Bestanden' : 'Nicht bestanden',
  })[row.status] ?? 'Offen'
const points = (v) => v.accepted + ' von ' + v.planned + ' bestanden'
const privateKey = 'paarlauf'
if (location.hash) {
  sessionStorage.setItem(privateKey, location.hash.slice(1))
  history.replaceState(null, '', '/')
}
let items = [],
  files = [],
  current,
  page = 'compare',
  metric = 'cost_usd',
  selected = 1
async function api(path, body) {
  const response = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET',
    headers: {
      Authorization: 'Bearer ' + sessionStorage.getItem(privateKey),
      'Content-Type': 'application/json',
    },
    body: body ? JSON.stringify(body) : undefined,
  })
  if (response.status === 403) throw Error('Öffne den aktuellen privaten Link aus dem Terminal.')
  if (!response.ok) throw Error((await response.json()).error || 'Die Anfrage ist fehlgeschlagen.')
  return response.json()
}
// The server still validates and consumes the preview atomically. Never retry a submission here.
function previewGuard() {
  const expires = Date.now() + 600000
  return () => Date.now() < expires
}
function error(el, message) {
  $(el).textContent = message
  $(el).hidden = !message
}
function showModal(title, content) {
  $('#modalTitle').textContent = title
  $('#content').replaceChildren()
  if (typeof content === 'string') $('#content').innerHTML = content
  else $('#content').append(content.content.cloneNode(true))
  error('#notice', '')
  $('#modal').showModal()
  $('#modal').scrollTop = 0
}
$('#close').onclick = () => $('#modal').close()
$('#help').onclick = () => {
  if (metalDemo(current?.report)) return showModal('Wie wird gemessen?', metalGuide)
  showModal('Wie wird gemessen?', $('#guide'))
  $('#demoGuide').hidden = current?.source !== 'demo'
  $('#ramGuide').hidden = !ramDemo(current?.report)
  $('#liveGuide').hidden = !isLive(current?.report) || !$('#ramGuide').hidden
  $('#manualGuide').hidden = isLive(current?.report)
}

function list() {
  const all = [...files, ...items]
  const select = $('#experiments')
  const labels = all.map((item) => {
    const type =
      {
        workspace: 'Lokal',
        live: crossAgent(item.report) ? pairName(item.report) : 'Claude',
        store: 'Datenbank',
        demo: 'Demo',
        simulation: 'Simulation',
      }[item.source] ?? item.source
    const info = type ?? (item.legacy ? 'Archiv' : item.plan ? 'Dateien' : 'Bericht')
    return entryName(item) + ' · ' + info + (item.report ? ' · ' + item.report.study_id.slice(-8) : '')
  })
  if (select.length !== all.length || labels.some((s, i) => s !== select.options[i].textContent))
    select.replaceChildren(...labels.map((s, i) => new Option(s, i)))
  select.selectedIndex = all.indexOf(current)
  select.onchange = () => choose(all[select.selectedIndex])
}
function choose(item) {
  window.PLShell?.save()
  current = item
  page = 'compare'
  selected = soloRun(item.report) ? 0 : 1
  metric = crossAgent(item.report) ? 'elapsed_s' : 'cost_usd'
  list()
  if (window.PLShell) return PLShell.picked()
  render()
}
function rowsBySlot() {
  const index = new Map()
  for (const row of current.attempts) {
    if (!index.has(row.slot_id)) index.set(row.slot_id, [])
    index.get(row.slot_id).push(row)
  }
  for (const rows of index.values()) rows.sort((a, b) => a.attempt_no - b.attempt_no)
  return current.plan.slots
    .slice()
    .sort((a, b) => a.position - b.position)
    .map((s) => ({ ...s, rows: index.get(s.id) ?? [] }))
}
function variants() {
  const r = current.report
  return [
    r.variants.find((v) => v.id === r.baseline_id),
    ...r.variants.filter((v) => v.id !== r.baseline_id),
  ]
}
function visibleVariants(vs = variants()) {
  return vs.length === 1 ? vs : [vs[0], vs[selected]]
}
function label(v) {
  if (isLive(current.report)) {
    if (replay(current.report))
      return [
        v.id,
        providerName(providerId(v)),
        v.model,
        v.workflow.startsWith('review') ? 'Mit Review' : 'Direkt',
      ].join(' · ')
    const axis = liveFactor(current.report)
    if (axis === 'bundle' || axis === 'solo')
      return [
        providerName(providerId(v)),
        modelName(v.model),
        v.config !== 'server-default' && effortName(v),
        workflows[v.workflow],
      ]
        .filter(Boolean)
        .join(' · ')
    if (axis === 'effort') return 'Effort ' + effortName(v)
    if (axis === 'model') return modelName(v.model) + ' · ' + effortName(v)
    if (axis === 'workflow') return workflows[v.workflow] ?? v.workflow
  }
  const k = names[current.report.factor]
  return k === 'model' ? v.model + ' · ' + v.config : v[k]
}
function render() {
  renderStudy()
  window.PLShell?.rendered()
}
function renderStudy() {
  const { report: r, legacy: l, plan } = current
  const solo = soloRun(r)
  $('#save').disabled = false
  const demo = r?.origin === 'synthetic'
  $('#origin').textContent = l
    ? 'Archiv'
    : demo && r.suite === 'simulated-review-v1'
      ? 'Simulation'
      : demo
        ? 'Beispieldaten'
        : r.complete
          ? 'Vollständig'
          : 'Unvollständig'
  $('#origin').className = 'badge' + (demo ? ' demo' : '')
  $('#title').textContent = entryName(current)
  const live = isLive(r)
  const meta = l
    ? ['Archiv', l.base, l.model]
    : [
        r.task_class,
        live
          ? r.base.startsWith('inline-')
            ? 'Vorlage · ' + r.base.slice(7, 15)
            : r.base.slice(0, 10)
          : r.base,
        solo ? 'Solo · 1 Durchlauf' : r.variants[0].planned + ' × ' + r.variants.length + ' Durchläufe',
        r.complete ? 'Abgeschlossen' : 'Offen',
      ]
  $('#metadata').innerHTML = meta
    .map(
      (m, i) =>
        '<span>' +
        icon(['layers', 'branch', 'rows', r?.complete ? 'check' : 'clock'][i]) +
        esc(m) +
        '</span>'
    )
    .join('')
  for (const el of $$('nav [data-page]')) {
    if (!window.PLShell && el.dataset.page === 'compare')
      el.lastChild.textContent = solo ? 'Ergebnis' : 'Vergleich'
    el.hidden = el.dataset.page !== 'compare' && !plan
    el.classList.toggle('active', page === el.dataset.page)
    if (page === el.dataset.page) el.setAttribute('aria-current', 'page')
    else el.removeAttribute('aria-current')
    el.onclick = () => {
      page = el.dataset.page
      render()
    }
  }
  $('#add').hidden = !current.editable || !available().length
  $('#simulate span').textContent =
    current.simulation && !current.simulation.saved ? 'Simulation fortsetzen' : 'Simulation starten'
  $('#refresh').textContent = files.includes(current)
    ? 'Dateiansicht'
    : current.source === 'demo'
      ? 'Synthetische Messwerte'
      : 'Automatische Aktualisierung'
  if (l) return legacy(l)
  if (page === 'plan') return planView(plan)
  if (page === 'attempts') return attempts()
  const vs = variants(),
    pair = visibleVariants(vs)
  const selector =
    vs.length > 2
      ? '<label class="choose">Vergleich mit <select id="candidate">' +
        vs
          .slice(1)
          .map(
            (v, i) =>
              '<option value="' +
              (i + 1) +
              '" ' +
              (i + 1 === selected ? 'selected' : '') +
              '>' +
              esc(v.id + ' · ' + label(v)) +
              '</option>'
          )
          .join('') +
        '</select></label>'
      : ''
  $('#view').innerHTML =
    selector +
    (solo ? soloSummary(pair[0]) : live ? liveNote() : '') +
    (r.suite === 'stdio-program-v1' ? programResults(current.attempts) : '') +
    (current.artifacts ? artifactPanel(pair) : '') +
    (live ? qualityPanel(pair) : '') +
    (ramDemo(r) ? '<div id="ramPanel"></div>' : '') +
    (current.simulation ? simulationNote(pair) : '') +
    (!plan
      ? '<aside>Dieser Bericht enthält nur Summen und Kennzahlen. Öffne Plan und Versuche gemeinsam, um einzelne Durchläufe zu prüfen.</aside>'
      : '') +
    (!solo && !r.complete
      ? '<aside>Die Studie ist noch offen. Die Erfolgsquote bezieht sich auf alle geplanten Durchläufe. Differenzen erscheinen nach Abschluss.</aside>'
      : '') +
    (solo
      ? ''
      : '<div class="grid">' + success(pair) + '<section id="chart"></section></div>' + comparison(pair))
  if ($('#candidate'))
    $('#candidate').onchange = (e) => {
      selected = Number(e.target.value)
      render()
    }
  for (const button of $$('#artifacts [data-reveal]')) button.onclick = () => revealArtifact(button)
  for (const button of $$('#artifacts [data-source]'))
    button.onclick = () => openSource(button.dataset.slot, pair)
  if ($('#openDiff')) $('#openDiff').onclick = () => openSource('diff', pair)
  if ($('#qualityExport'))
    $('#qualityExport').onclick = () =>
      downloadJson(
        {
          study_id: current.report.study_id,
          rubric: current.plan.conditions.rubric,
          attempts: current.attempts
            .filter((r) => r.quality)
            .map((r) => ({ slot: r.slot_id, quality: r.quality, judge_cost_usd: r.judge_cost_usd })),
        },
        'paarlauf-code-review.json'
      )
  if (!solo) drawChart(pair)
  if (ramDemo(r)) ramPanel(pair)
}
function qualityPanel(pair) {
  const entries = pair.map((v) => current.attempts?.find((row) => row.slot_id === v.id + '1'))
  const spec = entries.find((row) => row?.quality)?.quality
  if (!spec) return ''
  const states = {
    waiting: 'Ausstehend',
    running: 'Bewertung läuft …',
    missing: 'Keine Lösung',
    invalid: 'Ungültige Bewertung',
    timeout: 'Zeitlimit erreicht',
    failed: 'Prüfmodell nicht verfügbar oder Aufruf fehlgeschlagen',
    cancelled: 'Abgebrochen',
    conflict: 'Prüfmodell hat gewechselt',
    done: 'Unvollständig',
  }
  const cards = entries.map((row, i) => {
    const q = row?.quality
    const compatible =
      q &&
      q.provider === spec.provider &&
      q.model === spec.model &&
      JSON.stringify(q.guidelines) === JSON.stringify(spec.guidelines)
    const headline = !q
      ? 'Ausstehend'
      : !compatible
        ? 'Andere Richtlinien oder Modelle'
        : q.score == null
          ? states[q.status]
          : num(q.score, Number.isInteger(q.score) ? 0 : 1) + ' / 100'
    const usage =
      q?.tokens != null
        ? num(q.tokens) +
          ' Tokens · ' +
          (row.judge_cost_usd == null ? 'Preis unbekannt' : money(row.judge_cost_usd))
        : ''
    return (
      '<div><div class="row">' +
      tag(i, pair[i].id) +
      '<strong>' +
      esc(label(pair[i])) +
      '</strong></div>' +
      '<b>' +
      esc(headline) +
      '</b><small>' +
      esc(usage) +
      '</small></div>'
    )
  })
  const rules = spec.guidelines.map((text, k) => {
    const scores = entries.map((row, i) => {
      const q = row?.quality
      const item =
        q?.provider === spec.provider && q.model === spec.model && q.guidelines[k] === text
          ? q.ratings?.[k]
          : null
      return (
        '<div>' +
        tag(i, pair[i].id) +
        ' <strong>' +
        (item?.score == null ? '–' : num(item.score) + ' / 5') +
        '</strong> ' +
        esc(item?.reason ?? '') +
        '</div>'
      )
    })
    return (
      '<div class="criterion"><strong>' +
      esc(text) +
      '</strong><div class="scorePair">' +
      scores.join('') +
      '</div></div>'
    )
  })
  return (
    '<section id="codeQuality"><div class="row"><h2>Quellcodebewertung</h2><button class="plain" id="qualityExport">' +
    icon('download') +
    'Bewertung</button></div>' +
    '<p class="small">AI-Einschätzung von ' +
    esc(providerName(spec.provider)) +
    ' · ' +
    esc(spec.model) +
    '. Alle Regeln zählen gleich. Nur vollständige Bewertungen ergeben eine Gesamtpunktzahl. Die technischen Tests zählen separat.</p>' +
    '<div class="scorePair totals">' +
    cards.join('') +
    '</div>' +
    rules.join('') +
    '</section>'
  )
}
function artifactTitle(v) {
  return crossAgent(current.report) &&
    current.report.variants.filter((x) => providerId(x) === providerId(v)).length === 1
    ? providerName(providerId(v))
    : label(v)
}
function artifactPanel(pair) {
  const rows = pair.map((v, i) => {
    const slot = v.id + '1',
      name = current.artifacts[slot]
    const row = current.attempts.find((r) => r.slot_id === slot)
    const fallback = {
      'capture.bin': 'Aufnahme · kein Quellcode gespeichert',
      'judgment.json': 'Prüfbericht · kein Quellcode gespeichert',
      'initial.js': 'Erster Entwurf',
      'review.json': 'Review-Test',
    }
    const detail = name
      ? (fallback[name] ?? name)
      : row?.status
        ? 'Keine Datei · ' + statusName(row)
        : 'Noch keine Datei'
    const title = artifactTitle(v)
    const action = (type, symbol, text) =>
      '<button data-' +
      type +
      ' data-slot="' +
      esc(slot) +
      '" aria-label="' +
      esc(v.id + ' · ' + title + ' · ' + name + ' · ' + text) +
      '">' +
      icon(symbol) +
      text +
      '</button>'
    return (
      '<div class="row">' +
      tag(i, v.id) +
      '<div class="file"><strong>' +
      esc(title) +
      '</strong><small>' +
      esc(detail) +
      '</small></div>' +
      '<div class="row fileActions">' +
      (current.sourceSlots?.includes(slot) ? action('source', 'code', 'Quelltext öffnen') : '') +
      (name && current.finder ? action('reveal', 'folder', 'Im Finder zeigen') : '') +
      '</div></div>'
    )
  })
  const diff =
    pair.length === 2 && pair.every((v) => current.sourceSlots?.includes(v.id + '1'))
      ? '<button id="openDiff">' + icon('diff') + 'Code-Diff</button>'
      : ''
  return (
    '<section id="artifacts"><div class="row"><h2>Artefakte</h2><span class="spacer"></span>' +
    diff +
    '</div><div class="files">' +
    rows.join('') +
    '</div><p role="alert" hidden></p></section>'
  )
}
async function revealArtifact(button) {
  const message = $('#artifacts [role=alert]')
  message.hidden = true
  button.disabled = true
  try {
    await api('live/reveal', {
      id: current.report.study_id,
      study: current.studyIndex,
      slot: button.dataset.slot,
    })
  } catch (e) {
    message.textContent = e.message
    message.hidden = false
  } finally {
    button.disabled = false
  }
}
function passedTests(row) {
  const ram = row.evaluation?.ram
  if (ram?.failure)
    return {
      language: 'Sprachangabe fehlt oder ist ungültig',
      formula:
        'Ungültige Formel' + (Number.isInteger(ram.error_line) ? ' · Zeile ' + num(ram.error_line) : ''),
      oversize: 'Größenlimit überschritten',
      build: 'Build fehlgeschlagen',
      runtime: ram.language === 'metal' ? 'GPU-Rendering fehlgeschlagen' : 'Programmfehler',
    }[ram.failure]
  if (ram && ram.bytes > ram.limit) return 'Größenlimit überschritten'
  if (!row.evaluation || row.status !== 'completed' || row.defects == null) return '–'
  const count = row.evaluation.checks
  return count - row.defects + '/' + count
}
function soloSummary(v) {
  const row = current.attempts?.find((r) => r.slot_id === v.id + '1')
  const tests = row ? passedTests(row) : '–'
  const status = row ? statusName(row) : current.report.complete ? points(v) : 'Offen'
  return (
    '<aside class="simulation">' +
    icon('info') +
    '<div><strong>' +
    esc(label(v)) +
    '</strong>' +
    (tests.includes('/')
      ? esc(tests) + ' Prüfungen bestanden'
      : esc(status) + (tests === '–' ? '' : ' · ' + esc(tests))) +
    (modelConflict() ? '<br>Die gemeldete Modell-ID weicht vom gewählten Modell ab.' : '') +
    '</div></aside>' +
    table(
      'Aufwand',
      ['Arbeitszeit', 'Tokens', 'Arbeitskosten', 'Prüfzeit', 'Prüfkosten'],
      [
        [
          seconds(v.work_s),
          num(row?.tokens),
          money(v.work_usd),
          seconds(row?.evaluation?.judge_s),
          money(v.judge_usd),
        ],
      ]
    )
  )
}
function liveNote() {
  const rows = current.attempts ?? []
  const axis = liveFactor(current.report),
    v = current.report.variants[0]
  const cross = crossAgent(current.report)
  const common = replay(current.report)
    ? 'Repository-Agenten'
    : axis === 'bundle'
      ? current.report.variants.every((x) => x.workflow === v.workflow)
        ? workflows[v.workflow]
        : 'Verschiedene Einstellungen'
      : [
          axis !== 'model' && modelName(v.model),
          axis !== 'effort' && 'Effort ' + effortName(v),
          axis !== 'workflow' && (workflows[v.workflow] ?? v.workflow),
        ]
          .filter(Boolean)
          .join(' · ')
  const details = rows
    .filter((r) => r.evaluation)
    .map((r) => {
      const calls = r.evaluation.stages.length
      const passed = passedTests(r)
      return (
        esc(r.slot_id) +
        ' · ' +
        (passed === '–' ? statusName(r) : passed.includes('/') ? passed + ' Tests bestanden' : passed) +
        ' · ' +
        calls +
        (calls === 1 ? ' Modellaufruf' : ' Modellaufrufe')
      )
    })
    .join(' &nbsp; | &nbsp; ')
  const timedOut = current.report.variants
    .filter((v) => v.by_status.timeout)
    .map((v) => esc(v.id))
    .join(' und ')
  const warning = modelConflict()
    ? '<aside class="conflict">Kein gültiger Vergleich. Die gemeldeten Modell-IDs passen nicht zur geplanten Variation. Details stehen unter „Durchläufe“.</aside>'
    : timedOut
      ? '<aside class="conflict">Zeitlimit erreicht · ' +
        timedOut +
        '. Für einen Qualitätsvergleich fehlt die zugehörige Messung.</aside>'
      : failedLivePair()
        ? '<aside class="conflict">Mindestens eine Ausführung ist fehlgeschlagen. Für den Vergleich fehlt eine gültige Messung.</aside>'
        : ''
  return (
    warning +
    '<aside class="simulation">' +
    icon('info') +
    '<div><strong>' +
    (cross ? pairName(current.report) : 'Claude Code') +
    ' · ' +
    esc(common) +
    '</strong>' +
    (details ? details + '<br>' : '') +
    num(v.planned) +
    ' × je Variante. Effort ist die angeforderte Stufe. ' +
    (cross
      ? 'Nur Claude meldet USD-Kosten. Tokenzahlen sind nur bedingt vergleichbar.'
      : 'Die USD-Werte sind Schätzungen zum API-Tarif.') +
    '</div></aside>'
  )
}
function simulationNote([a, b]) {
  let summary = 'Die Simulation ist noch nicht abgeschlossen.'
  if (current.report.complete) {
    if (a.by_status.timeout) summary = 'Das Zeitlimit reicht für keine der beiden Lösungen.'
    else if (b.by_status.timeout)
      summary =
        'B erreicht das Zeitlimit vor der abschließenden Prüfung. Für B fehlt damit die Qualitätsmessung.'
    else if (current.simulation.case === 'minimum')
      summary =
        'A schließt 18-Jährige aus. Der zusätzliche Test in B deckt den Fehler auf. Nach der Korrektur bestehen alle drei Prüfungen.'
    else
      summary =
        'Beide Lösungen schließen den Wert 5 korrekt aus. Das Review kostet 15 zusätzliche Sekunden pro Durchlauf.'
  }
  return (
    '<aside class="simulation">' +
    icon('info') +
    '<div><strong>' +
    summary +
    '</strong>Zeit, Tokens und Kosten sind simuliert. Wiederholungen verwenden dieselben festen Regeln.</div></aside>'
  )
}
function success(pair) {
  const [a, b] = pair
  const delta = ratio(b) - ratio(a)
  const show = current.report.complete
  const info = failedLivePair()
    ? 'Für mindestens eine Variante fehlt eine gültige Messung.'
    : show
      ? delta === 0
        ? 'Beide Varianten haben die gleiche Erfolgsquote.'
        : esc(b.id) +
          ' erreicht ' +
          num(Math.abs(delta), Math.abs(delta) % 1 ? 1 : 0) +
          ' Prozentpunkte ' +
          (delta > 0 ? 'mehr' : 'weniger') +
          ' als ' +
          esc(a.id) +
          '.'
      : 'Gestartet: ' + (a.started + b.started) + ' von ' + (a.planned + b.planned) + ' Durchläufen.'
  return (
    '<section class="success"><div class="row"><h2>Erfolgsquote</h2><span class="small">Bestanden / geplant</span></div>' +
    pair
      .map((v, i) => {
        const bar =
          v.planned <= 30
            ? Array.from(
                { length: v.planned },
                (_, j) => '<i' + (j < v.accepted ? ' class="filled"' : '') + '></i>'
              ).join('')
            : '<progress value="' + v.accepted + '" max="' + v.planned + '"></progress>'
        return (
          '<div class="variant"><div class="row">' +
          tag(i, v.id) +
          '<strong>' +
          esc(label(v)) +
          '</strong><b>' +
          percent(ratio(v)) +
          '</b></div>' +
          '<div aria-hidden="true" class="segments color' +
          i +
          '">' +
          bar +
          '</div>' +
          '<div class="small">' +
          points(v) +
          '</div></div>'
        )
      })
      .join('') +
    '<div class="note">' +
    icon('info') +
    info +
    '</div></section>'
  )
}
const chartTypes = {
  cost_usd: ['Arbeitskosten', 'Kosten', money, '$'],
  elapsed_s: ['Arbeitszeit', 'Zeit', seconds, 's'],
  defects: ['Mängel', 'Mängel', num, ''],
}
function drawChart(pair) {
  const [title, , fmt, unit] = chartTypes[metric]
  const detailed = !!current.plan && pair[0].planned <= 24
  const totalKey = { cost_usd: 'work_usd', elapsed_s: 'work_s', defects: 'defects_total' }[metric]
  const data = pair.map((v) => {
    if (!detailed) return [v.started ? v[totalKey] : null]
    return rowsBySlot()
      .filter((s) => s.variant_id === v.id)
      .sort((a, b) => a.repetition - b.repetition)
      .map((s) => {
        if (metric === 'defects')
          return s.rows.filter((r) => r.status === 'completed').at(-1)?.defects ?? null
        if (!s.rows.length || s.rows.some((r) => r[metric] == null)) return null
        return s.rows.reduce((sum, r) => sum + r[metric], 0)
      })
  })
  $('#chart').innerHTML =
    '<div class="row"><h2>' +
    title +
    (detailed ? ' je Paar' : ' gesamt') +
    '</h2><div class="switch">' +
    Object.entries(chartTypes)
      .map(
        ([k, t]) => '<button aria-pressed="' + (k === metric) + '" value="' + k + '">' + t[1] + '</button>'
      )
      .join('') +
    '</div></div>'
  for (const button of $$('#chart button'))
    button.onclick = () => {
      metric = button.value
      drawChart(pair)
      $('#chart [aria-pressed=true]').focus({ preventScroll: true })
    }
  const values = data.flat().filter((x) => x != null)
  if (!values.length) {
    $('#chart').insertAdjacentHTML(
      'beforeend',
      '<div class="empty">' + icon('chart') + 'Keine Messwerte für diese Ansicht vorhanden.</div>'
    )
    return
  }
  const max = Math.max(...values, 0.01)
  const size = 10 ** Math.floor(Math.log10(max / 4))
  const step = Math.max(metric === 'defects' ? 1 : 0, Math.ceil(max / (4 * size)) * size)
  const n = data[0].length,
    gap = 442 / n,
    w = Math.min(gap * 0.33, 55)
  let svg = '<svg class="bars" viewBox="0 0 500 182" role="img" aria-label="' + title + '">'
  for (let i = 0; i <= 4; i++) {
    const y = 151 - i * 35
    svg +=
      '<text x="44" y="' +
      (y + 4) +
      '" text-anchor="end">' +
      num(i * step, Math.max(0, -Math.floor(Math.log10(step)))) +
      ' ' +
      unit +
      '</text>' +
      '<path d="M53 ' +
      y +
      'h442" stroke="#e8ebf1" stroke-dasharray="' +
      (i ? '3 3' : 'none') +
      '"/>'
  }
  for (let j = 0; j < n; j++) {
    const x = 53 + (j + 0.5) * gap
    svg += '<text x="' + x + '" y="173" text-anchor="middle">' + (detailed ? j + 1 : 'Gesamt') + '</text>'
    for (let i = 0; i < 2; i++) {
      const v = data[i][j],
        h = v == null ? 0 : (140 * v) / (4 * step)
      const tip = esc(
        pair[i].id +
          ' · ' +
          (detailed ? 'Paar ' + (j + 1) : 'Gesamt') +
          ' · ' +
          (v == null ? 'unbekannt' : fmt(v))
      )
      svg +=
        '<g class="color' +
        i +
        '"><title>' +
        tip +
        '</title><rect x="' +
        (x + (i ? 1 : -w - 1)) +
        '" width="' +
        w +
        '" height="' +
        Math.max(h, 2) +
        '" y="' +
        (151 - Math.max(h, 2)) +
        '" fill="' +
        (v == null ? '#cfd6e2' : 'currentColor') +
        '" rx="2"/></g>'
    }
  }
  $('#chart').insertAdjacentHTML(
    'beforeend',
    svg +
      '</svg><div class="legend">' +
      pair
        .map((v, i) => '<span class="color' + i + '">' + esc(v.id + ' · ' + label(v)) + '</span>')
        .join('') +
      (data.flat().includes(null) ? '<span>Unbekannt</span>' : '') +
      '</div>'
  )
}

function delta(a, b, format) {
  if (!current.report.complete || failedLivePair() || a == null || b == null) return '–'
  const diff = b - a
  if (!diff) return '<span class="neutral">Gleich</span>'
  return '<span class="diff">' + icon(diff > 0 ? 'up' : 'down') + format(Math.abs(diff)) + '</span>'
}
function heading(pair) {
  return pair.map((v, i) => '<th>' + tag(i, v.id) + esc(label(v)) + '</th>').join('')
}
function comparison(pair) {
  const metrics = [
    ['Erfolgsquote', ratio, percent, (n) => num(n, n % 1 ? 1 : 0) + ' Pp.'],
    ['Mängel gesamt', (v) => v.defects_total, num],
    ['Arbeitskosten je Start', (v) => average(v, 'work_usd'), money],
    ['Kosten pro Erfolg', (v) => v.work_usd_per_acceptance, money],
    ['Arbeitszeit je Start', (v) => average(v, 'work_s'), seconds],
    ['Gestartete Durchläufe', (v) => v.started, num],
    ['Arbeitskosten gesamt', (v) => v.work_usd, money],
    ['Prüfkosten gesamt', (v) => v.judge_usd, money],
    ['Versuche inkl. Wiederholungen', (v) => v.attempts, num],
    ['Zeitüberschreitungen', (v) => v.by_status.timeout, num],
    ['Ausführungsfehler', (v) => v.by_status.failed, num],
    ['Abgebrochen', (v) => v.by_status.cancelled, num],
    ['Offene Versuche', (v) => v.unresolved, num],
  ]
  if (current.plan)
    metrics.push([
      'Tokens gesamt',
      (v) => {
        const rows = rowsBySlot()
          .filter((s) => s.variant_id === v.id)
          .flatMap((s) => s.rows)
        return !rows.length || rows.some((r) => r.tokens == null)
          ? null
          : rows.reduce((n, r) => n + r.tokens, 0)
      },
      num,
    ])
  if (pair.some((v) => v.recall_samples))
    metrics.push(['Recall (Median)', (v) => v.recall_median, (v) => (v == null ? '–' : percent(100 * v))])
  const body = metrics
    .map(([name, get, format, diffFormat], i) => {
      const values = pair.map(get)
      const samples = i === 1 ? 'defects_samples' : name.startsWith('Recall') ? 'recall_samples' : null
      const partial = samples && pair.some((v) => v[samples] !== v.planned)
      const cells = values
        .map(
          (val, j) =>
            '<td>' +
            format(val) +
            (partial ? ' <small>(' + pair[j][samples] + '/' + pair[j].planned + ' gemessen)</small>' : '') +
            '</td>'
        )
        .join('')
      return (
        '<tr><td>' +
        name +
        '</td>' +
        cells +
        '<td>' +
        (partial ? '–' : delta(...values, diffFormat ?? format)) +
        '</td></tr>'
      )
    })
    .join('')
  return (
    '<section class="table"><div class="row"><h2>Messwerte im Vergleich</h2><span class="small">USD · inkl. aller Versuche</span></div>' +
    '<div class="scroll"><table><thead><tr><th>Messwert</th>' +
    heading(pair) +
    '<th>Änderung gegenüber ' +
    esc(pair[0].id) +
    '</th></tr></thead>' +
    '<tbody>' +
    body +
    '</tbody></table></div><p>– = unbekannt oder nicht vergleichbar. Die Ergebnisse gelten für diese Aufgabe.</p></section>'
  )
}
function table(title, heads, rows) {
  return (
    '<section class="table"><div class="row"><h2>' +
    esc(title) +
    '</h2></div><div class="scroll"><table><thead><tr>' +
    heads.map((s) => '<th>' + esc(s) + '</th>').join('') +
    '</tr></thead><tbody>' +
    rows.map((row) => '<tr>' + row.map((s) => '<td>' + esc(s) + '</td>').join('') + '</tr>').join('') +
    '</tbody></table></div></section>'
  )
}
function attempts() {
  const steps = { implement: 'Lösung', review: 'Test', reproduce: 'Prüflauf', repair: 'Korrektur' }
  const headers = [
    'Pos.',
    soloRun(current.report) ? 'Runde' : 'Paar',
    'Variante',
    'ID',
    'Versuch',
    'Ergebnis',
    'Mängel',
    'Zeit',
    'Tokens',
    'Arbeit',
    'Prüfung',
  ]
  if (current.simulation) headers.push('Abgeschlossene Schritte')
  const live = isLive(current.report)
  if (live)
    headers.push(
      'Tests bestanden',
      'Modellaufrufe',
      'Review-Test',
      'Gemeldetes Modell',
      'Effort angefordert'
    )
  const rows = rowsBySlot().flatMap((s) =>
    (s.rows.length ? s.rows : [{}]).map((r) => {
      const row = [
        s.position,
        s.repetition,
        s.variant_id,
        s.id,
        r.attempt_no ?? '–',
        r.attempt_no ? statusName(r) : 'Ausstehend',
        num(r.defects),
        seconds(r.elapsed_s),
        num(r.tokens),
        money(r.cost_usd),
        money(r.judge_cost_usd),
      ]
      if (current.simulation)
        row.push(current.simulation.steps[s.id]?.map((k) => steps[k]).join(' → ') || '–')
      if (live)
        row.push(
          passedTests(r),
          r.evaluation?.stages.map((k) => steps[k]).join(' → ') || '–',
          r.evaluation?.reproduced == null ? '–' : r.evaluation.reproduced ? 'Abweichung' : 'Bestanden',
          r.evaluation?.models?.join(', ') || '–',
          effortName(current.plan.variants.find((v) => v.id === s.variant_id))
        )
      return row
    })
  )
  $('#view').innerHTML =
    table('Alle Durchläufe', headers, rows) +
    programResults(current.attempts) +
    (live ? PLHardware.evidence(current.attempts, current.report) : '')
}
function planView(p) {
  const b = p.budget,
    c = p.conditions
  const factor = soloRun(p)
    ? 'Solo'
    : crossAgent(p)
      ? pairName(p)
      : isLive(p)
        ? (liveTitles[liveFactor(p)] ?? p.factor)
        : p.factor
  $('#view').innerHTML =
    table(
      soloRun(p) ? 'Modell' : 'Varianten',
      ['ID', 'Workflow', 'Modell', 'Konfiguration', 'CLI'],
      p.variants.map((v) => [
        v.id + (!soloRun(p) && v.id === p.baseline_id ? ' · Basis' : ''),
        v.workflow,
        v.model,
        v.config,
        v.cli,
      ])
    ) +
    table(
      'Versuchsbedingungen',
      ['Feld', 'Wert'],
      [
        ['Studie', p.study_id],
        ['Suite', p.suite],
        ['Faktor', factor],
        ['Startrevision', p.base],
        ['Zeitlimit', b.wall_s == null ? 'Kein Zeitlimit' : seconds(b.wall_s)],
        [
          crossAgent(p) && c.accounting !== 'tokens-only-unpriced-v1'
            ? 'USD-Limit nur für Claude'
            : 'Kostenlimit',
          b.usd == null || c.accounting === 'tokens-only-unpriced-v1' ? 'Kein USD-Limit' : money(b.usd),
        ],
        ['Tokenlimit', b.tokens == null ? 'Kein Tokenlimit' : num(b.tokens)],
        ['Max. Versuche', b.max_attempts],
        ['Umgebung', c.environment],
        ['Werkzeuge', c.tools],
        ['Abrechnung', c.accounting],
        ['Startwert', c.seed],
        ['Aufgabe · SHA-256', c.prompt],
        ['Ausgangsdaten · SHA-256', c.fixtures],
        ['Regeln · SHA-256', c.rubric],
        ['Tests · SHA-256', c.hidden_checks],
      ]
    )
}
function legacy(l) {
  $('#view').innerHTML =
    '<aside>Historische Messung · ' +
    esc(l.scenario) +
    '. Erfolgsquote und fehlende Versuche sind nicht rekonstruierbar.</aside>' +
    table(
      'Workflow-Vergleich',
      ['Workflow', 'Durchläufe', 'Mängel', 'Recall (Median)', 'Kosten (Median)'],
      Object.entries(l.workflows).map(([k, v]) => [
        k,
        v.runs,
        v.defects_total,
        num(v.recall_median, 3),
        money(v.cost_usd_median),
      ])
    )
}

function form(title, template, submit) {
  showModal(title, template)
  const el = $('#content form')
  const button = el.querySelector('button')
  if (template === $('#createForm')) guideStudy(el)
  el.onsubmit = async (event) => {
    event.preventDefault()
    if (button.disabled) return
    button.disabled = true
    try {
      const data = await submit(Object.fromEntries(new FormData(el)))
      if (window.PLShell && data.source) await PLShell.identify([data])
      $('#modal').close()
      choose(data)
      error('#error', '')
    } catch (e) {
      error('#notice', e.message)
    } finally {
      button.disabled = false
    }
  }
  return el
}
$('#simulate').onclick = () => {
  const resume =
    current?.simulation && !current.simulation.saved
      ? {
          case: current.simulation.case,
          pairs: current.plan.slots.length / 2,
          seed: current.plan.conditions.seed,
          wall_s: current.plan.budget.wall_s,
        }
      : null
  const id = resume ? current.report.study_id.slice(4) : crypto.randomUUID().replaceAll('-', '')
  const el = form(
    resume ? 'Simulation fortsetzen' : 'Simulation starten',
    $('#simulationForm'),
    async (d) => {
      const options = resume ?? { case: d.case, pairs: +d.pairs, seed: +d.seed, wall_s: +d.wall_s }
      const item = await api('simulate', { id, ...options })
      items = items.filter((x) => x.source !== 'simulation' || x.report.study_id !== item.report.study_id)
      items.unshift(item)
      return item
    }
  )
  const fields = el.elements
  if (resume) {
    for (const [name, value] of Object.entries(resume)) {
      fields[name].value = value
      fields[name].disabled = true
    }
    el.querySelector('button').textContent = 'Fortsetzen'
  }
  const estimate = () => {
    const wall = Number(fields.wall_s.value),
      runs = 2 * Number(fields.pairs.value)
    $('#estimate').textContent = el.matches(':invalid')
      ? 'Bitte Eingaben prüfen.'
      : runs +
        ' Durchläufe · bis zu ' +
        money(wall * 0.02) +
        ' Arbeit und 0,10 $ Prüfung je Durchlauf. ' +
        'Eine Lösung benötigt 30 simulierte Sekunden, ein Review 15 und eine Korrektur weitere 15.'
  }
  if (!resume) guideSimulation(el)
  el.oninput = estimate
  estimate()
}
$('#open').onclick = () =>
  form(
    'Daten öffnen',
    '<form><p>Wähle einen v1-Bericht, eine ältere Vergleichsdatei oder gemeinsam den Plan und die Versuche aus. Die Dateien werden nur in dieser Sitzung angezeigt.</p>' +
      '<input type="file" name="files" accept=".json" required multiple><button class="primary">Öffnen</button></form>',
    async () => {
      const chosen = [...$('#content input').files]
      if (chosen.length > 2 || chosen.reduce((n, f) => n + f.size, 0) > 8 * 1024 * 1024)
        throw Error('Bitte maximal zwei Dateien und 8 MiB auswählen.')
      const data = await api('open', await Promise.all(chosen.map((f) => f.text())))
      files.unshift(data)
      return data
    }
  )
$('#new').onclick = () =>
  form('Neues Experiment', $('#createForm'), async (d) => {
    if (d.a.trim() === d.b.trim()) throw Error('Bitte zwei verschiedene Workflows angeben.')
    const conditions = {
      tools: d.tools,
      environment: d.environment,
      accounting: d.accounting,
      seed: +d.seed,
    }
    for (const field of ['prompt', 'fixtures', 'rubric', 'hidden_checks']) {
      if (d[field].size > 64 * 1024 * 1024) throw Error('Bitte Dateien bis 64 MiB auswählen.')
      const hash = await crypto.subtle.digest('SHA-256', await d[field].arrayBuffer())
      conditions[field] = [...new Uint8Array(hash)].map((n) => n.toString(16).padStart(2, '0')).join('')
    }
    const data = await api('create', {
      schema_version: 1,
      origin: 'local',
      suite: 'review-v1',
      task_id: d.task_id,
      base: d.base,
      task_class: d.task_class,
      factor: 'workflow',
      baseline_id: 'A',
      conditions,
      pairs: +d.pairs,
      budget: { ...budgetLimits(d.usd, d.tokens), wall_s: +d.wall_s, max_attempts: +d.max_attempts },
      variants: ['A', 'B'].map((id) => ({
        id,
        workflow: d[id.toLowerCase()],
        model: d.model,
        cli: d.cli,
        config: d.config,
      })),
    })
    items.unshift(data)
    return data
  })
function available() {
  return rowsBySlot().filter(
    (s) =>
      s.rows.length < current.plan.budget.max_attempts &&
      (!s.rows.length || (s.rows.at(-1).status && !s.rows.at(-1).accepted))
  )
}
$('#add').onclick = () => {
  const item = current
  const el = form('Ergebnis erfassen', $('#recordForm'), async (d) => {
    const payload = {
      id: item.editable,
      revision: item.report.report_id,
      slot: d.slot,
      outcome: d.outcome,
      started_at: new Date(d.start).toISOString(),
      ended_at: new Date(d.end).toISOString(),
    }
    for (const k of ['elapsed_s', 'tokens', 'cost_usd', 'judge_cost_usd', 'recall', 'defects'])
      payload[k] = d[k] ? Number(d[k]) : null
    if (payload.started_at > payload.ended_at) throw Error('Das Ende muss nach oder auf dem Beginn liegen.')
    try {
      const data = await api('record', payload)
      items[items.indexOf(item)] = data
      return data
    } catch {
      throw Error(
        'Speichern fehlgeschlagen. Prüfe Zeitangaben und Restbudget. Bei zwischenzeitlichen Änderungen schließe das Formular und aktualisiere die Ansicht.'
      )
    }
  })
  for (const s of available()) {
    const v = item.plan.variants.find((v) => v.id === s.variant_id)
    el.elements.slot.add(new Option(s.id + ' · ' + v.workflow + ' · Versuch ' + (s.rows.length + 1), s.id))
  }
  el.elements.recall.closest('label').hidden = item.report.task_class !== 'handoff'
}
$('#save').onclick = () =>
  downloadJson(
    current.report ?? current.legacy,
    current.report ? 'paarlauf-report.json' : 'paarlauf-legacy-summary.json'
  )
function downloadJson(data, name) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}
let loading = false,
  followId
async function refresh() {
  if (loading || $('#modal').open || (document.hidden && current)) return
  loading = true
  try {
    const next = await api('studies')
    await window.PLShell?.identify(next)
    if ($('#modal').open) return
    const index = items.indexOf(current)
    const same =
      items[index] &&
      next.find((x) => x.report.study_id === current.report.study_id && x.source === current.source)
    const unchanged =
      same?.report.report_id === current?.report?.report_id &&
      same?.simulation?.saved === current?.simulation?.saved &&
      JSON.stringify(same?.artifacts) === JSON.stringify(current?.artifacts) &&
      JSON.stringify(same?.artifactFiles) === JSON.stringify(current?.artifactFiles)
    items = next
    const follow = items.find((x) => x.source === 'live' && x.report.study_id === followId)
    if (follow && !window.PLShell) {
      followId = null
      choose(follow)
    } else if (!current) choose(items[0])
    else if (index >= 0 && !same) {
      choose(items[0])
      window.PLShell?.unavailable()
    } else {
      if (same) {
        current = same
        if (selected >= same.report.variants.length) selected = soloRun(same.report) ? 0 : 1
      }
      list()
      if (same && !unchanged) render()
    }
    error('#error', '')
  } catch (e) {
    error(
      '#error',
      e instanceof TypeError ? 'Lokaler Server nicht erreichbar. Starte die UI erneut.' : e.message
    )
  } finally {
    loading = false
  }
}
window.addEventListener('DOMContentLoaded', refresh)
setInterval(refresh, 5000)
