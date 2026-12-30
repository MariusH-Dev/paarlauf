'use strict'

// Only the description and explicit model selection leave this panel. The
// underlying editor owns the candidate settings and the separate run approval.
const draftKinds = {
  program: [
    'Beschreibe Eingabe, Ausgabe und Grenzfälle. Nenne gewünschte Sprachen und Ressourcen oder lass die KI Vorschläge machen.',
    'Lies eine Zeile ganzer Zahlen. Gib die längste aufsteigende Teilfolge aus. Python oder C++, 256 MiB.',
    'Übernimmt Aufgabe, Beispiel, Sprachen, Ressourcen, verdeckte Tests, Referenzprogramm und Richtlinien. Prüfe den Quelltext vor der lokalen Ausführung.',
  ],
  function: [
    'Beschreibe die gewünschte JavaScript-Funktion.',
    'Fasse überlappende Zeitintervalle zusammen. Berücksichtige unsortierte und leere Listen.',
    'Übernimmt Titel, Funktion, Startcode, Aufgabe, Tests und Richtlinien. Die Codebewertung bleibt optional.',
  ],
  git: [
    'Nenne den Funktionsnamen und das erwartete Verhalten. Die Datei wählst du danach selbst.',
    'isEligible(age) soll nur ganze Zahlen ab 18 akzeptieren. Teste auch null und Text.',
    'Übernimmt Titel, Funktionsname, Aufgabe, Tests und Richtlinien. Prüfe, ob sie zur ausgewählten Git-Datei passen.',
  ],
  repository: [
    'Nenne relative Dateipfade, gewünschte Änderung und verfügbare Testbefehle.',
    'In cart.py soll total(items) doppelte Artikel richtig zählen. Prüfe das mit Python 3.',
    'Übernimmt Aufgaben-ID, Pfade, Aufgabe und Befehle. Prüfe alle Pfade und Befehle vor der Freigabe. Repository und Commit wählst du selbst.',
  ],
  study: [
    'Beschreibe Aufgabe, Erfolgskriterien und den Unterschied zwischen A und B.',
    'Vergleiche bei der Zusammenfassung eines Supporttickets eine direkte Antwort mit einer zweiten Prüfung auf fehlende Informationen.',
    'Ersetzt Aufgabe, Aufgabenart, Workflows und vier Referenzdateien. Trage deine tatsächliche Umgebung selbst ein.',
  ],
}
const draftLabels = {
  task_id: 'Aufgabe',
  task_class: 'Aufgabenart',
  name: 'Name',
  task: 'Prompt für beide Varianten',
  example: 'Sichtbares Beispiel',
  program: 'Sprachen, Ressourcen und private Referenzlösung',
  function: 'Funktion',
  starter: 'Startcode',
  files: 'Freizugebende Dateipfade',
  visible: 'Sichtbarer Testbefehl',
  checks: 'Verdeckte Tests',
  guidelines: 'Richtlinien für die optionale Codebewertung',
  a: 'Workflow A',
  b: 'Workflow B',
  prompt: 'Aufgabenbeschreibung',
  fixtures: 'Ausgangsdaten',
  rubric: 'Bewertungsregeln',
  hidden_checks: 'Verdeckte Tests',
}

function draftWriter({ kind }, apply) {
  const box = document.createElement('div')
  box.className = 'aiWriter'
  const [hint, example, scope] = draftKinds[kind]
  box.innerHTML =
    '<label>Was soll der Benchmark messen?<span class="aiHint"></span>' +
    '<textarea rows="4" maxlength="8192" autocomplete="off"></textarea></label>' +
    '<div class="aiModels"><label>Entwurf erstellen mit<select name="provider"></select></label>' +
    '<label>Modell<select name="draftModel" disabled></select><input name="custom" aria-label="Eigene Modell-ID für den Entwurf" hidden maxlength="256"></label></div>' +
    '<p class="aiInfo"></p><label class="confirm"><input type="checkbox" autocomplete="off" disabled><span></span></label>' +
    '<div class="aiActions"><span role="status"></span><button type="button" class="primary aiGenerate" disabled>Entwurf erstellen</button></div>' +
    '<div class="aiPreview" hidden><h4>Entwurf prüfen</h4><dl></dl><p></p>' +
    '<button type="button" class="primary aiApply">In den Editor übernehmen</button></div>'
  const get = (selector) => box.querySelector(selector)
  const description = get('textarea'),
    provider = get('[name=provider]'),
    model = get('[name=draftModel]'),
    custom = get('[name=custom]')
  const consent = get('[type=checkbox]'),
    submit = get('.aiGenerate'),
    status = get('[role=status]'),
    preview = get('.aiPreview')
  get('.aiHint').textContent = hint
  description.placeholder = example
  for (const id of ['codex', 'claude-code', 'lmstudio', 'ollama', 'pi']) {
    provider.add(new Option(providerName(id) + (isLocal(id) ? ' · lokal' : ' · CLI'), id))
  }
  let serial = 0,
    busy = false,
    enabled = false,
    proposal
  const selection = () => (custom.hidden ? model.value : custom.value.trim())
  function update() {
    const valid =
      description.value.trim() && new TextEncoder().encode(description.value.trim()).length <= 8192
    consent.disabled = busy || !enabled || !valid || !selection()
    submit.disabled = consent.disabled || !consent.checked
    get('.confirm span').textContent =
      'Eine Anfrage an ' +
      providerName(provider.value) +
      (selection() ? ' · ' + selection() : '') +
      ' erlauben. Der Benchmark startet später separat.'
  }
  function reset() {
    proposal = null
    preview.hidden = true
    consent.checked = false
    status.textContent =
      new TextEncoder().encode(description.value.trim()).length > 8192
        ? 'Beschreibung auf 8 KiB kürzen.'
        : ''
    update()
  }
  function select() {
    custom.hidden = model.value !== 'custom'
    custom.placeholder = provider.value === 'pi' ? 'anbieter/modell-id' : 'Modell-ID'
    reset()
  }
  async function load() {
    const token = ++serial,
      id = provider.value,
      local = isLocal(id)
    enabled = false
    model.disabled = true
    custom.value = ''
    custom.hidden = true
    model.replaceChildren(new Option('Modellliste wird geladen …', ''))
    reset()
    const info = get('.aiInfo')
    info.textContent = 'Verfügbarkeit prüfen …'
    let live
    try {
      live = await api('live')
    } catch {
      if (token === serial) info.textContent = 'Server nicht erreichbar. Prüfe die lokale Sitzung.'
      return
    }
    if (token !== serial) return
    if (!live.enabled) {
      info.textContent = 'KI-Entwürfe sind offline deaktiviert. Starte Paarlauf mit --library oder --repo.'
      model.replaceChildren(new Option('Offline', ''))
      return
    }
    let ids = id === 'claude-code' ? ['sonnet', 'haiku', 'opus', 'fable'] : []
    if (local || id === 'codex') {
      try {
        ids = (await api('live/models', { provider: id })).models
      } catch {}
      if (token !== serial) return
    }
    if (local && !ids.length) {
      info.textContent =
        'Kein lokales Modell gefunden. Starte den Server von ' +
        providerName(id) +
        ' und lade die Liste erneut.'
      model.replaceChildren(new Option('Keine Modelle', ''))
      const retry = document.createElement('button')
      retry.type = 'button'
      retry.textContent = 'Liste neu laden'
      retry.onclick = load
      info.append(' ', retry)
      return
    }
    model.replaceChildren(...ids.map((name) => new Option(name, name)))
    if (!local) model.add(new Option('Eigene Modell-ID', 'custom'))
    model.disabled = id === 'pi'
    enabled = true
    info.textContent =
      'Nur deine Beschreibung und Formatvorgaben gehen an das Modell. Keine Dateien oder bisherigen Eingaben. ' +
      (local
        ? 'Prüfe, ob dein lokaler Server Anfragen weiterleitet.'
        : 'Die angemeldete CLI kann Kontingent verbrauchen oder Kosten verursachen. ' +
          (id === 'claude-code'
            ? 'Claude-Limit für den Entwurf ca. 1 USD.'
            : 'Kein USD-Limit für den Entwurf.'))
    select()
  }
  function show(draft) {
    const list = get('dl')
    list.replaceChildren()
    for (const [key, title] of Object.entries(draftLabels)) {
      const value = draft[key]
      if (value === undefined || value === '') continue
      const dt = document.createElement('dt'),
        dd = document.createElement('dd')
      dt.textContent = title
      if (key === 'checks' && kind !== 'program') {
        const columns = document.createElement('div')
        columns.className = 'aiCases'
        const cell = (tag, text) => {
          const item = document.createElement(tag)
          item.textContent = text
          columns.append(item)
        }
        cell('strong', kind === 'repository' ? 'Befehl' : 'Eingabe')
        cell('strong', 'Erwartetes Ergebnis')
        for (const row of value) {
          cell('code', kind === 'repository' ? row.command : JSON.stringify(row.input))
          cell('code', JSON.stringify(row.expected))
        }
        dd.append(columns)
      } else if (kind === 'program' && ['program', 'example', 'checks'].includes(key)) {
        dd.textContent =
          key === 'program'
            ? value.languages.map((k) => programLanguages[k]).join(' · ') +
              '\n' +
              value.limits.cpus +
              ' CPU · ' +
              value.limits.memory_mib +
              ' MiB · ' +
              value.limits.seconds +
              ' s\n' +
              programLanguages[value.reference.language] +
              '\n' +
              value.reference.source
            : JSON.stringify(value, null, 2)
      } else dd.textContent = Array.isArray(value) ? value.join('\n') : value
      list.append(dt, dd)
    }
    get('.aiPreview p').textContent = scope + ' Prüfe die erwarteten Ergebnisse auf fachliche Fehler.'
    proposal = draft
    preview.hidden = false
    if (box.getClientRects().length) preview.scrollIntoView({ block: 'start' })
  }
  submit.onclick = async () => {
    if (busy || submit.disabled || !consent.checked) return
    const request = {
      kind,
      description: description.value.trim(),
      provider: provider.value,
      model: selection(),
      confirm: true,
    }
    busy = true
    reset()
    description.disabled = provider.disabled = model.disabled = custom.disabled = true
    status.textContent = 'Entwurf wird erstellt … bis zu 120 Sekunden.'
    try {
      const result = await api('setup/draft', request)
      if (!box.isConnected) return
      const errors = {
        format:
          'Der Entwurf passt nicht zum Prüfverfahren. Präzisiere die Aufgabe oder wähle ein anderes Modell.',
        provider: 'Modellaufruf fehlgeschlagen. Prüfe Anmeldung, Modell und Verfügbarkeit.',
        timeout: 'Zeitlimit erreicht. Versuche eine kürzere Beschreibung.',
        cancelled: 'Erstellung abgebrochen.',
      }
      const usage = result.usage
      status.textContent =
        (result.error ? errors[result.error] : 'Entwurf erstellt') +
        (usage?.tokens != null ? ' · ' + num(usage.tokens) + ' Tokens' : '') +
        (usage?.cost_usd != null ? ' · ' + money(usage.cost_usd) : '')
      if (result.draft) show(result.draft)
    } catch (error) {
      status.textContent = error.message
    } finally {
      busy = false
      description.disabled = provider.disabled = custom.disabled = false
      model.disabled = provider.value === 'pi'
      update()
    }
  }
  get('.aiApply').onclick = () => {
    if (!proposal || busy) return
    apply(proposal)
    reset()
  }
  description.oninput = custom.oninput = reset
  provider.onchange = load
  model.onchange = select
  consent.onchange = update
  box.addEventListener('hide-writer', () => {
    consent.checked = false
    update()
  })
  load()
  return box
}

function applyStudyDraft(form, draft) {
  for (const key of ['task_id', 'task_class', 'a', 'b']) form.elements[key].value = draft[key]
  for (const key of ['prompt', 'fixtures', 'rubric', 'hidden_checks']) {
    const field = form.elements[key]
    const label = field.closest('label')
    form.querySelector('[data-file=' + key + ']')?.remove()
    const editor = document.createElement('span')
    editor.className = 'aiFile wide'
    editor.dataset.file = key
    editor.innerHTML = '<textarea rows="4"></textarea><button type="button">Text herunterladen</button>'
    const text = editor.querySelector('textarea')
    text.value = draft[key]
    text.setAttribute('aria-label', draftLabels[key] + ' bearbeiten')
    text.oninput = () => {
      const files = new DataTransfer()
      files.items.add(new File([text.value], key + '.txt', { type: 'text/plain' }))
      field.files = files.files
    }
    editor.querySelector('button').onclick = () => {
      const link = document.createElement('a')
      link.href = URL.createObjectURL(field.files[0])
      link.download = key + '.txt'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    }
    field.onchange = () => editor.remove()
    label.after(editor)
    text.oninput()
  }
}
