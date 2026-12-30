'use strict'

;(() => {
  const maxBytes = 4 * 1024 * 1024
  function manifest(values) {
    const metadata = {}
    for (const key of ['id', 'title', 'license', 'version', 'author']) {
      const value = values[key]?.trim()
      if (value) metadata[key] = value
    }
    return metadata
  }
  function acceptable(files) {
    return (
      files.length > 0 &&
      files.length <= 100 &&
      files.every((f) => f.size > 0 && f.size <= 256 * 1024) &&
      files.reduce((total, f) => total + f.size, 0) <= maxBytes
    )
  }
  function result(row) {
    const price = row.work_usd == null ? 'unbekannt' : row.work_usd.toLocaleString('de-DE') + ' USD'
    const duration = row.work_s == null ? 'Zeit unbekannt' : row.work_s.toLocaleString('de-DE') + ' s'
    return [
      row.id,
      row.provider,
      row.workflow,
      row.rank ? 'Platz ' + row.rank : 'ohne Rang',
      row.accepted + ' von ' + row.planned + ' bestanden',
      duration,
      'Kosten ' + price,
    ]
      .filter(Boolean)
      .join(' · ')
  }
  if (typeof module !== 'undefined') {
    module.exports = { manifest, acceptable, result }
    return
  }

  function add(parent, tag, text = '', cls = '') {
    const node = document.createElement(tag)
    node.textContent = text
    node.className = cls
    parent.append(node)
    return node
  }
  function field(parent, title, attrs = {}, cls = '') {
    const label = add(parent, 'label', title, cls)
    const input = add(label, 'input')
    Object.assign(input, { spellcheck: false }, attrs)
    return input
  }
  function button(parent, title, handler, cls = '') {
    const node = add(parent, 'button', title, cls)
    node.type = 'button'
    node.onclick = handler
    return node
  }
  function download(text, name, type = 'application/json') {
    const anchor = document.createElement('a')
    anchor.href = URL.createObjectURL(new Blob([text], { type: type + ';charset=utf-8' }))
    anchor.download = name
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(anchor.href), 5000)
  }
  async function utf8(file) {
    return new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
  }
  function inspect(panel, doc, post, importing) {
    add(panel, 'h3', doc.title + ' · ' + doc.version)
    add(
      panel,
      'p',
      [
        doc.id,
        doc.license,
        doc.author,
        doc.tasks.length === 1 ? '1 Aufgabe' : doc.tasks.length + ' Aufgaben',
      ]
        .filter(Boolean)
        .join(' · ')
    )
    add(panel, 'small', 'SHA-256 · ' + doc.sha256)
    add(
      panel,
      'p',
      importing
        ? 'Prüfe Quelle, Lizenz, Anweisungen und Tests. Die Prüfsumme bestätigt den Inhalt. Sie belegt keine Urheberschaft.'
        : 'Die Datei enthält die Aufgaben mit Startcode und Tests im Klartext. Entferne vertrauliche Inhalte vor der Weitergabe.',
      'note'
    )
    for (const entry of doc.tasks) {
      const details = add(panel, 'details'),
        task = entry.template
      add(details, 'summary', task.name)
      add(details, 'small', 'SHA-256 · ' + entry.sha256)
      add(details, 'pre', JSON.stringify(task, null, 2))
    }
    const text = JSON.stringify(doc)
    const row = add(panel, 'div', '', 'row')
    button(row, 'Sammlung herunterladen', () => download(text, doc.id + '-' + doc.version + '.json'))
    if (importing) {
      const save = button(
        row,
        'Als eigene Vorlagen speichern',
        async () => {
          save.disabled = true
          try {
            const saved = await post('import', { text, sha256: doc.sha256, confirm: true })
            status.textContent =
              (saved.added === 1 ? '1 neue Vorlage' : saved.added + ' neue Vorlagen') +
              ' in der Bibliothek. Kein Lauf gestartet.'
          } catch {
            status.textContent =
              'Speichern fehlgeschlagen. Prüfe Version, vorhandene Dateien und Schreibrechte.'
            save.disabled = false
          }
        },
        'primary'
      )
      const status = add(panel, 'output')
    }
  }

  function collection(panel, post, importing) {
    const form = add(panel, 'form')
    const preview = add(panel, 'div', '', 'communityPreview')
    let revision = 0
    form.oninput = () => {
      revision++
      preview.replaceChildren()
    }
    async function check(request) {
      const ticket = ++revision
      preview.replaceChildren()
      const status = add(preview, 'output', 'Prüfung läuft …')
      try {
        const doc = await request()
        if (revision !== ticket || !panel.isConnected) return
        preview.replaceChildren()
        inspect(preview, doc, post, importing)
      } catch {
        status.textContent = importing
          ? 'Prüfung fehlgeschlagen. Prüfe Format, Größe, Prüfsummen und gegebenenfalls den GitHub-Link.'
          : 'Sammlung ungültig. Prüfe Angaben, Vorlagen und doppelte Namen.'
      }
    }
    if (importing) {
      add(form, 'p', 'Wähle eine Sammlung bis 4 MiB. Der Import wird erst nach der Vorschau gespeichert.')
      const file = field(form, 'Lokale Sammlung', { type: 'file', accept: '.json,application/json' })
      file.onchange = () => {
        const selected = file.files[0]
        if (!selected) return
        if (selected.size > maxBytes) {
          preview.textContent = 'Die Sammlung ist größer als 4 MiB.'
          return
        }
        check(async () => post('verify', { text: await utf8(selected) }))
      }
      const url = field(form, 'Alternativ von GitHub', {
        type: 'url',
        placeholder: 'https://github.com/owner/repo/blob/<40-stelliger Commit>/sammlung.json',
      })
      add(
        form,
        'p',
        '„Von GitHub laden“ sendet eine Anfrage an raw.githubusercontent.com. Nur öffentliche JSON-Dateien an einem festen Commit werden akzeptiert.',
        'small'
      )
      button(form, 'Von GitHub laden', () => check(() => post('fetch', { url: url.value.trim() })))
      form.onsubmit = (e) => e.preventDefault()
    } else {
      add(
        form,
        'p',
        'Exportiere einzelne Aufgaben aus der Benchmark-Bibliothek. Wähle bis zu 100 dieser JSON-Dateien für deine Sammlung aus.'
      )
      const fields = add(form, 'fieldset')
      field(fields, 'Kennung', { name: 'id', placeholder: 'meine-sammlung', required: true })
      field(fields, 'Titel', { name: 'title', required: true })
      field(fields, 'Version', { name: 'version', value: '1.0.0', required: true })
      field(fields, 'Lizenz', { name: 'license', placeholder: 'z. B. MIT', required: true })
      field(fields, 'Öffentlicher Benutzername (optional)', { name: 'author' })
      const uploads = field(fields, 'Vorlagen', {
        type: 'file',
        accept: '.json,application/json',
        multiple: true,
        required: true,
      })
      add(form, 'button', 'Sammlung prüfen', 'primary').type = 'submit'
      form.onsubmit = (e) => {
        e.preventDefault()
        const files = [...uploads.files]
        if (!acceptable(files)) {
          preview.textContent = 'Erlaubt sind 1–100 Vorlagen bis je 256 KiB und insgesamt 4 MiB.'
          return
        }
        const metadata = manifest(Object.fromEntries(new FormData(form)))
        check(async () => post('pack', { manifest: metadata, tasks: await Promise.all(files.map(utf8)) }))
      }
    }
  }

  async function reports(panel, api, post) {
    add(
      panel,
      'p',
      'Wähle eine oder mehrere Studien aus. Lade einen HTML-Bericht oder die beiden Dateien für ein statisches Leaderboard herunter. Die Dateien bleiben lokal.'
    )
    const list = add(panel, 'div', '', 'communityStudies')
    const status = add(panel, 'output', 'Studien laden …')
    let entries
    try {
      entries = await api('GET', '/api/studies')
    } catch {
      status.textContent = 'Studien konnten nicht geladen werden.'
      return
    }
    status.textContent = ''
    const controls = entries.map(({ report }) => {
      const title =
        report.task_id +
        ' · ' +
        (report.origin === 'synthetic' ? 'synthetisch' : 'lokal') +
        ' · ' +
        report.study_id.slice(-8)
      return { report, box: field(list, title, { type: 'checkbox' }, 'confirm') }
    })
    let revision = 0
    list.oninput = () => {
      revision++
      preview.replaceChildren()
      status.textContent = ''
    }
    const show = button(
      panel,
      'Export prüfen',
      async () => {
        const ticket = ++revision
        const reports = controls.filter((row) => row.box.checked).map((row) => row.report)
        if (!reports.length || reports.length > 100) {
          status.textContent = 'Wähle 1 bis 100 Studien aus.'
          return
        }
        show.disabled = true
        status.textContent = 'Export wird geprüft …'
        preview.replaceChildren()
        try {
          const data = await post('export', { reports })
          if (revision !== ticket || !panel.isConnected) return
          status.textContent = ''
          add(
            preview,
            'p',
            'Der Export ersetzt Aufgaben und Varianten durch Kennungen. Er enthält Messwerte, Prüfsummen und die Herkunft der Daten. Prüfe die Dateien vor der Veröffentlichung.',
            'note'
          )
          for (const study of data.board.studies) {
            add(
              preview,
              'h3',
              study.task + ' · ' + (study.reproducible ? 'Nachgerechnet' : 'Reproduktion nicht belegt')
            )
            for (const row of study.variants) add(preview, 'p', result(row))
          }
          const row = add(preview, 'div', '', 'row')
          button(
            row,
            'HTML-Bericht herunterladen',
            () => download(data.html, 'index.html', 'text/html'),
            'primary'
          )
          button(row, 'Leaderboard-JSON herunterladen', () => download(data.json, 'leaderboard.json'))
        } catch {
          if (revision === ticket)
            status.textContent =
              'Prüfe doppelte Studien und geänderte Daten. Öffne die Werkzeuge erneut, um die Liste zu aktualisieren.'
        } finally {
          show.disabled = false
        }
      },
      'primary'
    )
    const preview = add(panel, 'div', '', 'communityPreview')
  }

  function render(container, api) {
    container.replaceChildren()
    const root = add(container, 'div', '', 'communityPanel')
    add(root, 'h2', 'Sammlungen und öffentliche Berichte')
    const tabs = add(root, 'div', '', 'row')
    const body = add(root, 'div')
    const post = (path, data) => api('POST', '/api/community/' + path, data)
    for (const [name, fn] of [
      ['Sammlung prüfen', (panel) => collection(panel, post, true)],
      ['Sammlung erstellen', (panel) => collection(panel, post, false)],
      ['Berichte teilen', (panel) => reports(panel, api, post)],
    ]) {
      const select = button(tabs, name, () => {
        for (const tab of tabs.children) tab.setAttribute('aria-pressed', String(tab === select))
        body.replaceChildren()
        fn(add(body, 'div'))
      })
    }
    tabs.firstElementChild.click()
  }

  window.PLCommunity = { title: 'Community', render }
})()
