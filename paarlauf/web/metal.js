'use strict'

function metalContenders(first, second) {
  const variants = [first]
  if (second) variants.push(second)
  const contenders = variants.map(({ cli, model, effort }) => {
    model = model.trim()
    if (!model) throw Error('Gib für jede Variante ein Modell an.')
    if (['claude-code', 'codex'].includes(cli) && !/^[a-zA-Z0-9][a-zA-Z0-9.-]{0,127}$/.test(model))
      throw Error('Bitte gib eine gültige Modell-ID ein.')
    if (cli === 'pi' && !/^[\w.-]+\/[\w./-]+$/.test(model)) throw Error('Pi benötigt Anbieter/Modell-ID.')
    if (['lmstudio', 'ollama'].includes(cli) && /(:cloud|-cloud)$/i.test(model))
      throw Error('Wähle ein lokal installiertes Modell.')
    if (!['claude-code', 'codex'].includes(cli)) effort = 'server-default'
    return { cli, model, effort, workflow: 'direct' }
  })
  if (second && JSON.stringify(contenders[0]).toLowerCase() === JSON.stringify(contenders[1]).toLowerCase())
    throw Error('Wähle unterschiedliche Modelle, Anbieter oder Effort-Stufen.')
  return contenders
}

function showMetalPreview(entry, p) {
  const solo = p.variants.length === 1
  const { wall_s, tokens, usd } = p.budget
  const calls = solo ? 'Ein Modellaufruf' : 'Zwei Modellaufrufe'
  $('#metalSummary').textContent = entry.settings.name + ' · ' + (solo ? 'Solo' : 'Vergleich')
  $('#metalOrder').replaceChildren(
    ...p.order.map((id) => {
      const v = p.variants.find((variant) => variant.id === id)
      const item = document.createElement('li')
      item.textContent = [
        (solo ? '' : id + ' · ') + providerName(v.cli),
        modelName(v.model),
        'Effort ' + effortName(v),
      ].join(' · ')
      return item
    })
  )
  $('#metalBudget').textContent = [
    calls + ', drei GPU-Durchläufe je gültiger Lösung.',
    'Je Variante ' +
      (wall_s == null ? 'kein Zeitlimit' : seconds(wall_s)) +
      ' · ' +
      (tokens == null ? 'kein Tokenlimit' : num(tokens) + ' Tokens') +
      '.',
    usd > 0 ? money(usd) + ' je Claude-Variante zum geschätzten API-Tarif.' : 'Kein USD-Limit.',
    usd > 0 && p.variants.some((v) => v.cli !== 'claude-code')
      ? 'Für andere Anbieter gilt kein USD-Limit.'
      : '',
  ]
    .filter(Boolean)
    .join(' ')
  $('#metalCosts').textContent = [
    p.variants.some((v) => !isLocal(v.cli)) ? 'Externe Anbieter können Kosten verursachen.' : '',
    p.variants.some((v) => isLocal(v.cli)) ? 'Prüfe, ob dein lokaler Server Anfragen weiterleitet.' : '',
    tokens == null ? '' : 'Das Tokenlimit wird nach jeder Antwort geprüft.',
    'Formeln und Aufnahme bleiben im lokalen Laufordner. Schließen des Tabs beendet den Lauf nicht.',
  ]
    .filter(Boolean)
    .join(' ')
  $('#metalPrompt').textContent = [entry.settings.task, entry.contract, p.source]
    .filter(Boolean)
    .join('\n\n')
  $('#metalConsent').textContent =
    'Ich gebe die Aufgabe und die Startvorlage für ' +
    (solo ? 'dieses Modell' : 'beide Varianten') +
    ' frei.'
}

async function openMetal(library, size = 16) {
  showModal('Lichtspur · Mac-GPU', $('#metalForm'))
  const modal = $('#modal'),
    form = $('#metal'),
    f = form.elements
  const visible = () => form.isConnected && modal.open
  const setup = $('#metalSetup'),
    next = $('#metalNext'),
    back = $('#metalBack')
  let data
  try {
    data = library ?? (await api('live/library', {}))
    if (!visible()) return
    if (!data.metal?.length) throw Error('Lichtspur ist in dieser Bibliothek nicht verfügbar.')
  } catch (e) {
    if (visible()) $('#metalLoading').textContent = e.message
    return
  }
  $('#metalLoading').hidden = true
  const themes = { 4: 'Glühwürmchen', 16: 'Hafenstadt', 64: 'Polarnacht' }
  for (const { settings } of data.metal) {
    const kib = settings.ram_kib
    f.ram_kib.add(new Option(themes[kib] + ' · ' + kib + ' KiB', kib))
  }
  f.ram_kib.value = size
  const selected = () => data.metal.find(({ settings }) => settings.ram_kib === +f.ram_kib.value)
  function brief() {
    const { settings, contract } = selected()
    $('#metalTask').textContent = settings.task
    $('#metalSource').textContent = [contract, settings.source].filter(Boolean).join('\n\n')
  }
  f.ram_kib.onchange = brief
  brief()
  const defaults = selected().settings
  f.wall_s.value = defaults.wall_s ?? ''
  f.usd.value = defaults.usd ?? ''
  f.tokens.value = defaults.tokens ?? 100000
  $('#metalPlatform').textContent = [
    data.metal_available
      ? 'Paarlauf prüft Metal und die Entwicklerwerkzeuge vor dem Modellaufruf.'
      : 'Für einen Lauf brauchst du einen Mac mit Apple Silicon, Metal und den Entwicklerwerkzeugen.',
    data.enabled
      ? ''
      : 'Starte die Oberfläche mit „python3 -m paarlauf ui --library“, um Live-Läufe freizuschalten.',
  ]
    .filter(Boolean)
    .join(' ')

  const [first, second] = programDefaults(4)
  function model(side, initial) {
    const row = $('#metal' + side)
    const get = programContender(side, initial, row)
    row.querySelector('[name=workflow' + side + ']').closest('label').hidden = true
    return get
  }
  const getA = model('A', first)
  let getB
  const paired = () => f.mode.value === 'pair'
  function updateModels() {
    if (paired()) getB ??= model('B', second)
    $('#metalA legend').textContent = paired() ? 'Variante A' : 'Modell für den Solo-Lauf'
    $('#metalB').disabled = $('#metalB').hidden = !paired()
    const claude = getA().cli === 'claude-code' || (paired() && getB().cli === 'claude-code')
    f.usd.closest('label').hidden = f.usd.disabled = !claude
  }
  form.onchange = (e) => {
    if (e.target === f.mode || e.target.name.startsWith('provider')) updateModels()
  }
  updateModels()

  let preview, fresh
  function page(result) {
    preview = result
    const approve = !!preview
    form.inert = false
    setup.hidden = setup.disabled = approve
    $('#metalApproval').hidden = back.hidden = !approve
    f.confirm.disabled = !approve || !data.metal_available
    f.confirm.closest('label').hidden = !data.metal_available
    f.confirm.checked = false
    next.textContent = !approve ? 'Vorschau' : paired() ? 'Vergleich starten' : 'Solo-Lauf starten'
    next.disabled = approve || !data.enabled
    modal.scrollTop = 0
    const focus = approve ? (f.confirm.disabled ? back : f.confirm) : f.mode
    focus.focus({ preventScroll: true })
  }
  page(null)
  back.onclick = () => {
    error('#metalError', '')
    page(null)
  }
  f.confirm.onchange = () => (next.disabled = f.confirm.disabled || !f.confirm.checked)
  form.onsubmit = async (e) => {
    e.preventDefault()
    if (next.disabled || form.inert || !visible()) return
    error('#metalError', '')
    form.inert = true
    try {
      if (!preview) {
        const entry = selected()
        const contenders = metalContenders(getA(), paired() ? getB() : null)
        const result = await api('live/preview', {
          ...entry.settings,
          contenders,
          wall_s: f.wall_s.value === '' ? null : +f.wall_s.value,
          ...budgetLimits(f.usd.disabled ? '' : f.usd.value, f.tokens.value),
        })
        if (!visible()) return
        if (result.variants.length !== contenders.length)
          throw Error('Die Vorschau passt nicht zum gewählten Modus.')
        showMetalPreview(entry, result)
        fresh = previewGuard()
        page(result)
        return
      }
      if (f.confirm.disabled || !f.confirm.checked) return
      if (!fresh()) throw Error('Vorschau abgelaufen. Bitte erneut prüfen.')
      const request = { id: preview.id, confirm: true }
      f.confirm.checked = false
      next.disabled = true
      let job
      try {
        job = await api('live/start', request)
      } catch (e) {
        throw Error(e.message + ' Prüfe den Laufstatus vor einem neuen Start.')
      }
      const open = visible()
      if (open) modal.close()
      if (!window.PLShell) followId = job.id
      displayJob(job, open)
      pollLive()
    } catch (err) {
      if (!visible()) return
      if (preview) page(null)
      error('#metalError', err.message)
    } finally {
      form.inert = false
    }
  }
}

if (typeof module !== 'undefined') module.exports = { metalContenders }
