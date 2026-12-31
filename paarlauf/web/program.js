'use strict'

const programLanguages = { python: 'Python 3', c: 'C17', cpp: 'C++17', js: 'JavaScript · Node.js' }
const programStatus = {
  ok: 'Bestanden',
  mismatch: 'Ausgabe weicht ab',
  build: 'Kompilierung fehlgeschlagen',
  runtime: 'Programmfehler',
  output: 'Ausgabe ungültig oder zu groß',
  timeout: 'Zeitlimit überschritten',
  language: 'Sprachangabe fehlt oder ist unzulässig',
  size: 'Quelltext ungültig oder größer als 16 KiB',
}

function programDefaults(goal) {
  if (goal === 2)
    return ['lmstudio', 'ollama'].map((cli) => ({
      cli,
      model: '',
      effort: 'server-default',
      workflow: 'direct',
    }))
  const base = { cli: 'claude-code', model: 'sonnet', effort: 'medium', workflow: 'direct' }
  const change = { 0: { effort: 'high' }, 1: { model: 'opus' }, 3: { workflow: 'self-check' } }
  return [base, { ...base, ...(change[goal] ?? { cli: 'codex', model: 'gpt-6-sol' }) }]
}

function programContender(side, saved) {
  const row = $('#program' + side)
  row.innerHTML =
    '<legend>Variante ' +
    side +
    '</legend>' +
    '<label>Anbieter<select name="provider' +
    side +
    '"></select></label>' +
    '<label>Modell<select name="choice' +
    side +
    '"></select><input maxlength="256" name="model' +
    side +
    '" aria-label="Eigene Modell-ID ' +
    side +
    '"></label>' +
    '<label>Effort<select name="effort' +
    side +
    '"></select></label>' +
    '<label>Workflow<select name="workflow' +
    side +
    '"><option value="direct">Direkt</option><option value="self-check">Mit Selbstprüfung</option></select></label>' +
    '<small class="wide" role="status"></small>'
  const [provider, choice, effort, workflow] = row.querySelectorAll('select')
  const model = row.querySelector('input'),
    hint = row.querySelector('small')
  const selected = () => (choice.value === 'custom' ? model.value.trim() : choice.value)
  function select() {
    model.hidden = choice.value !== 'custom'
    model.required = !model.hidden
  }
  choice.onchange = select
  function options(ids, value) {
    choice.replaceChildren(
      ...ids.filter((s) => s !== 'custom').map((key) => new Option(key, key)),
      new Option('Eigene Modell-ID', 'custom')
    )
    choice.value = value && ids.includes(value) ? value : 'custom'
    model.value = choice.value === 'custom' ? value : ''
    select()
  }
  for (const key of ['claude-code', 'codex', 'lmstudio', 'ollama', 'pi'])
    provider.add(new Option(providerName(key), key))
  provider.value = saved.cli
  workflow.value = saved.workflow
  let serial = 0
  async function load(initial) {
    const id = provider.value,
      token = ++serial
    const account = ['claude-code', 'codex'].includes(id)
    const levels = account
      ? ['low', 'medium', 'high', 'xhigh', ...(id === 'codex' ? [] : ['max'])]
      : ['server-default']
    effort.replaceChildren(...levels.map((key) => new Option(account ? key : 'Standard', key)))
    effort.value = initial?.effort ?? (account ? 'medium' : 'server-default')
    model.placeholder = id === 'pi' ? 'Anbieter/Modell' : 'Modell wählen oder ID eingeben'
    const current = initial?.model ?? { 'claude-code': 'sonnet', codex: 'gpt-6-sol' }[id] ?? ''
    options(current ? [current] : [], current)
    if (id === 'pi') {
      hint.textContent = 'Pi nutzt das eingerichtete Anbieterkonto.'
      return
    }
    let ids = ['sonnet', 'opus', 'haiku', 'fable']
    if (id !== 'claude-code') {
      hint.textContent = 'Modellliste wird geladen …'
      try {
        ids = (await api('live/models', { provider: id })).models
      } catch {
        ids = []
      }
      if (token !== serial || !row.isConnected) return
    }
    const value = selected()
    options(ids, initial?.model === '' ? value : value || (isLocal(id) ? (ids[0] ?? '') : ''))
    hint.textContent = isLocal(id)
      ? ids.length
        ? 'Lokale Modelle im Auswahlfeld verfügbar. Weiterleitung am Server prüfen.'
        : 'Kein lokales Modell gefunden. Prüfe Server und Modell-ID.'
      : 'Die CLI nutzt dein angemeldetes Konto.'
  }
  provider.onchange = () => load()
  load(saved)
  return () => ({ cli: provider.value, model: selected(), effort: effort.value, workflow: workflow.value })
}

function programEditor(form, template, enabled, onChange) {
  const f = form.elements
  const task = $('#taskPage'),
    compare = $('#comparePage'),
    settings = $('#settings')
  const title = f.name.closest('label'),
    brief = f.task.closest('label')
  f.task.placeholder =
    'Wie liest das Programm die Eingabe? Was soll es ausgeben? Welche Grenzfälle gibt es?'
  f.name.placeholder = 'z. B. Zahlen verdoppeln'
  task.replaceChildren($('#programForm').content.cloneNode(true))
  $('#programBrief').append(title, brief)
  // Reuse the pair editor's work budgets, independent reviewer and approval step.
  for (const field of settings.querySelectorAll('[data-axis],#localInfo,#strategies')) field.remove()
  settings.querySelector('legend').className = ''
  settings.querySelector('legend').textContent = 'Modellbudget je Variante'
  $('#usdLabel').textContent = 'USD nur für Claude · optional'
  const grade = $('#qualityConfig')
  compare.replaceChildren($('#programModels'), settings, grade, $('#programConsent'))
  const goal = window.PLShell?.goal() ?? 4
  const initial = template?.contenders ?? programDefaults(goal)
  const variants = ['A', 'B'].map((side, i) => programContender(side, initial[i]))
  const languageFields = [...form.querySelectorAll('[name=language]')]
  const languages = () => languageFields.filter((el) => el.checked).map((el) => el.value)
  function updateLanguages() {
    const choices = languages(),
      previous = f.refLanguage.value
    languageFields[0].setCustomValidity(choices.length ? '' : 'Wähle mindestens eine Sprache.')
    f.refLanguage.replaceChildren(...choices.map((k) => new Option(programLanguages[k], k)))
    if (choices.includes(previous)) f.refLanguage.value = previous
  }
  for (const box of languageFields) box.onchange = updateLanguages
  updateLanguages()
  const cases = $('#programCases')
  function changed() {
    form.dispatchEvent(new Event('input', { bubbles: true }))
  }
  function updateCases() {
    const cards = [...cases.children]
    let points = 0
    cards.forEach((card, index) => {
      card.querySelector('b').textContent = 'Test ' + (index + 1)
      card.querySelector('button').hidden = cards.length === 1
      points += +card.querySelector('[name=caseWeight]').value
    })
    $('#programPoints').textContent = cards.length + ' / 8 Tests · ' + num(points) + ' Punkte'
    $('#programAdd').disabled = cards.length >= 8
  }
  function addCase(data = {}) {
    const card = $('#programCase').content.firstElementChild.cloneNode(true)
    for (const key of ['label', 'input', 'expected', 'weight']) {
      const field = card.querySelector('[name=case' + key[0].toUpperCase() + key.slice(1) + ']')
      field.value = data[key] ?? (key === 'weight' ? 1 : '')
    }
    card.querySelector('button').onclick = () => {
      card.remove()
      updateCases()
      changed()
    }
    card.oninput = updateCases
    cases.append(card)
    updateCases()
    return card
  }
  $('#programAdd').onclick = () => {
    addCase().querySelector('input').focus()
    changed()
  }
  function apply(data) {
    f.name.value = data.name
    f.task.value = data.task
    const spec = data.program
    for (const box of languageFields) box.checked = spec.languages.includes(box.value)
    updateLanguages()
    for (const key of ['cpus', 'memory_mib', 'seconds']) f[key].value = spec.limits[key]
    f.refLanguage.value = spec.reference.language
    f.reference.value = spec.reference.source
    f.sampleInput.value = data.example.input
    f.sampleExpected.value = data.example.expected
    cases.replaceChildren()
    data.checks.forEach(addCase)
    if (data.guidelines) f.guidelines.value = data.guidelines.join('\n')
  }
  $('#programSample').onclick = () => {
    if (
      (f.task.value || f.name.value || f.reference.value) &&
      !window.confirm('Aufgabe, Umgebung, Beispiel, Referenz und Tests durch das Beispiel ersetzen?')
    )
      return
    apply({
      name: 'Zahlen verdoppeln',
      task: 'Lies eine ganze Zahl zwischen −1000 und 1000 und gib das Doppelte als ganze Zahl aus.',
      example: { input: '2\n', expected: '4' },
      program: {
        languages: Object.keys(programLanguages),
        limits: { cpus: 1, memory_mib: 256, seconds: 5 },
        reference: { language: 'python', source: 'print(2 * int(input()))' },
      },
      checks: [
        { label: 'Negative Zahl', input: '-3\n', expected: '-6', weight: 3 },
        { label: 'Null', input: '0\n', expected: '0', weight: 1 },
      ],
    })
    changed()
  }
  if (template) {
    apply({ ...template, example: JSON.parse(template.source), checks: JSON.parse(template.checks) })
    for (const key of ['wall_s', 'usd', 'tokens', 'seed'])
      if (Object.hasOwn(template, key)) f[key].value = template[key] ?? ''
  } else addCase()
  function configuration() {
    const example = { input: f.sampleInput.value, expected: f.sampleExpected.value }
    const checks = [...cases.children].map((card) => {
      const get = (name) => card.querySelector('[name=case' + name + ']').value
      return {
        label: get('Label').trim(),
        input: get('Input'),
        expected: get('Expected'),
        weight: +get('Weight'),
      }
    })
    if (
      checks.some((c) => !c.label) ||
      new Set(checks.map((c) => c.label.toLowerCase())).size !== checks.length
    )
      throw Error('Gib jedem Kriterium einen eigenen Namen.')
    if (new Set([example, ...checks].map((c) => c.input)).size !== checks.length + 1)
      throw Error('Verwende für Beispiel und verdeckte Tests jeweils unterschiedliche Eingaben.')
    const bytes = (value) => new TextEncoder().encode(value).length
    if ([example, ...checks].some((c) => bytes(c.input) > 2048 || bytes(c.expected) > 2048))
      throw Error('Eingaben und Ausgaben dürfen je höchstens 2 KiB groß sein.')
    if (!f.reference.value.trim() || bytes(f.reference.value) > 16384)
      throw Error('Gib eine vollständige Referenzlösung bis 16 KiB ein.')
    const contenders = variants.map((get) => get())
    for (const v of contenders) {
      if (!v.model) throw Error('Gib für beide Varianten ein Modell an.')
      if (v.cli === 'pi' && !v.model.includes('/')) throw Error('Pi benötigt Anbieter/Modell-ID.')
      if (isLocal(v.cli) && /(:cloud|-cloud)$/i.test(v.model))
        throw Error('Wähle ein lokal installiertes Modell.')
    }
    if (JSON.stringify(contenders[0]).toLowerCase() === JSON.stringify(contenders[1]).toLowerCase())
      throw Error('Wähle unterschiedliche Modelle, Anbieter, Workflows oder Effort-Stufen.')
    return {
      repo: null,
      name: f.name.value.trim(),
      task: f.task.value,
      source: JSON.stringify(example),
      checks: JSON.stringify(checks),
      program: {
        languages: languages(),
        limits: { cpus: +f.cpus.value, memory_mib: +f.memory_mib.value, seconds: +f.seconds.value },
        reference: { language: f.refLanguage.value, source: f.reference.value },
      },
      contenders,
    }
  }
  async function preview(data) {
    if (!f.prove.checked) throw Error('Bestätige die lokale Prüfung der Referenzlösung in Docker.')
    f.prove.checked = false
    const result = await api('live/program-preview', { task: data, confirm: true })
    if (result.error === 'worker')
      throw Error(
        'Docker oder eine gewählte Sprache ist nicht verfügbar. Prüfe den isolierten Runner mit python3 -m paarlauf doctor.'
      )
    if (result.error)
      throw Error(
        'Referenzprüfung fehlgeschlagen · ' +
          (result.case ? 'Test ' + result.case : 'Sichtbares Beispiel') +
          ' · ' +
          programStatus[result.error] +
          '. Prüfe Referenz und Sollwert.'
      )
    return result
  }
  if (!enabled) $('#programOffline').hidden = false
  const guide = creationModes(
    form,
    $('#next'),
    [
      [
        'Aufgabe und Beispiel',
        'Lege fest, was beide Modelle sehen. Nutze das Beispiel zum Ausprobieren.',
        [$('#programIntro')],
      ],
      [
        'Umgebung wählen',
        'Eine Sprache legt das Ziel fest. Bei mehreren entscheiden die Modelle selbst.',
        [$('#programEnvironment')],
      ],
      [
        'Verdeckte Prüfung',
        'Gib jedem Test einen Namen und ein Gewicht. Die Referenz muss auch das sichtbare Beispiel bestehen.',
        [$('#programTests')],
      ],
      [
        'Varianten vergleichen',
        !template && goal === 2
          ? 'Wähle bei beiden Anbietern dasselbe Modell. Prüfe Modellversion und Quantisierung.'
          : 'Wähle die Modelle unabhängig voneinander. Zwei lokale Modelle sind möglich.',
        [$('#programModels')],
      ],
      [
        'Budget und Freigabe',
        'Das Zeitlimit für das Modell ist optional. Die Referenz wird in Docker mit der festgelegten Testlaufzeit geprüft. Modellaufrufe gibst du separat frei.',
        [settings, grade, $('#programConsent'), $('#saveCopy')],
      ],
    ],
    {
      before: form.querySelector('.foot .spacer'),
      initial: template ? 'manual' : null,
      onChange,
      draft: { kind: 'program', apply },
    }
  )
  return { guide, configuration, preview }
}

if (typeof module !== 'undefined') module.exports = { programDefaults }

function programResults(rows) {
  const detail = []
  for (const row of rows ?? []) {
    const data = row.evaluation?.program
    if (!data) continue
    const limits = data.limits
    const heading =
      row.slot_id +
      ' · ' +
      (programLanguages[data.language] ?? 'Sprache unbekannt') +
      ' · ' +
      data.earned +
      ' / ' +
      data.total +
      ' Punkte (' +
      num(data.score, 2) +
      ' %)'
    const ms = (value) => (value == null ? '–' : num(value / 1e6, 3))
    detail.push(
      table(
        heading,
        [
          'Kriterium',
          'Ergebnis',
          'Punkte',
          'Laufzeit (ms)',
          'CPU (ms)',
          'RSS (KiB)',
          'Build (ms)',
          'Programm (Bytes)',
        ],
        data.cases.map((c) => [
          c.label,
          programStatus[c.status],
          (c.status === 'ok' ? c.weight : 0) + ' / ' + c.weight,
          ms(c.wall_ns),
          c.cpu_us == null ? '–' : num(c.cpu_us / 1000, 3),
          num(c.rss_kib),
          ms(c.build_ns || null),
          num(c.binary_bytes),
        ])
      ) +
        '<p class="small">' +
        num(limits.cpus) +
        ' CPU · ' +
        num(limits.memory_mib) +
        ' MiB · ' +
        num(limits.seconds) +
        ' s je Test</p>'
    )
  }
  return detail.length
    ? '<div id="programResults"><h2>Gewichtete Programmtests</h2><p>Alle Tests müssen bestehen. Laufzeiten gelten je Eingabe einschließlich Programmstart. Die Codebewertung zählt separat.</p>' +
        detail.join('') +
        '</div>'
    : ''
}
