'use strict'

// Keep diagnostic consent out of templates, series journals and saved profiles.
function analyzerChoice(mount, available, eligible) {
  mount.replaceChildren()
  if (!eligible) return () => ({})
  const label = document.createElement('label')
  label.className = 'confirm'
  const box = document.createElement('input')
  box.type = 'checkbox'
  box.autocomplete = 'off'
  box.disabled = !available
  const description = document.createElement('span')
  description.textContent = available
    ? 'Claude-Anfragen lokal protokollieren · Matt Pococks Analyzer. Alle Claude-Anfragen dieser Freigabe inkl. Reviews als Klartext in ~/.paarlauf/claude/ bis zur manuellen Löschung. Kann Quelltext, Gesprächsverlauf und Geheimnisse enthalten. Keine HTTP-Header. Zusätzliche Messzeit möglich. Zum Entfernen nach Abschluss den angezeigten Unterordner löschen.'
    : 'Claude-Analyzer optional · Node.js und einmalig python3 -m paarlauf install-analyzer erforderlich. Danach die Vorschau neu öffnen.'
  label.append(box, description)
  mount.append(label)
  return () => (box.checked && !box.disabled ? { analyzer: 'private-v1' } : {})
}

function analyzerStatus(d, busy) {
  return (
    'Claude-Analyzer · ' +
    d.count +
    (d.count === 1 ? ' Anfrage' : ' Anfragen') +
    (d.gaps ? ' · ' + d.gaps + (d.gaps === 1 ? ' Aufruf' : ' Aufrufe') + ' ohne Mitschnitt' : '') +
    (!busy && !d.count ? ' · Keine Anfrage erfasst' : '') +
    ' · ~/.paarlauf/claude/' +
    d.folder +
    '/'
  )
}

const strategyText = {
  direct: 'Die erste Lösung geht direkt in die Prüfung.',
  'test-review':
    'Eine frische Sitzung schlägt einen Test vor. Bei einer Abweichung gibt es eine Korrektur.',
  'self-check': 'Der Agent prüft vor der Antwort selbst typische Grenzfälle.',
}

function setupGrader(form, saved) {
  const check = form.gradeCode,
    provider = form.reviewProvider,
    model = form.reviewModel,
    custom = form.reviewId
  const group = $('#grader'),
    hint = $('#reviewHint'),
    selected = {}
  let generation = 0,
    previous
  if (saved) {
    check.checked = true
    provider.value = saved.provider
    selected[saved.provider] = saved.model
    form.guidelines.value = saved.guidelines.join('\n')
  }
  const value = () => (model.value === 'custom' ? custom.value.trim() : model.value)
  function select() {
    custom.hidden = custom.disabled = model.value !== 'custom'
    custom.placeholder = provider.value === 'pi' ? 'anbieter/modell-id' : 'Modell-ID'
  }
  function options(ids, choice) {
    model.replaceChildren(...ids.map((id) => new Option(id, id)), new Option('Eigene Modell-ID', 'custom'))
    if (choice) model.value = ids.includes(choice) ? choice : 'custom'
    custom.value = choice || ''
    select()
  }
  async function update() {
    group.disabled = group.hidden = !check.checked
    if (!check.checked) return
    const id = provider.value
    if (id === previous) {
      select()
      return
    }
    if (previous) selected[previous] = value()
    previous = id
    const token = ++generation
    const local = isLocal(id)
    hint.textContent =
      id === 'claude-code'
        ? 'Claude · Effort low · geschätzt bis 1 USD pro Bewertung.'
        : id === 'pi'
          ? 'Anbieter/Modell eingeben. Pi nutzt die Anbietereinstellungen ohne USD-Limit.'
          : 'Modellliste wird geladen …'
    const pending = selected[id] && (local || id === 'codex') ? [selected[id]] : []
    options(id === 'claude-code' ? ['sonnet', 'opus', 'fable', 'haiku'] : pending, selected[id])
    if (!local && id !== 'codex') return
    let ids = []
    try {
      ids = (await api('live/models', { provider: id })).models
    } catch {}
    if (token !== generation || !group.isConnected) return
    const choice = value()
    options(ids, choice)
    hint.textContent = local
      ? !ids.length
        ? 'Keine Modelle gefunden. Prüfe den lokalen Server.'
        : choice && !ids.includes(choice)
          ? 'Die gewählte ID fehlt im lokalen Katalog.'
          : 'Prüfe, ob dein lokaler Server Anfragen weiterleitet.'
      : 'Codex · Effort low · kein USD-Limit.'
  }
  check.onchange = provider.onchange = update
  model.onchange = select
  function config() {
    if (!check.checked) return {}
    const rules = form.guidelines.value
      .split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean)
    if (
      !rules.length ||
      rules.length > 10 ||
      rules.some((x) => x.length > 400) ||
      new Set(rules.map((x) => x.toLowerCase())).size !== rules.length
    )
      throw Error('Bitte gib 1 bis 10 verschiedene Richtlinien mit je höchstens 400 Zeichen ein.')
    if (!value()) throw Error('Bitte wähle ein Prüfmodell.')
    if (provider.value === 'pi' && !value().includes('/'))
      throw Error('Pi benötigt Anbieter/Modell-ID für die Bewertung.')
    return { code_review: { provider: provider.value, model: value(), guidelines: rules } }
  }
  return { update, config }
}

function setupPair(repos, template = null, enabled = true, ownTask = false) {
  const inline = !!template || ownTask,
    program = template?.program || ownTask === 'program'
  let guide,
    designer,
    fileError = ''
  const shell = window.PLShell
  const editor = shell?.editor(template, ownTask)
  if (shell && !editor) return
  if (!editor) showModal(template ? 'Benchmark anpassen' : 'Git-Vergleich', $('#liveForm'))
  const el = $('#pair'),
    f = el.elements,
    next = $('#next'),
    back = $('#back')
  const pages = [$('#taskPage'), $('#comparePage'), $('#confirmPage')]
  const grader = setupGrader(f, template?.code_review)
  const modal = $('#modal')
  const visible = () => el.isConnected && (editor ? !editor.hidden : modal.open)
  let step = 0,
    preview,
    fresh,
    serial = 0,
    revision = 0,
    diagnostics = () => ({})
  function clearApproval() {
    preview = null
    f.confirm.checked = false
    el.querySelector('#diagnostics').replaceChildren()
    diagnostics = () => ({})
  }
  if (editor) {
    const events = new AbortController()
    const bind = (type, fn) =>
      editor.addEventListener(
        type,
        (e) => {
          if (!el.isConnected) return events.abort()
          fn(e)
        },
        { signal: events.signal }
      )
    bind('pl-leave', () => {
      revision++
      if (step === 2) show(1)
      clearApproval()
    })
    bind('pl-restore', (e) => show(Math.min(step, e.detail ?? step, 1)))
  } else modal.addEventListener('close', clearApproval, { once: true })
  const fail = (msg) => {
    if (!visible()) return
    error('#pairError', msg)
    if (msg) $('#pairError').scrollIntoView({ block: 'nearest' })
  }
  const copy = $('#saveCopy'),
    ram = !!template?.ram_kib
  const native = template?.renderer === 'ram-native-v1'
  if (native) {
    $('#sizeField span').textContent = 'Limit der Objektdatei'
    $('#ramInfo').textContent =
      'Jeder Agent wählt selbst C17, C++17 oder Assembler. Der Worker übersetzt die Demo und rendert sie dreimal auf einer CPU. Wir vergleichen den Median der drei Zeiten für 60 Sekunden Bild und Musik.'
  }
  $('#sizeField').hidden = $('#ramInfo').hidden = !ram
  $('#testInputs').hidden = f.function.readOnly = ram
  f.ram_kib.onchange = () => {
    if (f.name.value.startsWith('MorphDemo · ')) f.name.value = 'MorphDemo · ' + f.ram_kib.value + ' KiB'
  }
  el.addEventListener(
    'invalid',
    (e) => {
      const group = e.target.closest('details')
      if (group) group.open = true
    },
    true
  )
  el.oninput = (e) => {
    if (!e.target.closest('#confirmPage')) {
      revision++
      if (designer && e.target !== f.prove) f.prove.checked = false
    }
    fail('')
    $('#saved').hidden = true
  }
  function show(stepIndex) {
    fail('')
    step = guide && stepIndex !== 2 ? 1 : stepIndex
    if (step !== 2) clearApproval()
    pages.forEach((page, i) => {
      page.hidden = step !== i && !(guide && i === 0 && step === 1)
      for (const field of page.querySelectorAll('input,textarea,select')) {
        if (!field.closest('#diagnostics')) field.disabled = page.hidden
      }
      $$('.progress li')[i].setAttribute('aria-current', step === i ? 'step' : 'false')
    })
    if (!designer && (step === 0 || (guide && step === 1))) {
      $('#starter').hidden = f.starter.disabled = !inline
      $('#repoField').hidden =
        $('#fileField').hidden =
        $('#repoIntro').hidden =
        f.source.disabled =
        f.repo.disabled =
          inline
    }
    if (step === 1) {
      grader.update()
      if (!designer) {
        f.checks.disabled = ram
        strategies()
      }
    }
    guide?.preview(step === 2)
    copy.hidden = !inline || step !== 1
    f.confirm.checked = false
    back.hidden = guide ? step !== 2 : step === 0 && !template
    back.textContent = step === 0 ? 'Bibliothek' : 'Zurück'
    next.textContent = [
      'Weiter',
      designer ? 'Referenz in Docker prüfen' : 'Vorschau prüfen',
      designer || f.factor.value === 'bundle' ? 'Beide starten' : 'Mit Claude starten',
    ][step]
    if (editor) {
      if (!editor.hidden) window.scrollTo(0, 0)
    } else modal.scrollTop = 0
  }
  const catalogValues = { codex: template?.codex_model || 'gpt-6-sol' }
  if (template?.local_provider) catalogValues[template.local_provider] = template.local_model
  const pair = () => f.pairing.value.split(':')
  const own = (field, input) => (field.value === 'custom' ? input.value.trim() : field.value)
  let activeLocal = '',
    generation = 0
  function options(field, input, ids, value) {
    const choices = [...new Set(ids)]
    field.replaceChildren(
      ...choices.map((id) => new Option(id, id)),
      new Option('Eigene Modell-ID', 'custom')
    )
    if (value && !choices.includes(value)) {
      field.value = 'custom'
      input.value = value
    } else if (value) field.value = value
    else input.value = ''
    input.hidden = input.disabled = field.disabled || field.value !== 'custom'
  }
  const fallback = ['gpt-6-sol', 'gpt-6-astra', 'gpt-6-luna']
  options(f.codex_model, f.codex_custom, fallback, catalogValues.codex)
  if (!program)
    api('live/models', { provider: 'codex' })
      .then(({ models }) => {
        if (!el.isConnected || !models.length) return
        const selected = own(f.codex_model, f.codex_custom)
        if (selected || f.codex_model.value !== 'custom')
          options(f.codex_model, f.codex_custom, models, selected)
      })
      .catch(() => {})
  async function loadLocal(provider) {
    const id = ++generation
    const port = provider === 'lmstudio' ? 1234 : 11434
    const hint = $('#localInfo span')
    hint.textContent = 'Modellliste wird geladen …'
    options(
      f.local_model,
      f.local_custom,
      catalogValues[provider] ? [catalogValues[provider]] : [],
      catalogValues[provider]
    )
    let models = [],
      available = true
    try {
      ;({ models } = await api('live/models', { provider }))
    } catch {
      available = false
    }
    if (!el.isConnected || id !== generation) return
    const selected = own(f.local_model, f.local_custom)
    options(f.local_model, f.local_custom, models, selected)
    hint.textContent =
      providerName(provider) +
      ' · 127.0.0.1:' +
      port +
      ' · ' +
      (!available
        ? 'Server nicht erreichbar. Starte die lokale API und lade die Liste neu.'
        : !models.length
          ? 'Keine Modelle gefunden.'
          : selected && !models.includes(selected)
            ? 'Gespeicherte ID fehlt im Katalog. Verfügbarkeit vor dem Start prüfen.'
            : models.length === 1
              ? '1 Modell verfügbar.'
              : models.length + ' Modelle verfügbar.')
  }
  $('#localInfo button').onclick = () => {
    catalogValues[activeLocal] = own(f.local_model, f.local_custom)
    loadLocal(activeLocal)
  }
  function strategies() {
    const axis = f.factor.value,
      bundle = axis === 'bundle'
    const agents = bundle ? pair() : ['claude-code']
    const claude = agents.includes('claude-code')
    const local = agents.find(isLocal) || ''
    $('#pairing').hidden = f.pairing.disabled = !bundle
    $('#usdLabel').textContent = bundle ? 'USD nur für Claude · optional' : 'USD je Variante · optional'
    f.usd.closest('label').hidden = f.usd.disabled = !claude
    const note = $('#strategies')
    const titles = { workflow: 'Workflow', model: 'Modell', effort: 'Effort' }
    const fields = { workflow: [f.a, f.b], model: [f.model, f.model_b], effort: [f.effort, f.effort_b] }
    const labels = []
    function place(field, visible, title, side = '', order = 5) {
      const label = field.closest('label')
      label.hidden = field.disabled = !visible
      label.classList.toggle('sideA', side === 'A')
      label.classList.toggle('sideB', side === 'B')
      label.querySelector('span').textContent = (side ? side + ' · ' : '') + title
      const input = label.querySelector('select + input')
      if (input) input.hidden = input.disabled = !visible || field.value !== 'custom'
      labels.push([order, label])
    }
    for (const [key, group] of Object.entries(fields)) {
      group.forEach((field, i) => {
        const paired = axis === key,
          left = bundle && key !== 'workflow'
        const title = left
          ? key === 'model'
            ? 'Claude Code'
            : 'Effort Claude'
          : titles[key] + (paired ? '' : ' für beide')
        place(
          field,
          (!left || claude) && (paired || !i),
          title,
          paired || left ? (i ? 'B' : 'A') : '',
          paired ? i : left ? (key === 'model' ? 0 : 2) : 5
        )
      })
    }
    const ci = agents.indexOf('codex')
    place(f.codex_model, ci >= 0, 'Codex', ci ? 'B' : 'A', ci)
    place(f.codex_effort, ci >= 0, 'Effort Codex', ci ? 'B' : 'A', ci + 2)
    const pi = agents.indexOf('pi')
    place(f.pi_model, pi >= 0, 'Pi · Anbieter/Modell', pi ? 'B' : 'A', pi)
    place(f.local_model, !!local, local ? providerName(local) : 'Lokal', 'B', 1)
    if (note.dataset.mode !== axis + f.pairing.value) {
      for (const [, label] of labels.sort((a, b) => a[0] - b[0])) $('#localInfo').before(label)
      note.dataset.mode = axis + f.pairing.value
    }
    $('#localInfo').hidden = !local
    if (activeLocal !== local) {
      if (activeLocal) catalogValues[activeLocal] = own(f.local_model, f.local_custom)
      activeLocal = local
      generation++
      if (local) loadLocal(local)
    }
    note.textContent = bundle
      ? 'Beide erhalten dieselbe Aufgabe und denselben Workflow. ' +
        (claude ? 'Ein USD-Limit gilt nur für Claude.' : 'Kein USD-Limit. Kosten bleiben unbekannt.') +
        (local ? ' Der lokale Server verwendet seine Modelleinstellungen.' : '') +
        (pi >= 0 ? ' Pi verwendet den angegebenen Anbieter und dessen Standard-Effort.' : '')
      : axis === 'workflow'
        ? 'A · ' + strategyText[f.a.value] + ' B · ' + strategyText[f.b.value]
        : axis === 'model'
          ? 'Die Modelle erhalten denselben Workflow und Effort. Prüfe, ob beide die gewählte Stufe unterstützen.'
          : 'Nur der angeforderte Denkaufwand ändert sich. Die verfügbaren Stufen hängen vom Modell ab.'
  }
  for (const field of [f.pairing, f.codex_model, f.local_model]) field.onchange = strategies
  function settings() {
    const axis = f.factor.value
    const data = { a: f.a.value, b: axis === 'workflow' ? f.b.value : f.a.value }
    if (axis !== 'bundle' || pair().includes('claude-code')) {
      data.model = own(f.model, f.custom)
      data.effort = f.effort.value
    }
    if (axis === 'workflow' && data.a === data.b) throw Error('Wähle zwei verschiedene Workflows.')
    if (axis === 'bundle') {
      if (pair().includes('codex')) {
        data.codex_model = own(f.codex_model, f.codex_custom)
        data.codex_effort = f.codex_effort.value
      }
      if (pair().includes('pi')) {
        data.pi_model = f.pi_model.value.trim()
        if (!/^[\w.-]+\/[\w./-]+$/.test(data.pi_model)) throw Error('Pi benötigt Anbieter/Modell-ID.')
      }
      if (activeLocal) {
        data.local_provider = activeLocal
        data.local_model = own(f.local_model, f.local_custom)
        if (!data.local_model || /(:cloud|-cloud)$/i.test(data.local_model))
          throw Error('Wähle ein lokal installiertes Modell.')
      }
    }
    if (axis === 'model') {
      data.model_b = own(f.model_b, f.custom_b)
      if (data.model_b.toLowerCase() === data.model.toLowerCase())
        throw Error('Wähle zwei verschiedene Modelle.')
    }
    if (axis === 'effort') {
      data.effort_b = f.effort_b.value
      if (data.effort_b === data.effort) throw Error('Wähle zwei verschiedene Effort-Stufen.')
    }
    for (const id of [data.model, data.codex_model, data.model_b]) {
      if (id !== undefined && !/^[a-zA-Z0-9][a-zA-Z0-9.-]{0,127}$/.test(id))
        throw Error('Bitte gib eine gültige Modell-ID ein.')
    }
    return data
  }
  for (const field of f.factor) field.onchange = strategies
  for (const field of [f.model, f.model_b]) {
    for (const id of ['sonnet', 'opus', 'fable', 'haiku']) field.add(new Option(modelName(id), id))
    field.add(new Option('Eigene Modell-ID', 'custom'))
    field.onchange = strategies
  }
  f.model_b.value = 'opus'
  for (const field of [f.effort, f.effort_b]) {
    for (const level of ['low', 'medium', 'high', 'xhigh', 'max']) field.add(new Option(level, level))
  }
  f.effort_b.value = 'high'
  for (const level of ['low', 'medium', 'high', 'xhigh']) f.codex_effort.add(new Option(level, level))
  f.codex_effort.value = 'medium'
  for (const field of [f.a, f.b]) {
    for (const [key, name] of Object.entries(workflows))
      if (!ram || key !== 'test-review') field.add(new Option(name, key))
    field.onchange = strategies
  }
  f.b.value = ram ? 'self-check' : 'test-review'
  repos.forEach((name, i) => f.repo.add(new Option(name, i)))
  async function loadFiles() {
    const request = ++serial
    fileError = ''
    fail('')
    next.disabled = true
    $('#sample').hidden = true
    f.source.replaceChildren(new Option('Dateien werden geladen …', ''))
    try {
      const data = await api('live/files', { repo: +f.repo.value })
      if (!el.isConnected || request !== serial) return
      f.source.replaceChildren(new Option('Datei auswählen', ''))
      for (const name of data.files) f.source.add(new Option(name, name))
      if (!data.files.length) throw Error('Keine eingecheckten JavaScript-Dateien bis 16 KiB gefunden.')
      $('#sample').hidden = !data.files.includes('examples/eligible.js')
      next.disabled = false
    } catch (e) {
      if (request !== serial) return
      f.source.replaceChildren(new Option('Keine Datei verfügbar', ''))
      fileError = e.message
      fail(fileError)
    }
  }
  f.repo.onchange = loadFiles
  $('#sample').onclick = () => {
    f.source.value = 'examples/eligible.js'
    f.function.value = 'solve'
    f.name.value = 'Altersgrenze prüfen'
    f.task.value =
      'Gib true für ganzzahlige Altersangaben ab 18 zurück. Gib für alle anderen Eingaben false zurück.'
    $('#testsFile').value = ''
    f.checks.value =
      '[\n' +
      [17, 18, 19.5, '18', null]
        .map((input) => '  ' + JSON.stringify({ input, expected: input === 18 }))
        .join(',\n') +
      '\n]'
  }
  $('#testsFile').onchange = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    fail('')
    f.checks.value = ''
    next.disabled = true
    try {
      if (file.size > 16384) throw Error('Die Testdatei darf höchstens 16 KiB groß sein.')
      f.checks.value = await file.text()
    } catch (err) {
      fail(err.message)
    } finally {
      next.disabled = false
    }
  }
  function displayPreview(p) {
    const budget = p.budget,
      bundle = !!p.program || p.variants[0].cli !== p.variants[1].cli
    const recipients = [...new Set(p.variants.map((v) => providerName(v.cli)))].join(' und ')
    const claude = p.variants.some((v) => v.cli === 'claude-code')
    const usd = budget.usd == null ? 'Kein USD-Limit' : money(budget.usd)
    const tokens = budget.tokens == null ? 'Kein Tokenlimit' : num(budget.tokens) + ' Tokens'
    const cost = p.variants
      .map((v) =>
        v.cli === 'claude-code'
          ? 'Claude ' + (budget.usd == null ? 'ohne USD-Limit' : usd)
          : isLocal(v.cli)
            ? providerName(v.cli) + ' ohne Preisangabe'
            : providerName(v.cli) + ' ohne USD-Limit'
      )
      .join(' · ')
    $('#consent').textContent =
      'Ich gebe ' +
      (p.program ? 'Beispiel und Aufgabe' : 'Startcode und Aufgabe') +
      ' für diesen Vergleich mit ' +
      recipients +
      ' frei.'
    $('#approval').textContent =
      (bundle
        ? (claude && budget.usd != null
            ? 'Das geschätzte USD-Limit gilt nur für Claude. '
            : 'Es gibt kein USD-Limit. ') +
          (p.variants.some((v) => isLocal(v.cli))
            ? 'Nur lokal betriebene Modelle wählen. Prüfe, ob dein lokaler Server Anfragen weiterleitet. '
            : '') +
          'Externe Anbieter können Kosten verursachen. '
        : 'Der Start nutzt dein Claude-Konto. ' +
          (budget.usd == null
            ? 'Es gibt kein USD-Limit. '
            : 'Die USD-Werte sind Schätzungen zum API-Tarif. ')) +
      'Schließen des Tabs beendet den Lauf nicht.'
    const review = p.code_review,
      rules = $('#reviewRules')
    diagnostics = analyzerChoice(
      $('#diagnostics'),
      p.analyzer,
      claude || review?.provider === 'claude-code'
    )
    rules.hidden = !review
    rules.replaceChildren()
    if (review) {
      const name = providerName(review.provider) + ' · ' + review.model
      const cost =
        review.provider === 'claude-code'
          ? 'Geschätzt bis 1 USD je Prüfung.'
          : isLocal(review.provider)
            ? 'Nur vertrauenswürdige lokale Server verwenden.'
            : 'Kein USD-Limit für die Bewertung.'
      $('#approval').textContent +=
        ' Zusätzlich erhält ' + name + ' die Aufgabe, die Richtlinien und je einen Lösungstext. ' + cost
      $('#consent').textContent += ' Ich gebe die Quellcodebewertung durch ' + name + ' frei.'
      for (const rule of review.guidelines) {
        const li = document.createElement('li')
        li.textContent = rule
        rules.append(li)
      }
    }
    $('#reviewTitle').textContent = f.name.value
    const facts = $('#reviewFacts')
    facts.replaceChildren()
    const calls = p.variants.reduce(
      (n, v) => n + (v.workflow === 'test-review' ? 3 : 1) + (review ? 1 : 0),
      0
    )
    const proof = p.program
    const rows = [
      [
        'Umfang',
        '2 Varianten × 1 Aufgabe × 1 Runde = 2 Slots · bis zu ' +
          calls +
          ' Modellaufrufe' +
          (review ? ' inklusive Bewertung' : ''),
      ],
      ...(proof
        ? [
            [
              'Referenz bestanden',
              'Sichtbares Beispiel und ' +
                p.checks +
                ' verdeckte Tests · ' +
                proof.points +
                ' Punkte · alle Tests erforderlich',
            ],
            ['Sprachen', proof.languages.map((k) => programLanguages[k]).join(' · ')],
            [
              'Je Test',
              proof.platform +
                ' · ' +
                proof.limits.cpus +
                ' CPU · ' +
                proof.limits.memory_mib +
                ' MiB · ' +
                proof.limits.seconds +
                ' s',
            ],
          ]
        : [
            inline
              ? [
                  'Startcode',
                  (ownTask ? 'Eigene Funktion' : 'Vorlage') + ' · SHA-256 ' + p.base.slice(7, 19),
                ]
              : ['Repository', repos[+f.repo.value] + ' · ' + p.base],
            ['Funktion', (inline ? '' : f.source.value + ' · ') + f.function.value + '()'],
          ]),
      ...p.variants.map((v) => [
        'Variante ' + v.id,
        (bundle ? providerName(v.cli) + ' · ' : '') +
          modelName(v.model) +
          (v.config === 'server-default' ? ' · Standard' : ' · Effort ' + effortName(v)) +
          ' · ' +
          workflows[v.workflow],
      ]),
      ...(review
        ? [
            [
              'Codebewertung',
              providerName(review.provider) +
                ' · ' +
                review.model +
                ' · bis zu 2 zusätzliche Aufrufe à 120 s · ' +
                review.guidelines.length +
                ' Regeln',
            ],
          ]
        : []),
      ['Artefakte', 'Der erzeugte Quellcode bleibt pro Variante im lokalen Laufordner gespeichert.'],
      ['Umgebung', p.environment ?? 'Unbekannt'],
      ['Reihenfolge', p.order.join(' → ') + ' · Startwert ' + f.seed.value],
      [
        'Je Variante',
        (budget.wall_s == null ? 'Kein Zeitlimit' : seconds(budget.wall_s)) +
          ' · ' +
          (bundle ? '' : usd + ' · ') +
          tokens,
      ],
      [
        review ? 'Lösungsphase' : bundle ? 'Verbrauch' : 'Gesamtbudget',
        bundle ? cost : budget.usd == null ? usd : money(budget.usd * 2) + ' zum API-Tarif',
      ],
      [
        'Prüfung',
        ram
          ? (native
              ? 'Agent wählt C17, C++17 oder Assembler · CPU · Objektdatei max. '
              : 'RAM-Demo · max. ') +
            f.ram_kib.value +
            ' KiB · 60 s Bild und Ton · Docker'
          : (p.checks === 1 ? '1 verdeckter Testfall' : p.checks + ' verdeckte Testfälle') +
            ' je Lösung · lokal in Docker',
      ],
    ]
    for (const [label, value] of rows) {
      const dt = document.createElement('dt'),
        dd = document.createElement('dd')
      dt.textContent = label
      dd.textContent = value
      facts.append(dt, dd)
    }
    $('#taskText').textContent = f.task.value
    $('#sourceTitle').textContent =
      (proof ? 'Beispiel und Programmschnittstelle an ' : 'Startcode an ') +
      recipients +
      (inline ? '' : ' · ' + f.source.value)
    $('#sourceText').textContent = proof ? p.source + '\n\n' + proof.instructions : p.source
  }
  function configuration() {
    const task = designer
      ? designer.configuration()
      : {
          ...(native ? { renderer: template.renderer } : {}),
          ...(ram ? { ram_kib: +f.ram_kib.value } : {}),
          repo: inline ? null : +f.repo.value,
          source: inline ? f.starter.value : f.source.value,
          function: f.function.value,
          name: f.name.value.trim(),
          task: f.task.value,
          checks: f.checks.value,
          ...settings(),
        }
    return {
      ...task,
      ...grader.config(),
      wall_s: f.wall_s.value === '' ? null : +f.wall_s.value,
      seed: +f.seed.value,
      ...budgetLimits(f.usd.disabled ? '' : f.usd.value, f.tokens.value),
    }
  }
  back.onclick = () => (step === 0 ? (editor ? shell.go('library') : openLibrary()) : show(step - 1))
  copy.onclick = async () => {
    if (!el.reportValidity() || next.disabled) return
    next.disabled = back.disabled = copy.disabled = true
    fail('')
    try {
      const data = configuration()
      await api('live/save', data)
      if (!el.isConnected) return
      $('#saved').textContent = 'In der Bibliothek unter „Eigene Vorlagen“ gespeichert.'
      $('#saved').hidden = false
      if (editor) delete editor.dataset.edited
    } catch (err) {
      fail(err.message)
    } finally {
      next.disabled = back.disabled = copy.disabled = false
    }
  }
  el.onsubmit = async (e) => {
    e.preventDefault()
    if (next.disabled || !visible()) return
    fail('')
    next.disabled = back.disabled = true
    try {
      if (step === 0 || (guide && step === 1)) {
        if (!f.task.value.trim() || !f.name.value.trim())
          throw Error('Bitte gib einen Namen und eine Aufgabe ein.')
        if (new TextEncoder().encode(f.task.value).length > 4096)
          throw Error('Die Aufgabe darf höchstens 4 KiB groß sein.')
      }
      if (step === 0) {
        shell?.stage(1)
        show(1)
      } else if (step === 1) {
        if (!enabled)
          throw Error(
            'Für Live-Vergleiche die Oberfläche mit python3 -m paarlauf ui --library starten. Deine Vorlage kannst du hier speichern.'
          )
        const data = configuration()
        if (!designer && new TextEncoder().encode(f.checks.value).length > 16384)
          throw Error('Die Tests dürfen höchstens 16 KiB groß sein.')
        if (!designer)
          try {
            const tests = JSON.parse(f.checks.value)
            if (
              !ram &&
              (!Array.isArray(tests) ||
                !tests.length ||
                tests.length > 16 ||
                tests.some(
                  (t) =>
                    !t ||
                    Object.keys(t).length !== 2 ||
                    !Object.hasOwn(t, 'input') ||
                    !Object.hasOwn(t, 'expected')
                ))
            )
              throw Error()
          } catch {
            throw Error(
              'Erwartet wird eine JSON-Liste mit 1 bis 16 Objekten, jeweils mit „input“ und „expected“.'
            )
          }
        pages[1].inert = true
        const stamp = revision
        if (designer) {
          pages[0].inert = true
          next.textContent = 'Docker prüft die Referenz …'
        }
        const result = await (designer ? designer.preview(data) : api('live/preview', data))
        if (!visible() || stamp !== revision) return
        shell?.stage(2)
        fresh = previewGuard()
        preview = result
        displayPreview(preview)
        show(2)
      } else {
        if (!preview || !f.confirm.checked) return
        if (!fresh()) {
          show(1)
          throw Error('Vorschau abgelaufen. Bitte erneut prüfen.')
        }
        const request = { id: preview.id, confirm: true, ...diagnostics() }
        clearApproval()
        f.confirm.disabled = true
        let job
        try {
          job = await api('live/start', request)
        } catch {
          if (!visible()) return
          show(1)
          throw Error('Start nicht bestätigt. Prüfe den Laufstatus, bevor du eine neue Vorschau erstellst.')
        }
        const open = visible()
        if (editor && el.isConnected) {
          editor.replaceChildren()
          delete editor.dataset.edited
        } else if (open) modal.close()
        if (!window.PLShell) followId = job.id
        displayJob(job, open)
        pollLive()
      }
    } catch (err) {
      fail(err.message)
    } finally {
      pages[0].inert = pages[1].inert = false
      if (designer && step === 1) next.textContent = 'Referenz in Docker prüfen'
      next.disabled = back.disabled = false
    }
  }
  if (program) {
    el.querySelector('.progress').hidden = true
    copy.textContent = template ? 'Kopie speichern' : 'Vorlage speichern'
    designer = programEditor(el, template, enabled, () => {
      revision++
      clearApproval()
      fail('')
    })
    guide = designer.guide
  } else if (template) {
    for (const key of [
      'function',
      'name',
      'task',
      'checks',
      'ram_kib',
      'a',
      'tokens',
      'seed',
      'wall_s',
      'usd',
      'effort',
      'pi_model',
      'codex_effort',
      'effort_b',
    ]) {
      if (Object.hasOwn(template, key)) f[key].value = template[key] ?? ''
    }
    f.starter.value = template.source
    const providers = [
      template.codex_model && 'codex',
      template.pi_model && 'pi',
      template.local_provider,
    ].filter(Boolean)
    if (providers.length) f.pairing.value = ['claude-code', ...providers].slice(-2).join(':')
    f.factor.value = providers.length
      ? 'bundle'
      : template.model_b
        ? 'model'
        : template.effort_b
          ? 'effort'
          : 'workflow'
    if (f.factor.value === 'workflow') f.b.value = template.b
    for (const [field, input, value] of [
      [f.model, f.custom, template.model],
      [f.model_b, f.custom_b, template.model_b],
    ]) {
      if (!value) continue
      field.value = value
      if (!field.value || value === 'custom') {
        field.value = 'custom'
        input.value = value
      }
    }
    $('#taskInfo').textContent =
      (native
        ? 'Jeder Agent wählt selbst C17, C++17 oder Assembler und entscheidet, wie er Bild und Musik erzeugt. Beide haben eine CPU und keinen GPU-Zugriff. Das Limit gilt für die kompilierte Objektdatei. Die Aufnahme läuft mit 15 Bildern/s und 12 kHz Mono.'
        : ram
          ? 'Lokale MorphDemo-Adaption. render(frame, rgb, audio) füllt 128 × 72 RGB-Pixel und 800 Mono-Samples pro Bild bei 15 Bildern/s. Es zählt die Größe des JavaScript-Quellcodes. Der Browser erhält nur die Aufnahme.'
          : 'Passe den Entwurf an. Im nächsten Schritt kannst du Modelle und Tests bearbeiten und eine Kopie lokal speichern.') +
      (enabled ? '' : ' Für Live-Läufe starte die UI mit --library.')
  } else {
    if (shell) f.factor.value = ['effort', 'model', 'bundle', 'workflow', 'bundle'][shell.goal()]
    if (ownTask) {
      copy.textContent = 'Vorlage speichern'
      f.function.value = 'solve'
      f.starter.value = 'function solve(input) {\n  // Implementierung ergänzen\n}'
      $('#taskInfo').textContent =
        'Beide Varianten erhalten denselben JavaScript-Startcode. Du kannst die Aufgabe später als eigene Vorlage speichern.' +
        (enabled ? '' : ' Für Live-Läufe starte die UI mit --library.')
    } else loadFiles()
    el.querySelector('.progress').hidden = true
    caseBuilder(f.checks)
    guide = creationModes(
      el,
      next,
      [
        [
          'Aufgabe beschreiben',
          ownTask
            ? 'Lege die Funktion und den Startcode fest. Beschreibe Eingaben, erwartete Rückgaben und Grenzfälle für beide Varianten.'
            : 'Wähle die eingecheckte Datei und die Funktion. Beschreibe, was sie für einen normalen Fall und für einen Grenzfall zurückgeben soll.',
          [pages[0]],
        ],
        [
          'Varianten und Grenzen',
          'Wähle den Unterschied zwischen A und B, zum Beispiel nur den Denkaufwand. Grenzen gelten für jede Variante separat. Leere optionale Felder heben das jeweilige Limit auf.',
          [el.querySelector('.axis'), $('#pairing'), $('#settings')],
        ],
        [
          'Lösungen prüfen',
          'Lege mindestens einen verdeckten Test mit Eingabe und erwartetem Ergebnis an. Prüfe auch einen Grenzfall. Eine zusätzliche Quellcodebewertung kann Kosten verursachen.',
          [$('#qualityConfig'), $('#testInputs'), copy],
        ],
      ],
      {
        before: el.querySelector('.foot .spacer'),
        onChange: () => {
          revision++
          clearApproval()
          fail(fileError)
        },
        draft: {
          kind: ownTask ? 'function' : 'git',
          apply: (draft) => {
            for (const key of ['name', 'function', 'task']) f[key].value = draft[key]
            if (ownTask) f.starter.value = draft.starter
            f.guidelines.value = draft.guidelines.join('\n')
            f.checks.value = JSON.stringify(draft.checks, null, 2)
            $('#testsFile').value = ''
          },
        },
      }
    )
  }
  show(0)
}

$('#live').onclick = async () => {
  try {
    const { repos } = await api('live')
    if (repos.length) setupPair(repos)
    else
      showModal(
        'Repository freigeben',
        '<p>Starte die Web-UI im gewünschten Git-Repository mit</p><code>python3 -m paarlauf ui --repo .</code>' +
          '<p>Du kannst mehrere Repos mit jeweils einem <code>--repo PFAD</code> hinzufügen. Für den eigentlichen Lauf brauchst du Docker und die gewählten CLIs.</p>'
      )
  } catch (e) {
    error('#error', e.message)
  }
}

let dismissed,
  previousJob,
  pollTimer,
  pollGeneration = 0,
  runCommand = null
async function changeRun(action, id) {
  if (runCommand || !['cancel', 'series-pause'].includes(action)) return
  const live = window.PLRuns?.current()
  if (
    live &&
    (!live.connected ||
      live.job?.id !== id ||
      live.job.state !== 'running' ||
      (action === 'series-pause' && (!live.job.series || live.job.pausing)))
  )
    return
  if (
    action === 'cancel' &&
    !window.confirm(
      'Lauf abbrechen? Bereits gestartete Aufrufe können Kosten verursachen. Warte auf die Bestätigung des Abbruchs.'
    )
  )
    return
  runCommand = action
  try {
    const job = await api('live/' + action, { id })
    displayJob(job, false)
  } catch {
    error('#error', 'Steuerung nicht bestätigt. Prüfe den aktuellen Laufstatus.')
  } finally {
    runCommand = null
    pollLive()
  }
}
function toggleTerminal(open) {
  $('#terminal').hidden = !open
  $('#terminalToggle').setAttribute('aria-expanded', String(open))
  if (open) $('#terminalLines').scrollTop = $('#terminalLines').scrollHeight
}
$('#terminalToggle').onclick = () => toggleTerminal($('#terminal').hidden)
function displayTerminal(job, busy) {
  const output = $('#terminalLines')
  const changed = output.dataset.job !== job.id
  const follow = changed || output.scrollTop + output.clientHeight >= output.scrollHeight - 20
  const text = (job.events ?? [])
    .map((e) => '[' + e.at.toFixed(1).padStart(5) + ' s] ' + e.source.padEnd(8) + ' ' + e.message)
    .join('\n')
  if (text !== output.textContent) {
    output.textContent = text
    if (follow) output.scrollTop = output.scrollHeight
  }
  output.dataset.job = job.id
  $('#terminalState').textContent = busy ? '● Live · ' + Math.floor(job.elapsed_s ?? 0) + ' s' : 'Beendet'
  $('#terminalToggle').hidden = !job.events
  if (changed) toggleTerminal(!!job.events && busy)
}
function displayJob(job, launched = true) {
  window.PLRuns?.observe(job)
  if (launched && job) window.PLShell?.go('runs')
  if (!job || dismissed === job.id) return
  const busy = ['running', 'stopping'].includes(job.state)
  const item = items.find((x) => x.source === 'live' && x.report.study_id === (job.active ?? job.id))
  displayTerminal(job, busy)
  $('#job').hidden = false
  $('#job').dataset.state = job.state
  $('#jobName').textContent = job.name
  const attempts = item?.attempts ?? []
  const active = attempts.find((row) => !row.status)
  const phase = { implement: 'Lösung', review: 'Test-Review', repair: 'Korrektur' }[
    active?.evaluation?.stages.at(-1)
  ]
  const info = {
    running: attempts.some((r) => r.quality?.status === 'running')
      ? 'Quellcode wird bewertet …'
      : active
        ? 'Variante ' + active.slot_id + ' · ' + (phase ?? 'Prüfung') + ' läuft …'
        : attempts.length
          ? 'Vergleich läuft …'
          : 'Docker und Agenten werden geprüft …',
    stopping: 'Abbruch läuft …',
    failed:
      'Lauf fehlgeschlagen oder Zeitlimit erreicht. Prüfe Docker, das Worker-Image, die Anmeldungen und die Durchläufe.',
    done: 'Vergleich abgeschlossen. Beide Varianten wurden geprüft.',
    cancelled: 'Lauf abgebrochen. Bereits gestartete Aufrufe können Verbrauch verursacht haben.',
  }
  if (job.suite === 'ram-metal-v1') {
    if (!active)
      info.running = attempts.length ? 'Lichtspur läuft …' : 'Metal und Modellzugang werden geprüft …'
    info.failed = 'Lichtspur fehlgeschlagen. Prüfe Metal, die Entwicklerwerkzeuge und den Modellzugang.'
    info.done = job.solo ? 'Solo-Lauf abgeschlossen.' : 'Lichtspur-Vergleich abgeschlossen.'
  }
  $('#jobInfo').textContent = job.message || info[job.state]
  if (job.analyzer) $('#jobInfo').textContent += ' · ' + analyzerStatus(job.analyzer, busy)
  $('#live').disabled = busy
  $('#series').disabled = busy
  $('#seriesPause').hidden = !job.series || !busy
  $('#seriesPause').disabled = !!job.pausing || job.state === 'stopping'
  $('#seriesPause').textContent = job.pausing ? 'Pause folgt' : 'Pausieren'
  $('#seriesPause').onclick = () => changeRun('series-pause', job.id)
  $('#seriesBoard').hidden = !job.series
  $('#seriesBoard').onclick = () => openLeaderboard(job.id)
  $('#jobAction').disabled = job.state === 'stopping'
  $('#jobAction').textContent = busy ? 'Abbrechen' : 'Schließen'
  $('#jobAction').onclick = async () => {
    if (!busy) {
      dismissed = job.id
      $('#job').hidden = true
      toggleTerminal(false)
      return
    }
    await changeRun('cancel', job.id)
  }
  $('#jobView').hidden = !item || current === item
  $('#jobView').onclick = () => choose(item)
}
async function pollLive() {
  const generation = ++pollGeneration
  clearTimeout(pollTimer)
  let delay = 5000
  try {
    const { job } = await api('live')
    if (generation !== pollGeneration) return
    if (job) {
      const busy = ['running', 'stopping'].includes(job.state)
      if (!previousJob && busy && !window.PLShell) followId = job.active ?? job.id
      if (busy) delay = job.series ? 1500 : 650
      if (busy || previousJob !== job.id + job.state) await refresh()
      if (generation !== pollGeneration) return
      previousJob = job.id + job.state
      displayJob(job, false)
    } else {
      window.PLRuns?.observe(null)
      if (previousJob) {
        previousJob = dismissed = null
        $('#job').hidden = true
        $('#live').disabled = $('#series').disabled = false
        toggleTerminal(false)
      }
    }
  } catch {
    if (generation !== pollGeneration) return
    window.PLRuns?.contactLost()
    if (!$('#job').hidden) {
      $('#jobInfo').textContent = 'Verbindung unterbrochen. Der Lauf kann weiter aktiv sein.'
      $('#terminalState').textContent = 'Getrennt'
    }
  } finally {
    if (generation === pollGeneration) pollTimer = setTimeout(pollLive, delay)
  }
}
window.addEventListener('DOMContentLoaded', pollLive)
