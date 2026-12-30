'use strict'

// Both modes use the same controls. File selections and provider-specific field
// state remain on the form. Approval belongs exclusively to the preview flow.
function creationModes(form, submit, steps, options = {}) {
  const header = document.createElement('div')
  header.className = 'setupModes'
  header.innerHTML =
    '<h3>Wie möchtest du den Benchmark einrichten?</h3>' +
    '<div class="setupChoices" role="group" aria-label="Einrichtung wählen">' +
    '<button type="button" data-mode="guided" aria-pressed="false">' +
    icon('list') +
    '<span>Einrichtungsassistent<small>Schritt für Schritt mit Hinweisen und Beispielen</small></span></button>' +
    '<button type="button" data-mode="manual" aria-pressed="false">' +
    icon('gear') +
    '<span>Manuelle Einrichtung<small>Alle Einstellungen direkt bearbeiten</small></span></button></div>' +
    '<div class="setupHelp" tabindex="-1" hidden><span></span><strong></strong><p></p><progress aria-label="Einrichtung"></progress></div>'
  const choices = header.querySelector('.setupChoices')
  let writer
  if (options.draft) {
    choices.insertAdjacentHTML(
      'beforeend',
      '<button type="button" data-mode="ai" aria-pressed="false">' +
        icon('draft') +
        '<span>Mit KI erstellen<small>Idee beschreiben und Entwurf prüfen</small></span></button>'
    )
  }
  form.before(header)
  const controls = document.createElement('div')
  controls.className = 'setupControls'
  controls.innerHTML =
    '<button type="button" class="setupBack">Zurück</button>' +
    '<button type="submit" class="primary setupForward">Weiter ' +
    icon('arrow') +
    '</button>'
  const anchor = options.before || submit
  anchor.before(controls)
  const [back, forward] = controls.querySelectorAll('button')
  if (!options.before) controls.append(submit)
  const help = header.querySelector('.setupHelp')
  const progress = help.querySelector('progress')
  const modes = [...header.querySelectorAll('[data-mode]')]
  let mode = options.initial ?? null,
    index = 0,
    preview = false
  const last = steps.length - 1
  const guided = () => mode === 'guided' && !preview
  function render(focus = false) {
    header.hidden = preview
    header.classList.toggle('setupChosen', !!mode)
    for (const button of modes) button.setAttribute('aria-pressed', String(mode === button.dataset.mode))
    if (mode === 'ai' && !writer) {
      writer = draftWriter(options.draft, (draft) => {
        options.draft.apply(draft)
        form.dispatchEvent(new Event('input', { bubbles: true }))
        mode = 'manual'
        change(0)
      })
      header.append(writer)
    }
    if (writer) {
      writer.hidden = mode !== 'ai'
      if (writer.hidden) writer.dispatchEvent(new Event('hide-writer'))
    }
    form.hidden = !mode || mode === 'ai'
    const active = guided()
    const [title, hint] = steps[index]
    form.classList.toggle('setupGuided', active)
    form.noValidate = active
    steps.forEach(([, , elements], i) => {
      for (const node of elements) node.classList.toggle('setupOmitted', active && index !== i)
    })
    help.hidden = !active
    controls.hidden = !active && !!options.before
    back.hidden = !active || index === 0
    forward.hidden = !active || index === last
    submit.hidden = active && index !== last
    if (active) {
      help.querySelector('span').textContent = 'Schritt ' + (index + 1) + ' von ' + steps.length
      help.querySelector('strong').textContent = title
      help.querySelector('p').textContent = hint
      progress.max = steps.length
      progress.value = index + 1
    }
    if (focus) {
      const target = active
        ? help
        : mode === 'ai'
          ? writer.querySelector('textarea')
          : header.querySelector('[aria-pressed=true]')
      target.focus({ preventScroll: true })
      target.scrollIntoView({ block: target.getBoundingClientRect().top < 0 ? 'start' : 'nearest' })
    }
  }
  function change(i) {
    index = i
    options.onChange?.()
    render(true)
  }
  for (const button of modes)
    button.onclick = () => {
      if (mode === button.dataset.mode) return
      mode = button.dataset.mode
      change(index)
    }
  back.onclick = () => change(index - 1)
  form.addEventListener(
    'submit',
    (event) => {
      if (preview || mode === 'manual') return
      const stop = () => {
        event.preventDefault()
        event.stopImmediatePropagation()
      }
      if (!mode || mode === 'ai' || submit.disabled) return stop()
      // Enter submits a form even with its final action hidden. Check the visible
      // step only, then validate the entire draft again before handing it off.
      const invalid = [...form.elements].find(
        (field) =>
          field.willValidate && !field.validity.valid && (index === last || !field.closest('.setupOmitted'))
      )
      if (invalid) {
        stop()
        const i = steps.findIndex(([, , nodes]) => nodes.some((node) => node.contains(invalid)))
        if (i >= 0 && i !== index) change(i)
        invalid.reportValidity()
        return
      }
      if (index !== last) {
        stop()
        change(index + 1)
      }
    },
    true
  )
  render()
  return {
    preview(value) {
      preview = value
      render()
    },
  }
}

function guideStudy(form) {
  const [task, limits, files] = form.querySelectorAll('fieldset')
  creationModes(
    form,
    form.querySelector('button.primary'),
    [
      [
        'Aufgabe und Umgebung',
        'Was sollen beide Workflows lösen? Halte Modell, Werkzeuge und Startrevision für beide gleich.',
        [task],
      ],
      [
        'Workflows und Budget',
        'Beschreibe genau einen Unterschied, etwa ein zusätzliches Review für B. Jedes Paar umfasst zwei Durchläufe.',
        [limits],
      ],
      [
        'Versuchsgrundlage',
        'Wähle die vier Referenzdateien. Der Browser speichert ihre Prüfsummen. Nach dem Anlegen trägst du die Ergebnisse selbst ein.',
        [files],
      ],
    ],
    { draft: { kind: 'study', apply: (draft) => applyStudyDraft(form, draft) } }
  )
}

function guideSimulation(form) {
  const [task, ...limits] = form.querySelectorAll('fieldset label')
  creationModes(form, form.querySelector('button.primary'), [
    [
      'Beispiel wählen',
      'Beobachte an einem Grenzfall, wie ein zusätzlicher Test das Ergebnis verändert. Es werden keine Modelle aufgerufen.',
      [task, ...form.querySelectorAll('.strategy')],
    ],
    [
      'Umfang festlegen',
      'Starte mit drei Paaren und 60 Sekunden. Mit einem kleineren Zeitlimit kannst du Abbrüche untersuchen.',
      [...limits, form.querySelector('#estimate')],
    ],
  ])
}

// Append one case without parsing and re-serializing existing fixtures.
function caseBuilder(checks, repository = false, whole = null) {
  const box = document.createElement('div')
  box.className = 'wide setupCase'
  box.innerHTML =
    '<label>' +
    (repository ? 'Testbefehl' : 'Eingabe') +
    '<input autocomplete="off"></label>' +
    '<label>' +
    (repository ? 'Erwartete Ausgabe' : 'Erwartetes Ergebnis') +
    '<input autocomplete="off"></label>' +
    '<p class="small"></p><button type="button">+ Testfall hinzufügen</button><small role="status"></small>'
  checks.closest('label').before(box)
  const [input, expected] = box.querySelectorAll('input')
  let dimension, weight
  if (whole) {
    const labels = {
      correctness: 'Korrektheit',
      regression: 'Regression',
      performance: 'Laufzeit',
      resources: 'Ressourcen',
      tools: 'Werkzeuge',
      quality: 'Codequalität',
    }
    const field = (title, node) => {
      const label = document.createElement('label')
      label.textContent = title
      label.append(node)
      box.querySelector('p').before(label)
      return node
    }
    dimension = field('Bewertung', document.createElement('select'))
    for (const [id, title] of Object.entries(labels)) dimension.add(new Option(title, id))
    weight = field(
      'Punkte',
      Object.assign(document.createElement('input'), {
        type: 'number',
        value: 1,
        min: 1,
        max: 100,
        required: true,
      })
    )
  }
  const note = box.querySelector('small')
  input.placeholder = repository ? 'python3 test.py' : 'z. B. 18'
  expected.placeholder = repository ? 'z. B. ok' : 'z. B. true'
  box.querySelector('p').textContent = repository
    ? 'Der Befehl muss mit Status 0 enden. Eine leere Ausgabe ist erlaubt.'
    : 'Zahlen, true, false, null, Listen und Objekte gelten als JSON. Setze Text in doppelte Anführungszeichen, z. B. "Berlin".'
  function pending() {
    const dirty = !!(input.value || expected.value)
    box.classList.toggle('hasCase', dirty)
    input.setCustomValidity(dirty ? 'Füge den Testfall hinzu oder leere beide Felder.' : '')
    note.textContent = ''
  }
  box.oninput = pending
  const add = box.querySelector('button')
  box.onkeydown = (e) => {
    if (e.key === 'Enter' && e.target.tagName === 'INPUT') {
      e.preventDefault()
      if (e.target === input) expected.focus()
      else add.click()
    }
  }
  add.onclick = () => {
    const source = checks.value.trim() || '[]'
    let rows
    try {
      rows = JSON.parse(source)
    } catch {}
    if (!Array.isArray(rows)) {
      note.textContent = 'Prüfe zuerst die vorhandene JSON-Liste.'
      return
    }
    const limit = repository ? 8 : 16
    if (rows.length >= limit) {
      note.textContent = 'Maximal ' + limit + ' Testfälle möglich.'
      return
    }
    let entry
    if (repository) {
      if (!input.value.trim()) {
        note.textContent = 'Gib einen Testbefehl ein.'
        return
      }
      if (whole?.() && !weight.reportValidity()) return
      entry = JSON.stringify({
        command: input.value,
        expected: expected.value,
        ...(whole?.() ? { dimension: dimension.value, weight: +weight.value } : {}),
      })
    } else {
      try {
        JSON.parse(input.value)
        JSON.parse(expected.value)
      } catch {
        note.textContent = 'Eingabe und Ergebnis müssen je ein gültiger JSON-Wert sein.'
        return
      }
      entry = '{"input": ' + input.value.trim() + ', "expected": ' + expected.value.trim() + '}'
    }
    checks.value = source.slice(0, -1).trimEnd() + (rows.length ? ',' : '') + '\n  ' + entry + '\n]'
    input.value = expected.value = ''
    pending()
    checks.dispatchEvent(new Event('input', { bubbles: true }))
    note.textContent = 'Testfall ' + (rows.length + 1) + ' hinzugefügt.'
    input.focus()
  }
  return (enabled) => {
    for (const node of [dimension, weight]) node.parentElement.hidden = node.disabled = !enabled
  }
}
