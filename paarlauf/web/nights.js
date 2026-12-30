'use strict'

;(() => {
  const states = {
    draft: 'Entwurf',
    approved: 'Freigegeben',
    running: 'Läuft',
    paused: 'Pausiert',
    stopping: 'Stopp angefordert',
    done: 'Abgeschlossen',
    cancelled: 'Abgebrochen',
    failed: 'Fehler',
    expired: 'Abgelaufen',
    invalid: 'Freigabe ungültig',
  }
  const workflows = {
    direct: 'Direkt',
    'test-review': 'Mit Test-Review',
    'self-check': 'Mit Selbstprüfung',
  }
  const providers = {
    'claude-code': 'Claude Code',
    codex: 'Codex',
    pi: 'Pi',
    lmstudio: 'LM Studio',
    ollama: 'Ollama',
  }
  const weekdays = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']
  const fmt = (n) => (n == null ? 'unbekannt' : n.toLocaleString('de-DE', { maximumFractionDigits: 8 }))
  const matrix = (variants, tasks, repeats) =>
    variants +
    (variants === 1 ? ' Variante' : ' Varianten') +
    ' × ' +
    tasks +
    (tasks === 1 ? ' Aufgabe' : ' Aufgaben') +
    ' × ' +
    repeats +
    (repeats === 1 ? ' Runde' : ' Runden')
  const utcTime = (value) => new Date(value + 'Z').toISOString()
  function windowText(start, end, zone = Intl.DateTimeFormat().resolvedOptions().timeZone) {
    if (![start, end].every((t) => Number.isFinite(Date.parse(t)))) return 'Zeitfenster unbekannt'
    function range(timeZone) {
      const stamp = new Intl.DateTimeFormat('de-DE', { dateStyle: 'short', timeStyle: 'short', timeZone })
      return stamp.format(new Date(start)) + ' – ' + stamp.format(new Date(end)) + ' ' + timeZone
    }
    return zone === 'UTC' ? range('UTC') : range(zone) + ' · ' + range('UTC')
  }
  function nightState(item, busy, now = Date.now()) {
    if (item.state === 'approved') {
      if (now >= Date.parse(item.end)) return '◷ Abgelaufen'
      if (now < Date.parse(item.start)) return '✓ Freigegeben · geplant'
      if (busy) return '◷ Zurückgestellt · anderer Lauf aktiv'
      return '✓ Freigegeben · wartet auf Start'
    }
    const icon = {
      draft: '○',
      running: '●',
      paused: 'Ⅱ',
      stopping: '◷',
      done: '✓',
      cancelled: '×',
      expired: '◷',
    }
    return (icon[item.state] || '!') + ' ' + (states[item.state] || 'Unbekannt')
  }
  const describe = (v) =>
    [
      providers[v.cli],
      v.model,
      v.effort === 'server-default' ? 'Standard' : v.effort,
      workflows[v.workflow],
    ].join(' · ')
  function estimate(profiles, tasks, repeats, tokens, usd) {
    const studies = tasks * repeats
    const priced = profiles.filter((v) => v.cli === 'claude-code').length * studies
    const runs = profiles.length * studies
    return {
      runs,
      tokens: runs * tokens,
      usd: Number((priced * usd).toPrecision(14)),
      unpriced: runs - priced,
    }
  }
  function summaryLine(result) {
    const price =
      result.work_usd == null
        ? 'Gesamtkosten unbekannt · Claude ' +
          fmt(result.priced_usd) +
          ' USD · ' +
          fmt(result.unpriced_runs) +
          ' ohne Preis'
        : 'Gesamtkosten ' + fmt(result.work_usd) + ' USD'
    return fmt(result.accepted) + ' akzeptiert · Tokens ' + fmt(result.tokens) + ' · ' + price
  }
  if (typeof module !== 'undefined')
    module.exports = { estimate, utcTime, summaryLine, windowText, nightState }
  if (typeof window === 'undefined') return

  function add(parent, tag, text = '', cls = '') {
    const element = document.createElement(tag)
    element.textContent = text
    if (cls) element.className = cls
    parent.append(element)
    return element
  }
  function field(parent, title, type = 'text', value = '') {
    const label = add(parent, 'label', title)
    const input = add(label, 'input')
    Object.assign(input, { type, value, required: true })
    return input
  }
  function check(parent, title, value, checked = false) {
    const label = add(parent, 'label', '', 'nightCheck')
    const box = add(label, 'input')
    Object.assign(box, { type: 'checkbox', value, checked })
    add(label, 'span', title)
    return box
  }
  function select(parent, title, options) {
    const node = add(add(parent, 'label', title), 'select')
    for (const [k, v] of Object.entries(options)) node.add(new Option(v, k))
    return node
  }
  function render(container, api) {
    const root = add(container, 'div', '', 'nightPanel')
    const call = (action, data = {}) => api('POST', '/api/nights/' + action, data)
    const notice = add(root, 'div', '', 'note')
    notice.hidden = true
    notice.setAttribute('role', 'status')
    function show(message) {
      notice.textContent = message
      notice.hidden = !message
      if (message) notice.scrollIntoView({ block: 'nearest' })
    }
    function button(parent, title, fn, cls = '') {
      const b = add(parent, 'button', title, cls)
      b.type = 'button'
      b.onclick = async () => {
        b.disabled = true
        show('')
        try {
          await fn()
        } catch (e) {
          show(e.message || 'Bitte prüfe die Eingaben und versuche es erneut.')
        } finally {
          b.disabled = false
        }
      }
      return b
    }
    const header = add(root, 'div', '', 'row')
    add(header, 'h3', 'Warteschlange')
    const reload = button(header, 'Aktualisieren', refresh, 'plain spacer')
    const hint = add(root, 'p', '', 'small')
    const list = add(root, 'div')
    const detail = add(root, 'div')
    const setup = add(root, 'div')
    let enabled = false,
      revision = 0,
      statusRequest = 0,
      previousList,
      openItem,
      origin,
      selection
    function state(item) {
      const current = window.PLRuns?.current()
      return nightState(
        item,
        current?.connected &&
          current.job?.id !== item.id &&
          ['running', 'stopping'].includes(current.job?.state)
      )
    }
    function closePreview(restore = true) {
      revision++
      detail.replaceChildren()
      setup.hidden = false
      openItem = null
      if (restore) (origin?.isConnected ? origin : header.querySelector('button')).focus()
    }
    const page = container.closest('dialog') || container.parentElement
    page.addEventListener(page.tagName === 'DIALOG' ? 'close' : 'pl-leave', () => {
      selection = null
      closePreview(false)
    })
    function focusSelection() {
      if (!selection || page.hidden || !root.isConnected) return
      const target = Array.from(list.querySelectorAll('[data-night]')).find(
        (el) => el.dataset.night === selection
      )
      if (target) target.focus()
      else show('Diese Nacht ist nicht mehr in der Warteschlange.')
      selection = null
    }
    if (window.PLShell)
      window.PLNights.reveal = (id) => {
        selection = id
        if (previousList) refresh().catch(() => show('Warteschlange nicht erreichbar.'))
      }
    async function refresh() {
      if (!previousList) return initialize()
      const request = ++statusRequest
      const result = await call('status')
      if (request === statusRequest) drawEntries(result.entries)
    }
    async function inspect(item, trigger, ticket) {
      let pending
      if (item.state === 'paused') {
        const { series } = await api('POST', '/api/live/series-history', {})
        const journal = series.find((s) => s.id === item.id && s.night && !s.budget_blocked)
        pending = journal?.queue.filter((row) => row.state === 'pending') ?? []
      }
      if (ticket !== revision || !root.isConnected) return
      origin = trigger
      preview(item, pending)
    }
    function drawEntries(entries) {
      if (
        openItem &&
        (!entries.some((item) => item.id === openItem.id && item.state === openItem.state) ||
          (openItem.canApprove && Date.parse(openItem.end) <= Date.now()))
      ) {
        closePreview(false)
        show('Der Status oder das Zeitfenster hat sich geändert. Öffne die Details erneut.')
      }
      const key = JSON.stringify([entries, entries.map(state)])
      if (previousList === key) return focusSelection()
      previousList = key
      list.replaceChildren()
      if (!entries.length)
        add(
          list,
          'p',
          'Noch keine Nacht geplant. Lege zwei Profile an und wähle unten eine Aufgabe.',
          'small'
        )
      for (const item of entries) {
        const row = add(list, 'div', '', 'nightRow')
        const info = add(row, 'div')
        add(info, 'strong', item.name)
        add(info, 'p', windowText(item.start, item.end), 'small')
        if (item.retries) add(info, 'p', 'Erneute Infrastrukturprüfungen · ' + fmt(item.retries), 'small')
        if (item.summary) add(info, 'p', summaryLine(item.summary), 'small')
        add(row, 'span', state(item), 'badge')
        const draft = ['draft', 'paused'].includes(item.state)
        const trigger = button(row, draft ? 'Prüfen' : 'Details', async () => {
          closePreview(false)
          const ticket = ++revision
          await inspect(await call('preview', { id: item.id }), trigger, ticket)
        })
        trigger.setAttribute('aria-label', (draft ? 'Prüfen' : 'Details') + ' · ' + item.name)
        trigger.dataset.night = item.id
        if (draft || ['approved', 'running'].includes(item.state))
          button(
            row,
            'Abbrechen',
            async () => {
              if (
                !window.confirm(
                  'Diese Nacht abbrechen? Bereits gestartete Aufrufe können Kosten verursachen.'
                )
              )
                return
              closePreview(false)
              await call('cancel', { id: item.id })
              await refresh()
            },
            'plain'
          )
      }
      focusSelection()
    }
    function preview(item, pending) {
      setup.hidden = true
      detail.replaceChildren()
      const box = add(detail, 'div', '', 'nightPreview')
      const head = add(box, 'div', '', 'row')
      const title = add(head, 'h3', item.name + ' · ' + state(item))
      title.tabIndex = -1
      button(head, 'Schließen', () => closePreview(), 'plain spacer')
      const c = item.config,
        r = item.reservation
      add(box, 'p', windowText(item.start, item.end))
      add(box, 'p', 'Erlaubte Wochentage in UTC · ' + item.weekdays.map((i) => weekdays[i - 1]).join(', '))
      add(
        box,
        'p',
        matrix(c.contenders.length, c.tasks.length, c.repeats) +
          ' = ' +
          fmt(r.runs) +
          ' Läufe · bis zu ' +
          fmt(r.max_calls) +
          ' Modellaufrufe · ' +
          fmt(c.wall_s) +
          ' s je Lauf'
      )
      if (pending)
        add(
          box,
          'p',
          pending.length
            ? 'Fortsetzung · ' +
                fmt(pending.length * c.contenders.length) +
                ' offene Slots. Bereits gestartete Aufgaben bleiben unverändert.'
            : 'Keine sicher fortsetzbaren Aufgaben gefunden. Prüfe die Ergebnisse und das Budget.',
          'note'
        )
      add(
        box,
        'p',
        'Reserviert für die ganze Serie · ' +
          fmt(r.tokens) +
          ' von ' +
          fmt(item.total_tokens) +
          ' Tokens · Claude ' +
          fmt(r.claude_usd) +
          ' von ' +
          fmt(item.total_usd) +
          ' USD · ' +
          fmt(r.unpriced_runs) +
          ' von ' +
          fmt(item.max_unpriced) +
          ' Läufen ohne Preis'
      )
      add(
        box,
        'p',
        'Je Lauf ' +
          fmt(c.tokens) +
          ' Tokens · Claude bis ' +
          fmt(c.usd) +
          ' USD · Infrastrukturprüfungen wiederholen ' +
          fmt(item.retries) +
          ' / ' +
          fmt(item.max_retries) +
          (item.notify ? ' · macOS-Mitteilung aktiv' : ''),
        'small'
      )
      add(box, 'h3', 'Empfänger')
      c.contenders.forEach((v, i) => add(box, 'p', 'ABCDEFGH'[i] + ' · ' + describe(v)))
      add(box, 'h3', 'Aufgaben und Startcode')
      for (const t of c.tasks) {
        const details = add(box, 'details')
        add(details, 'summary', t.name)
        add(details, 'p', t.task)
        add(details, 'pre', t.source)
      }
      const sequence = add(box, 'details')
      add(sequence, 'summary', (pending ? 'Offene Aufgaben' : 'Reihenfolge') + ' · Seed ' + c.seed)
      for (const row of pending ?? item.queue)
        add(
          sequence,
          'p',
          'Runde ' + row.round + ' · ' + c.tasks[row.task].name + ' · ' + row.order.join(' → ')
        )
      if (item.summary) add(box, 'p', summaryLine(item.summary))
      const eligible = ['draft', 'paused'].includes(item.state)
      const expired = Date.parse(item.end) <= Date.now()
      if (eligible && expired)
        add(box, 'p', 'Zeitfenster abgelaufen. Erstelle einen neuen Entwurf.', 'note')
      if (eligible && !enabled)
        add(box, 'p', 'Für Freigaben starte python3 -m paarlauf ui --library.', 'note')
      openItem = { ...item, canApprove: eligible && enabled && !expired && pending?.length !== 0 }
      if (openItem.canApprove) {
        add(
          box,
          'p',
          'Nach Freigabe startet die Serie im Zeitfenster automatisch, auch nach einem Neustart. ' +
            'Tokens und geschätzte Claude-Kosten werden nach der Antwort geprüft. Einzelne Aufrufe können Limits überschreiten. ' +
            'Andere Anbieter haben hier kein USD-Limit. Tests bleiben lokal.',
          'note'
        )
        const consent = check(
          box,
          'Ich gebe Aufgaben und Startcode für die angezeigten Anbieter frei. Es können Kosten entstehen.',
          'yes'
        )
        const start = button(
          box,
          item.state === 'paused' ? 'Offene Aufgaben freigeben' : 'Nacht freigeben',
          async () => {
            if (!consent.checked || consent.disabled || !box.isConnected) return
            consent.disabled = true
            const ticket = ++revision
            try {
              await call('approve', { id: item.id, fingerprint: item.fingerprint, confirm: true })
            } catch {
              if (ticket !== revision) return
              closePreview()
              throw Error(
                'Freigabe nicht bestätigt. Aktualisiere die Warteschlange und prüfe den Status vor einer erneuten Freigabe.'
              )
            }
            if (ticket !== revision) return
            closePreview()
            await refresh()
            show('Freigabe gespeichert. Im Zeitfenster kannst du den Fortschritt im Terminal verfolgen.')
          },
          'primary'
        )
        start.disabled = true
        consent.onchange = () => {
          start.disabled = !consent.checked
        }
      }
      title.focus()
      box.scrollIntoView({ block: 'start' })
    }
    function editor(data) {
      let profiles = data.profiles
      const profile = add(setup, 'details')
      profile.open = Object.keys(profiles).length < 2
      add(profile, 'summary', 'Modellprofil speichern')
      const group = add(profile, 'fieldset')
      const profileName = field(group, 'Profilname')
      profileName.maxLength = 64
      const cli = select(group, 'Anbieter', providers)
      const model = field(group, 'Modell-ID')
      const effort = select(group, 'Denkaufwand', {})
      const workflow = select(group, 'Workflow', workflows)
      cli.onchange = () => {
        const levels = ['low', 'medium', 'high', 'xhigh']
        if (cli.value === 'claude-code') levels.push('max')
        effort.replaceChildren()
        if (['claude-code', 'codex'].includes(cli.value)) {
          levels.forEach((k) => effort.add(new Option(k, k)))
          effort.value = 'medium'
        } else effort.add(new Option('Standard', 'server-default'))
        model.value = { 'claude-code': 'sonnet', codex: 'gpt-6-sol' }[cli.value] || ''
        model.placeholder = cli.value === 'pi' ? 'Anbieter/Modell' : 'Installiertes Modell'
      }
      cli.onchange()
      button(profile, 'Profil speichern', async () => {
        const name = profileName.value.trim()
        if (!name || !model.value.trim()) return show('Gib einen Profilnamen und eine Modell-ID ein.')
        if (
          Object.hasOwn(profiles, name) &&
          !window.confirm('Profil überschreiben? Geplante Nächte behalten ihre Einstellungen.')
        )
          return
        const contender = {
          cli: cli.value,
          model: model.value.trim(),
          effort: effort.value,
          workflow: workflow.value,
        }
        profiles = (await call('profile', { name, contender })).profiles
        profileName.value = ''
        drawProfiles(name)
      })
      add(setup, 'h3', '1 · Profile auswählen')
      add(
        setup,
        'p',
        'Zwei bis acht unterschiedliche Varianten. Das erste gewählte Profil in der Liste ist die Referenz.',
        'small'
      )
      const choices = add(setup, 'div', '', 'nightChoices')
      add(setup, 'h3', '2 · Aufgaben auswählen')
      add(
        setup,
        'p',
        'Vorlagen mit separater Quellcodebewertung sind wegen des zusätzlichen Tokenverbrauchs ausgeschlossen.',
        'small'
      )
      const search = field(setup, 'Aufgaben durchsuchen', 'search')
      search.required = false
      const taskList = add(setup, 'div', '', 'nightChoices')
      for (const task of data.tasks)
        check(taskList, task.name + (task.id.startsWith('saved-') ? ' · Eigene Vorlage' : ''), task.id)
      search.oninput = () => {
        for (const label of taskList.children)
          label.hidden = !label.textContent.toLowerCase().includes(search.value.trim().toLowerCase())
      }
      add(setup, 'h3', '3 · Zeitfenster und Budget')
      const fields = add(setup, 'fieldset')
      const name = field(fields, 'Name der Nacht', 'text', 'Modellvergleich')
      name.maxLength = 100
      const future = (hours) => new Date(Date.now() + hours * 3600000).toISOString().slice(0, 16)
      const start = field(fields, 'Beginn · UTC', 'datetime-local', future(1))
      const end = field(fields, 'Ende · UTC', 'datetime-local', future(9))
      const local = add(fields, 'p', '', 'small nightWindow')
      const numbers = {}
      for (const [key, label, value, min, max] of [
        ['repeats', 'Wiederholungen', 1, 1, 100],
        ['seed', 'Seed', 42, 0, 4294967295],
        ['wall_s', 'Sekunden je Lauf', 120, 1, 300],
        ['tokens', 'Tokens je Lauf', 100000, 1],
        ['usd', 'USD je Claude-Lauf', 1, 0.01],
        ['total_tokens', 'Tokens insgesamt', 200000, 1],
        ['total_usd', 'Claude-USD insgesamt', 2, 0],
        ['max_unpriced', 'Läufe ohne Preis', 0, 0],
        ['max_retries', 'Neue Infrastrukturprüfungen', 1, 0, 3],
      ]) {
        const input = field(fields, label, 'number', value)
        input.min = min
        if (max != null) input.max = max
        if (key.includes('usd')) input.step = 'any'
        numbers[key] = input
      }
      add(
        setup,
        'p',
        'Erlaubte Wochentage in UTC. Bei Läufen über Mitternacht beide Tage auswählen.',
        'small'
      )
      const days = add(setup, 'div', '', 'row')
      weekdays.forEach((day, i) => check(days, day, i + 1, true))
      const notify =
        data.macos && check(setup, 'Bei Abschluss oder Abbruch eine macOS-Mitteilung anzeigen', 'yes')
      const budget = add(setup, 'p', '', 'note')
      const selected = (el) => Array.from(el.querySelectorAll('input:checked'), (i) => i.value)
      const values = () =>
        Object.fromEntries(Object.entries(numbers).map(([k, input]) => [k, input.valueAsNumber]))
      function drawProfiles(added) {
        const active = selected(choices)
        choices.replaceChildren()
        for (const [key, v] of Object.entries(profiles))
          check(choices, key + ' · ' + describe(v), key, active.includes(key) || key === added)
        if (!choices.children.length) add(choices, 'p', 'Noch keine Profile gespeichert.', 'small')
        update()
      }
      function update() {
        const n = values(),
          tasks = selected(taskList).length
        const variants = selected(choices).map((k) => profiles[k])
        const r = estimate(variants, tasks, n.repeats, n.tokens, n.usd)
        local.textContent =
          start.value && end.value
            ? windowText(utcTime(start.value), utcTime(end.value))
            : 'Zeitfenster unvollständig'
        if (!Object.values(n).every(Number.isFinite)) {
          budget.textContent = 'Fülle alle Felder für Zeit und Budget aus.'
          return false
        }
        budget.textContent =
          matrix(variants.length, tasks, n.repeats) +
          ' = ' +
          fmt(r.runs) +
          ' Läufe · ' +
          fmt(r.tokens) +
          ' Tokens · Claude ' +
          fmt(r.usd) +
          ' USD · ' +
          fmt(r.unpriced) +
          ' Läufe mit unbekannten Kosten'
        const enough = r.tokens <= n.total_tokens && r.usd <= n.total_usd && r.unpriced <= n.max_unpriced
        if (!enough) budget.textContent += ' · Budget reicht nicht für alle Läufe.'
        return enough
      }
      setup.oninput = update
      drawProfiles()
      add(
        setup,
        'p',
        'Der Entwurf enthält Aufgabe, Tests und Startcode im Klartext und bleibt bis zur Freigabe inaktiv.',
        'small'
      )
      const save = button(
        setup,
        'Entwurf speichern und prüfen',
        async () => {
          if (![...fields.querySelectorAll('input')].every((input) => input.reportValidity())) return
          const profiles = selected(choices),
            tasks = selected(taskList),
            weekdays = selected(days).map(Number)
          if (
            profiles.length < 2 ||
            profiles.length > 8 ||
            !tasks.length ||
            tasks.length > 64 ||
            tasks.length * values().repeats > 500
          )
            return show(
              'Wähle 2–8 Profile und 1–64 Aufgaben. Mit Wiederholungen sind bis zu 500 Aufgaben möglich.'
            )
          if (!weekdays.length || start.value >= end.value || Date.parse(utcTime(end.value)) <= Date.now())
            return show('Prüfe Zeitfenster und Wochentage. Das Ende muss in der Zukunft liegen.')
          if (!update())
            return show('Das Budget reicht nicht. Prüfe Tokens, Claude-USD und Läufe ohne Preis.')
          const ticket = ++revision
          const item = await call('plan', {
            name: name.value.trim(),
            profiles,
            tasks,
            weekdays,
            ...values(),
            start: utcTime(start.value),
            end: utcTime(end.value),
            notify: !!notify.checked,
          })
          await inspect(item, save, ticket)
          await refresh()
        },
        'primary'
      )
    }
    async function initialize() {
      const data = await call('list')
      enabled = data.enabled
      hint.textContent = enabled
        ? 'Der Server prüft freigegebene Nächte alle 15 Sekunden und führt sie nacheinander aus. Lass ihn laufen und halte den Rechner wach.'
        : 'Entwürfe sind offline möglich. Für Freigaben starte python3 -m paarlauf ui --library.'
      drawEntries(data.entries)
      editor(data)
      const timer = setInterval(() => {
        if (!root.isConnected) return clearInterval(timer)
        if (!document.hidden && root.getClientRects().length)
          refresh().catch(() => show('Warteschlange nicht erreichbar.'))
      }, 15000)
    }
    reload.disabled = true
    initialize()
      .catch(() =>
        show('Profile oder Aufgaben konnten nicht geladen werden. Versuche es mit „Aktualisieren“ erneut.')
      )
      .finally(() => {
        reload.disabled = false
      })
  }
  window.PLNights = { title: 'Benchmark-Nächte', render, windowText, nightState }
})()
