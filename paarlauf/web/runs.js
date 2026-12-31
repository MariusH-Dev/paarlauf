'use strict'

;(() => {
  const running = (job) => ['running', 'stopping'].includes(job?.state)
  const seconds = (value) => value.toLocaleString('de-DE', { maximumFractionDigits: 1 }) + ' s'
  const stamp = (event) => '[' + seconds(event.at) + '] ' + event.source + ' · ' + event.message
  const eventText = (events) => events.map(stamp).join('\n')
  const labels = {
    running: '● In Arbeit',
    stopping: '◷ Abbruch läuft',
    paused: 'Ⅱ Pausiert',
    interrupted: '! Unterbrochen',
    cancelled: '× Abgebrochen',
    failed: '! Ausführung fehlgeschlagen',
    done: '✓ Abgeschlossen',
  }

  // Read only the local study that belongs to a queue row. Imported reports can share IDs.
  function latest(item) {
    const attempts = new Map()
    for (const row of item.attempts) {
      const previous = attempts.get(row.slot_id)
      if (!previous || previous.attempt_no < row.attempt_no) attempts.set(row.slot_id, row)
    }
    return item.plan.slots.map((slot) => attempts.get(slot.id)).filter(Boolean)
  }
  function measure(job, series, studies) {
    const local = new Map(studies.filter((s) => s.source === 'live').map((s) => [s.report.study_id, s]))
    const id = job.active ?? job.id
    const item = local.get(id)
    const result = {
      total: series
        ? series.queue.length * series.contenders.length
        : job.series
          ? null
          : (item?.plan.slots.length ?? null),
      closed: 0,
      disruptions: 0,
      rejected: 0,
      accepted: 0,
      missing: 0,
      item,
    }
    for (const entry of series?.queue ?? [{ id }]) {
      if (entry.id === id) result.round = entry.round
      const study = local.get(entry.id)
      if (!study) {
        if (['done', 'cancelled', 'failed'].includes(entry.state)) result.missing++
        continue
      }
      for (const row of latest(study)) {
        if (!row.status) {
          if (entry.id === id) result.active = row
          continue
        }
        if (row.quality?.status === 'running' && entry.id === id) result.grading = row
        result.closed++
        if (row.status !== 'completed') result.disruptions++
        else if (row.accepted === true) result.accepted++
        else if (row.accepted === false) result.rejected++
      }
    }
    return result
  }

  function phase(job, active) {
    if (job.state === 'stopping') return 'Abbruch läuft'
    if (active?.quality?.status === 'running') return 'Quellcodebewertung'
    // The provider stream is diagnostic only. Phase changes come from runner events.
    for (let i = (job.events?.length ?? 0) - 1; i >= 0; i--) {
      const { source, message } = job.events[i]
      if (source === 'Metal') return message.endsWith('rendern') ? 'GPU-Rendering' : 'Metal prüfen'
      if (!['Docker', 'PL'].includes(source)) continue
      if (message === 'Lösung anfordern') return 'Lösung'
      if (message === 'Test-Review anfordern' || message.endsWith(' · Unabhängiges Review'))
        return 'Test-Review'
      if (message === 'Korrektur anfordern') return 'Korrektur'
      if (message === 'Review-Test ausführen') return 'Review-Test'
      if (message === 'Lösung prüfen' || message.endsWith(' · Verdeckte Akzeptanztests'))
        return 'Akzeptanztests'
      if (message.endsWith(' · Sichtbare Tests')) return 'Sichtbare Tests'
      if (message === 'Kompilieren und dreimal rendern') return 'Kompilieren und rendern'
      if (message.includes(' · Codebewertung · ')) return 'Quellcodebewertung'
      if (message.endsWith(' s Arbeitszeit')) return 'Versuch gespeichert'
      if (message.endsWith('prüfen') || message.includes(' · Runde ')) return 'Vorbereitung'
      if (message.includes(' · Zeitlimit ') || message.endsWith(' · ohne Zeitlimit')) return 'Start'
      if (job.replay && message.includes(' · Schritt ')) return 'Repository bearbeiten'
    }
    const stage = active?.evaluation?.stages?.at(-1)
    return (
      { implement: 'Lösung', review: 'Test-Review', repair: 'Korrektur' }[stage] ??
      (active ? 'Bearbeitung' : 'Vorbereitung')
    )
  }
  function resumeSlots(series) {
    if (
      series.night ||
      series.budget_blocked ||
      !['paused', 'interrupted', 'cancelled', 'failed'].includes(series.state)
    )
      return 0
    return series.queue.filter((row) => row.state === 'pending').length * series.contenders.length
  }
  function interruptions(studies, series, job) {
    const linked = new Set(series.flatMap((s) => s.queue.map((row) => row.id)))
    if (running(job)) linked.add(job.active ?? job.id)
    return studies.filter((s) => {
      if (s.source !== 'live' || linked.has(s.report.study_id)) return false
      const rows = latest(s)
      return rows.length < s.plan.slots.length || rows.some((row) => row.status !== 'completed')
    })
  }
  if (typeof module !== 'undefined')
    module.exports = { measure, phase, resumeSlots, eventText, interruptions }
  if (typeof window === 'undefined') return

  let job = null,
    connected = null,
    lastContact = null
  let host,
    panel,
    queue,
    series = [],
    nights = [],
    lastLoad = 0,
    pending,
    listKey
  const current = () => ({ job, connected, lastContact })
  function announce() {
    window.dispatchEvent(new CustomEvent('pl-job', { detail: current() }))
    if (host && !host.hidden) update()
  }
  function observe(next) {
    const changed =
      !connected || job?.id !== next?.id || job?.state !== next?.state || job?.active !== next?.active
    connected = true
    lastContact = Date.now()
    job = next
    announce()
    if (changed) lastLoad = 0
    if (host && !host.hidden && !document.hidden && Date.now() - lastLoad >= 15000) refresh()
  }
  function contactLost() {
    connected = false
    announce()
  }
  function add(parent, tag, text = '', cls = '') {
    const node = document.createElement(tag)
    node.textContent = text
    if (cls) node.className = cls
    parent.append(node)
    return node
  }
  function button(parent, title, action) {
    const control = add(parent, 'button', title)
    control.type = 'button'
    control.onclick = action
    return control
  }
  function set(node, text) {
    node.hidden = !text
    if (node.textContent !== (text || '')) node.textContent = text || ''
  }

  function terminal(parent) {
    const log = add(parent, 'details', '', 'runLog')
    add(log, 'summary', 'Terminal · Laufprotokoll')
    const row = add(log, 'div', '', 'runLine')
    const state = add(row, 'small')
    const pause = button(row, 'Mitlesen pausieren', () => freeze(true))
    button(row, 'Zum letzten Ereignis', () => freeze(false))
    const output = add(log, 'pre')
    output.tabIndex = 0
    output.setAttribute('aria-label', 'Ereignisse seit dem Start')
    add(
      log,
      'small',
      'Bis zu 160 Ereignisse mit Zeit seit Start. Keine Prompts, Antworten oder Zugangsdaten.'
    )
    let frozen = false,
      lines = '',
      previous
    function freeze(value) {
      frozen = value
      pause.disabled = frozen
      state.textContent = frozen ? 'Ⅱ Anzeige pausiert' : '↓ Automatisch mitlesen'
      if (!frozen) {
        if (lines !== output.textContent) output.textContent = lines
        output.scrollTop = output.scrollHeight
      }
    }
    output.onscroll = () => {
      if (output.clientHeight && output.scrollTop + output.clientHeight < output.scrollHeight - 16)
        freeze(true)
    }
    log.ontoggle = () => {
      if (log.open && !frozen) freeze(false)
    }
    return (job) => {
      const changed = previous?.id !== job.id || (!running(previous) && running(job))
      previous = job
      if (changed) log.open = running(job)
      lines = eventText(job.events ?? []) || 'Noch kein Ereignis gemeldet.'
      if (changed || (!frozen && lines !== output.textContent)) freeze(false)
    }
  }

  function activePanel(parent) {
    const box = add(parent, 'section')
    const head = add(box, 'div', '', 'runLine')
    const title = add(head, 'h2')
    const status = add(head, 'span', '', 'runBadge')
    status.setAttribute('role', 'status')
    const connection = add(box, 'div', '', 'runLine runWarning')
    const lost = add(connection, 'span')
    lost.setAttribute('role', 'status')
    const reconnect = button(connection, 'Erneut verbinden', async () => {
      reconnect.disabled = true
      try {
        await pollLive()
      } finally {
        reconnect.disabled = false
      }
    })
    const summary = add(box, 'p')
    const bar = add(box, 'progress')
    bar.setAttribute('aria-label', 'Abgeschlossene Slots')
    const stats = add(box, 'p', '', 'runMuted')
    const stage = add(box, 'p', '', 'runStage')
    const last = add(box, 'p', '', 'runMuted')
    const analyzer = add(box, 'p', '', 'runMuted')
    const renderLog = terminal(box)
    const actions = add(box, 'div', '', 'runLine runActions')
    const pause = button(actions, 'Pausieren', () => changeRun('series-pause', job.id))
    const cancel = button(actions, 'Abbrechen', () => changeRun('cancel', job.id))
    const resume = button(actions, 'Fortsetzen', () => openSeries(job.id, true))
    const board = button(actions, 'Leaderboard', () => openLeaderboard(job.id))
    const view = button(actions, 'Ergebnis öffnen')
    const notice = add(box, 'p', '', 'runMuted')
    return (series) => {
      connection.hidden = connected !== false
      if (!connection.hidden)
        set(
          lost,
          '! Verbindung unterbrochen. Der Lauf kann weiter aktiv sein. ' +
            (lastContact
              ? 'Letzter Kontakt · ' + new Date(lastContact).toLocaleString('de-DE')
              : 'Noch kein Kontakt.')
        )
      const busy = running(job)
      set(title, job?.name || (connected === true ? 'Kein aktiver Lauf' : 'Laufstatus'))
      const state = job?.pausing && job.state === 'running' ? '◷ Pause angefordert' : labels[job?.state]
      set(status, job ? state : connected === true ? '○ Inaktiv' : '◷ Status unbekannt')
      status.dataset.state = job?.state || 'idle'
      for (const el of [bar, stats, stage, last, analyzer, actions, notice, box.querySelector('details')])
        el.hidden = !job
      if (!job) {
        set(
          summary,
          connected === true ? 'Geplante Nächte und unterbrochene Vergleiche findest du unten.' : ''
        )
        return
      }
      const m = measure(job, series, items)
      const round = m.round ? ' · Runde ' + m.round + ' von ' + series.repeats : ''
      set(
        summary,
        m.total != null
          ? m.closed + ' von ' + m.total + ' Slots abgeschlossen' + round
          : job.series && job.index
            ? 'Aufgabe ' + job.index + ' von ' + job.total
            : 'Noch keine gesicherten Slotdaten.'
      )
      bar.hidden = !m.total
      if (m.total) {
        bar.max = m.total
        bar.value = m.closed
      }
      set(
        stats,
        m.total
          ? m.accepted +
              ' bestanden · ' +
              m.rejected +
              ' nicht bestanden · ' +
              m.disruptions +
              (m.disruptions === 1 ? ' Störung' : ' Störungen') +
              (m.missing ? ' · Studien ohne Messdaten · ' + m.missing : '')
          : ''
      )
      const active = m.grading ?? m.active
      const elapsed = Number.isFinite(job.elapsed_s) ? ' · seit Start ' + seconds(job.elapsed_s) : ''
      const context =
        series && m.item && m.item.report.task_id !== job.name ? m.item.report.task_id + ' · ' : ''
      set(
        stage,
        busy ? context + (active ? active.slot_id + ' · ' : '') + phase(job, active) + elapsed : job.message
      )
      const event = job.events?.at(-1)
      set(last, event ? 'Letztes Ereignis · ' + stamp(event) : '')
      set(analyzer, job.analyzer ? analyzerStatus(job.analyzer, busy) : '')
      renderLog(job)
      pause.hidden = !job.series || !busy
      pause.disabled = !connected || job.pausing || job.state === 'stopping' || !!runCommand
      pause.textContent = job.pausing ? 'Pause folgt' : 'Nach der aktuellen Aufgabe pausieren'
      cancel.hidden = !busy
      cancel.disabled = !connected || job.state === 'stopping' || !!runCommand
      cancel.textContent = job.state === 'stopping' ? 'Abbruch läuft …' : 'Abbrechen'
      const remaining = !busy && series ? resumeSlots(series) : 0
      set(resume, remaining ? 'Fortsetzen · ' + remaining + ' Slots' : '')
      resume.disabled = !connected
      board.hidden = !job.series
      view.hidden = !m.item
      view.onclick = () => choose(m.item)
      actions.hidden = !busy && !job.series && !m.item
      set(
        notice,
        busy
          ? job.state === 'stopping'
            ? 'Warte auf die Bestätigung, dass der Lauf beendet ist.'
            : (job.series ? 'Die Pause greift vor der nächsten Aufgabe. ' : '') +
              'Ein Abbruch kann bereits angefallene Kosten nicht rückgängig machen.'
          : remaining
            ? 'Fortsetzen öffnet eine neue Vorschau. Die Freigabe gilt nur für die offenen Aufgaben.'
            : ''
      )
    }
  }

  function drawList() {
    const busy = running(job)
    const stopped = interruptions(items, series, job)
    const windows = nights.filter((item) => !['done', 'cancelled'].includes(item.state))
    const scheduled = windows.map((item) =>
      window.PLNights.nightState(item, busy && connected && job.id !== item.id)
    )
    const manual = series.filter((s) => !s.night && s.state !== 'done' && s.id !== job?.id)
    const key = JSON.stringify([
      scheduled,
      windows,
      manual.map((s) => [s.id, s.state, s.remaining, s.budget_blocked]),
      stopped.map((s) => s.report.report_id),
      busy,
      connected,
    ])
    if (key === listKey) return
    listKey = key
    const list = queue.list
    list.replaceChildren()
    function line(name, description, state) {
      const row = add(list, 'div', '', 'runLine runEntry')
      const details = add(row, 'div')
      add(details, 'strong', name)
      add(details, 'small', description)
      add(row, 'span', state, 'runBadge')
      return row
    }
    if (!manual.length && !windows.length)
      add(list, 'p', 'Keine weiteren Serien oder geplanten Nächte.', 'runMuted')
    for (const s of manual) {
      const n = resumeSlots(s)
      const desc = s.budget_blocked
        ? 'Budget überschritten oder unbekannt. Fortsetzung gesperrt.'
        : n
          ? n + ' offene Slots · Fortsetzen erfordert eine neue Vorschau.'
          : 'Keine ungestartete Aufgabe verfügbar.'
      const row = line(s.name, desc, labels[s.state])
      button(row, 'Leaderboard', () => openLeaderboard(s.id))
      if (n)
        button(row, 'Fortsetzen · ' + n + ' Slots', () => openSeries(s.id, true)).disabled =
          !!busy || !connected
    }
    windows.forEach((item, i) => {
      const row = line(item.name, window.PLNights.windowText(item.start, item.end), scheduled[i])
      button(row, 'Zur Nacht', () => {
        window.PLShell.go('nights')
        window.PLNights.reveal(item.id)
      }).setAttribute('aria-label', 'Zur Nacht · ' + item.name)
    })
    if (stopped.length) {
      add(list, 'h3', 'Unterbrochene Einzelläufe')
      for (const s of stopped) {
        const last = s.attempts.at(-1)
        const time = last?.ended_at ?? last?.started_at
        const row = line(
          s.report.task_id,
          time ? new Date(time).toLocaleString('de-DE') : 'Startzeit unbekannt',
          '! Unterbrochen'
        )
        button(row, 'Durchläufe ansehen', () => {
          const item = items.find((x) => x.source === 'live' && x.report.study_id === s.report.study_id)
          if (item) {
            choose(item)
            window.PLShell.go('attempts')
          } else refresh()
        })
      }
    }
  }

  function update() {
    panel(series.find((s) => s.id === job?.id))
    if (queue.loaded) drawList()
  }
  async function refresh() {
    if (!host) return
    update()
    if (pending) return pending
    lastLoad = Date.now()
    queue.refresh.disabled = true
    pending = Promise.all([api('live/series-history', {}), api('nights/status', {})])
      .then(([history, status]) => {
        series = history.series
        nights = status.entries
        queue.loaded = true
        set(queue.note, '')
        update()
      })
      .catch(() => {
        set(
          queue.note,
          '! Die Warteschlange ist nicht erreichbar. Bereits angezeigte Einträge können veraltet sein.'
        )
      })
      .finally(() => {
        queue.refresh.disabled = false
        pending = null
      })
    return pending
  }
  function render(container) {
    host = container
    const page = add(host, 'div', '', 'runPage')
    const head = add(page, 'div', '', 'runLine')
    add(head, 'h1', 'Läufe')
    button(head, 'Benchmark-Nächte', () => {
      window.PLShell.go('nights')
      window.PLNights.reveal()
    })
    panel = activePanel(page)
    const section = add(page, 'section')
    const header = add(section, 'div', '', 'runLine')
    add(header, 'h2', 'Warteschlange')
    queue = {
      refresh: button(header, 'Aktualisieren', refresh),
      note: add(section, 'p', 'Warteschlange wird geladen …', 'runMuted'),
      list: add(section, 'div'),
    }
    queue.note.setAttribute('role', 'status')
    refresh()
  }
  window.PLRuns = { current, observe, contactLost, render, refresh }
})()
