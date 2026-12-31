'use strict'

;(() => {
  const variantChanges = (a, b) => ['cli', 'model', 'effort', 'workflow'].filter((k) => a[k] !== b[k])
  const unitCosts = (v) =>
    [v.started, v.accepted].map((n) => (n && Number.isFinite(v.work_usd) ? v.work_usd / n : null))
  function pairedRounds(slots, ids) {
    const rounds = new Map()
    for (const slot of slots) {
      const i = ids.indexOf(slot.variant_id)
      if (i < 0) continue
      const cells = rounds.get(slot.repetition) ?? ids.map(() => 'missing')
      const row = slot.rows.at(-1)
      cells[i] = !row
        ? 'missing'
        : !row.status
          ? 'pending'
          : row.status !== 'completed'
            ? row.status
            : slot.rows.some((r) => r.accepted)
              ? 'accepted'
              : 'rejected'
      rounds.set(slot.repetition, cells)
    }
    return [...rounds].sort(([a], [b]) => a - b).map(([round, cells]) => ({ round, cells }))
  }
  if (typeof module !== 'undefined') {
    module.exports = { pairedRounds, variantChanges, unitCosts }
    return
  }

  const classic = sessionStorage.getItem('pl-classic') === 'yes'
  const switcher = document.createElement('button')
  switcher.className = 'plain'
  switcher.textContent = classic ? 'Neue Oberfläche' : 'Klassische Ansicht'
  switcher.onclick = () => {
    sessionStorage.setItem('pl-classic', classic ? 'no' : 'yes')
    location.reload()
  }
  if (classic) {
    $('footer').append(switcher)
    return
  }

  const primary = {
    results: 'Ergebnisse',
    library: 'Bibliothek',
    runs: 'Läufe',
    evidence: 'Artefakte',
    setup: 'Einrichtung',
  }
  const tools = {
    setup: PLSetup,
    hardware: PLHardware,
    replay: PLAgentReplay,
    nights: PLNights,
    community: PLCommunity,
  }
  const sections = {
    history: 'results',
    rounds: 'results',
    plan: 'results',
    attempts: 'results',
    community: 'library',
    hardware: 'setup',
    nights: 'runs',
  }
  const routes = new Set([
    ...Object.keys(primary),
    ...Object.keys(tools),
    ...Object.keys(sections),
    'new',
    'draft',
    'pair',
  ])
  const dest = (id, name, cls = '') =>
    '<button class="' + cls + '" data-to="' + id + '">' + name + '</button>'
  const move = (selector, ...nodes) =>
    $(selector).append(...nodes.map((node) => (typeof node === 'string' ? $(node) : node)))
  const pane = $('main')
  const main = document.createElement('div')
  main.className = 'plWorkspace'
  document.body.classList.add('pl')
  document.body.insertAdjacentHTML(
    'afterbegin',
    '<a class="plSkip" href="#plMain">Zum Inhalt</a>' +
      '<div class="plRail" id="plNavigation"><nav aria-label="Hauptnavigation">' +
      Object.entries(primary)
        .map(([key, title], i) => dest(key, icon(['chart', 'layers', 'play', 'code', 'gear'][i]) + title))
        .join('') +
      '</nav><div class="plRailFoot"><strong>' +
      icon('lock') +
      'Private Sitzung</strong>Lokal auf diesem Gerät</div></div>'
  )
  $('.plRail').prepend($('.brand'))
  $('.plRailFoot').append(switcher)
  $('header').hidden = true
  $('.plRail').after(main)
  main.innerHTML =
    '<header class="plTop">' +
    '<button class="plain" id="plSidebar" aria-controls="plNavigation">' +
    icon('sidebar') +
    '</button>' +
    '<button id="plHistory" class="plain" data-to="history">' +
    icon('clock') +
    'Verlauf</button>' +
    '<span id="plContext"></span><span class="spacer"></span><button id="plRunning" data-to="runs" hidden></button>' +
    dest('new', icon('plus') + 'Neuer Vergleich', 'primary') +
    '</header>'
  const sidebar = $('#plSidebar')
  function showSidebar(open) {
    document.body.classList.toggle('plCollapsed', !open)
    sidebar.setAttribute('aria-expanded', String(open))
    sidebar.title = open ? 'Seitenleiste ausblenden' : 'Seitenleiste einblenden'
    sidebar.setAttribute('aria-label', sidebar.title)
  }
  showSidebar(sessionStorage.getItem('pl-sidebar') !== 'closed')
  sidebar.onclick = () => {
    const open = sidebar.getAttribute('aria-expanded') !== 'true'
    showSidebar(open)
    sessionStorage.setItem('pl-sidebar', open ? 'open' : 'closed')
  }
  $('#plContext').before($('#origin'))
  main.append(pane)
  pane.id = 'plMain'
  pane.tabIndex = -1
  pane.insertAdjacentHTML(
    'afterbegin',
    '<div id="plResults"><div id="plWelcome" hidden><b>Erste Schritte</b>' +
      '<button id="plDemo">Beispiel ansehen</button>' +
      dest('setup', 'Modelle einrichten') +
      dest('replay', 'Eigenes Repo vergleichen') +
      '<small>Beispiel offline · Lichtspur läuft auf einem Mac mit Apple Silicon. Für Code-Aufgaben brauchst du Docker.</small></div></div>' +
      '<div id="plPages"></div><div id="toolPanels"></div>'
  )
  pane.prepend($('#error'))
  move('#plResults', '.heading', 'nav[aria-label="Ansicht"]', '#view', 'footer')
  $('.crumbs').hidden = true
  move('.heading', '#save')
  $('#save').lastChild.textContent = 'Export'
  $('#job').classList.add('plClassic')
  $('#terminal').classList.add('plClassic')
  const tabs = $('#plResults nav')
  tabs.querySelector('[data-page="compare"]').textContent = 'Übersicht'
  tabs
    .querySelector('[data-page="compare"]')
    .insertAdjacentHTML('afterend', dest('rounds', 'Runden') + dest('evidence', 'Code-Diff'))
  tabs.insertAdjacentHTML(
    'beforebegin',
    '<div id="plSeriesContext" class="plLine"></div><div id="plPair"></div>'
  )
  tabs.insertAdjacentHTML('afterend', '<div id="plSummary"></div>')
  const pages = {}
  for (const key of routes) {
    const panel = document.createElement('div')
    panel.className = 'plPage plPage-' + key
    panel.hidden = true
    $(Object.hasOwn(tools, key) ? '#toolPanels' : '#plPages').append(panel)
    pages[key] = panel
  }
  pages.history.innerHTML =
    '<div class="plLine"><h1>Ergebnisverlauf</h1></div><div id="plSeriesList"></div><section><h2>Studien</h2><div id="plFilters"></div><div id="plList"></div></section>'
  move('.plPage-history .plLine', '#leaderboard', '#open', '#arena')
  pages.new.innerHTML =
    '<h1>Neuer Vergleich</h1>' +
    '<section><h2>Was möchtest du vergleichen?</h2><div class="plGoals" role="group" aria-label="Vergleichsziel">' +
    ['Effort', 'Modell', 'Anbieter', 'Workflow', 'Freie Kombination']
      .map((t, i) => '<button aria-pressed="' + (i === 0) + '">' + t + '</button>')
      .join('') +
    '</div><p id="plGoal" role="status"></p><div class="plSources">' +
    '<div><h2>Benchmark-Designer</h2><p>Eine Aufgabe mit verdeckten Tests entwerfen oder mit einer Vorlage starten.</p>' +
    '<button id="plProgram">' +
    icon('code') +
    'Eigenes Programm</button><button id="plOwnTask">' +
    icon('draft') +
    'Eigene Funktion</button>' +
    dest('library', icon('folder') + 'Zur Bibliothek') +
    '</div>' +
    '<div><h2>Aus einem Repository</h2><p>Einen Git-Stand auswählen und isoliert in Docker testen.</p>' +
    dest('replay', icon('folder') + 'Repository vergleichen') +
    '</div>' +
    '<div><h2>Bild &amp; Musik</h2><p>Eine Minute Animation mit Musik auf der Mac-GPU rendern. Solo mit einem Modell oder im Vergleich.</p>' +
    '<button id="plMetal">' +
    icon('play') +
    'Lichtspur · Metal</button></div>' +
    '<div><h2>Ohne Modellaufruf</h2><p>Eigene Messwerte eintragen oder den Ablauf mit Beispieldaten ausprobieren.</p></div></div></section>' +
    '<div class="plLine">' +
    dest('setup', 'Einrichtung prüfen') +
    dest('nights', 'Nachtfenster') +
    '<button id="plRepeat" hidden></button><button id="plContinuePair" hidden>Einzelvergleich fortsetzen</button><button id="plContinue" hidden>Entwurf fortsetzen</button></div>'
  move('.plSources>div:first-child', '#series')
  $('#series').className = ''
  move('.plSources>div:nth-child(2)', '#live')
  move('.plSources>div:last-child', '#new', '#simulate')
  $('#new').lastChild.textContent = 'Manuell erfassen'
  $('#live').lastChild.textContent = 'Einzelne Git-Funktion'
  for (const button of [$('#plOwnTask'), $('#plProgram')])
    button.onclick = async () => {
      try {
        const { enabled } = await api('live')
        if (route === 'new') setupPair([], null, enabled, button.id === 'plProgram' ? 'program' : true)
      } catch (e) {
        error('#error', e.message)
      }
    }
  $('#plMetal').onclick = () => openMetal()
  $('#library').hidden = true
  let goal = 0
  for (const [i, el] of $$('.plGoals button').entries())
    el.onclick = () => {
      goal = i
      for (const button of $$('.plGoals button')) button.setAttribute('aria-pressed', String(button === el))
      $('#plGoal').textContent = [
        'Gleiches Modell, anderer Denkaufwand.',
        'Nur die Modell-ID ändern.',
        'Gleiches Modell über unterschiedliche Anbieter testen.',
        'Nur die Arbeitsweise ändern.',
        'Mehrere Einstellungen gemeinsam vergleichen.',
      ][i]
    }
  $('.plGoals button').click()

  let route = '',
    round = 1,
    side = 0,
    offset = 0,
    different = false,
    restoring = false,
    dirty = false
  const focused = new Map(),
    loaded = new Set(),
    fileIds = new WeakMap()
  const identity = (item) => fileIds.get(item) ?? item?.navigation
  // Hash server identifiers for session history. No paths, prompts, study names or credentials in URLs.
  async function identify(entries) {
    await Promise.all(
      entries.map(async (item) => {
        if (item.navigation) return
        const data = new TextEncoder().encode(JSON.stringify([item.source, item.report.study_id]))
        const digest = await crypto.subtle.digest('SHA-256', data)
        Object.defineProperty(item, 'navigation', {
          value: Array.from(new Uint8Array(digest), (n) => n.toString(16).padStart(2, '0')).join(''),
        })
      })
    )
  }
  const all = () => [...files, ...items]
  const state = () => ({
    route,
    draftId: pages[route]?.dataset.draftId,
    key: identity(current),
    round,
    side,
    selected,
    offset,
    different,
    y: window.scrollY,
  })
  function save() {
    if (!route || restoring) return
    if (focused.size >= 100) focused.delete(focused.keys().next().value)
    focused.set(history.state?.id, document.activeElement)
    history.replaceState({ ...history.state, ...state() }, '')
  }
  function go(name, options = {}) {
    if (!routes.has(name) || !current) return
    if (!restoring && route && !options.picked) save()
    if (route !== name && route) {
      pages[route].dispatchEvent(new Event('pl-leave', { bubbles: false }))
      pages[route].querySelector('.aiWriter')?.dispatchEvent(new Event('hide-writer'))
    }
    if (!restoring) {
      options = { ...options, id: crypto.randomUUID() }
      if (route && (route !== name || options.picked)) history.pushState({ id: options.id }, '')
    }
    round = options.round ?? round
    side = options.side ?? side
    route = name
    if (!restoring) history.replaceState({ ...state(), id: options.id }, '')
    const result = ['results', 'rounds', 'attempts', 'plan'].includes(route)
    $('#plResults').hidden = !result
    for (const [key, panel] of Object.entries(pages)) panel.hidden = key !== route
    for (const el of $$('.plRail button[data-to]')) {
      if (el.dataset.to === (sections[route] ?? route)) el.setAttribute('aria-current', 'page')
      else el.removeAttribute('aria-current')
    }
    const panel = pages[route]
    $('#plContext').textContent = result
      ? ''
      : (primary[route] ??
        tools[route]?.title ??
        {
          history: 'Ergebnisse',
          new: 'Neuer Vergleich',
          draft: 'Neuer Vergleich',
          pair: 'Einzelvergleich',
        }[route])
    $('#origin').hidden = !result && route !== 'evidence'
    if (result) {
      page = ['plan', 'attempts'].includes(route) ? route : 'compare'
      render()
    } else if (route === 'history') showHistory()
    else if (route === 'evidence') showEvidence()
    else if (route === 'new') {
      $('#plContinuePair').hidden = !pages.pair.childElementCount
      loadSeries()
      $('#plContinue').hidden = !pages.draft.childElementCount
    } else if (tools[route]) loadTool(route, panel)
    else if (route === 'library' || route === 'runs') {
      const feature = route === 'library' ? window.PLLibraryPage : window.PLRuns
      if (!loaded.has(route)) {
        loaded.add(route)
        feature.render(panel)
      } else feature.refresh?.()
    }
    document.title = (result ? primary.results : $('#plContext').textContent) + ' · Paarlauf'
    if (!restoring) {
      window.scrollTo(0, 0)
      pane.focus({ preventScroll: true })
    }
  }
  function restore(s) {
    const found = all().find((item) => identity(item) === s?.key)
    const valid =
      found &&
      routes.has(s.route) &&
      [0, 1].includes(s.side) &&
      Number.isSafeInteger(s.selected) &&
      (soloRun(found.report)
        ? s.selected === 0 && s.side === 0 && s.route !== 'rounds'
        : s.selected >= 1) &&
      (!['pair', 'draft'].includes(s.route) ||
        (pages[s.route].childElementCount && pages[s.route].dataset.draftId === s.draftId)) &&
      (found.legacy || found.report.variants[s.selected]) &&
      (!['rounds', 'plan', 'attempts', 'evidence'].includes(s.route) ||
        found.plan?.slots.some((slot) => slot.repetition === s.round))
    restoring = true
    if (valid) {
      current = found
      selected = s.selected
      offset = s.offset
      different = s.different
      list()
      page = 'compare'
      render()
      go(s.route, s)
      pages[s.route].dispatchEvent(new CustomEvent('pl-restore', { detail: s.stage }))
    } else {
      go('history')
      $('#plList').insertAdjacentHTML(
        'afterbegin',
        '<p role="status">Die Auswahl ist nicht mehr verfügbar. Wähle einen Eintrag aus dem Verlauf.</p>'
      )
    }
    restoring = false
    requestAnimationFrame(() => {
      const target = focused.get(s?.id)
      const replacement = target?.dataset.round
        ? $(
            '#plSummary [data-round="' +
              target.dataset.round +
              '"][data-side="' +
              target.dataset.side +
              '"]'
          )
        : null
      ;(target?.isConnected ? target : (replacement ?? pane)).focus({ preventScroll: true })
      window.scrollTo(0, valid ? s.y : 0)
    })
  }
  history.scrollRestoration = 'manual'
  window.addEventListener('popstate', (e) => {
    if ($('#modal').open) $('#modal').close()
    if (current) restore(e.state)
  })
  function unavailable() {
    go('history')
    $('#plList').insertAdjacentHTML(
      'afterbegin',
      '<p role="status">Die ausgewählte Studie ist nicht mehr verfügbar.</p>'
    )
  }
  function picked() {
    if (files.includes(current) && !identity(current)) fileIds.set(current, crypto.randomUUID())
    if (current.source === 'live') loadSeries()
    if (!route && history.state?.route) return restore(history.state)
    round = current.plan?.slots[0]?.repetition ?? 1
    side = offset = 0
    different = false
    go('results', { picked: true })
  }
  document.addEventListener('click', (e) => {
    const button = e.target.closest('button[data-to]')
    if (button) go(button.dataset.to)
  })
  $('.plSkip').onclick = (e) => {
    e.preventDefault()
    pane.focus()
  }
  $('#plDemo').onclick = () => {
    sessionStorage.setItem('pl-welcome', 'seen')
    $('#plWelcome').hidden = true
    pane.focus({ preventScroll: true })
  }
  $('#plContinuePair').onclick = () => go('pair')
  $('#plContinue').onclick = () => go('draft')
  window.addEventListener('pl-job', ({ detail: { job, connected } }) => {
    const el = $('#plRunning')
    el.hidden = connected && (!job || !['running', 'stopping', 'paused', 'queued'].includes(job.state))
    el.textContent = !connected
      ? 'Kontakt verloren'
      : job?.state === 'paused'
        ? 'Ⅱ Pausiert'
        : '● Lauf ansehen'
  })
  const extras = {
    setup: [
      ['hardware', 'Hardware'],
      ['replay', 'Repository-Agenten'],
    ],
    hardware: [['setup', 'Modelle']],
    community: [['library', 'Bibliothek']],
    nights: [['runs', 'Läufe']],
    replay: [
      ['new', 'Neuer Vergleich'],
      ['setup', 'Einrichtung'],
    ],
  }
  async function loadTool(key, panel) {
    if (loaded.has(key)) return
    loaded.add(key)
    const tool = tools[key]
    panel.innerHTML =
      '<div class="plLine"><h1>' +
      esc(key === 'setup' ? 'Einrichtung' : tool.title) +
      '</h1>' +
      extras[key].map(([id, title]) => dest(id, title)).join('') +
      '</div><section></section>'
    const host = panel.querySelector('section')
    try {
      await tool.render(host, window.PLRequest)
    } catch (e) {
      host.textContent = e.message
      loaded.delete(key)
    }
  }
  let series = []
  async function loadSeries() {
    try {
      series = (await api('live/series-history', {})).series
      if (route === 'history') showSeries()
      if (route === 'new') repeatSeries()
      seriesContext()
    } catch {
      if (route === 'history') $('#plSeriesList').textContent = 'Serienverlauf nicht verfügbar.'
    }
  }
  function seriesContext() {
    const target = route === 'evidence' ? $('#plEvidenceContext') : $('#plSeriesContext')
    if (!target) return
    target.replaceChildren()
    if (current?.source !== 'live') return
    const matches = series.flatMap((s) =>
      s.queue
        .filter(
          (q) =>
            q.id === current.report.study_id &&
            s.tasks[q.task] === entryName(current) &&
            q.seed === current.plan.conditions.seed &&
            q.order.join() === current.plan.slots.map((slot) => slot.variant_id).join()
        )
        .map((q) => ({ s, q }))
    )
    if (matches.length !== 1) return
    const { s, q } = matches[0]
    const link = document.createElement('button')
    link.className = 'plain'
    link.textContent = s.name + ' / ' + s.tasks[q.task] + ' / Serienrunde ' + q.round
    link.onclick = () => openLeaderboard(s.id)
    target.append(link)
  }
  function repeatSeries() {
    const btn = $('#plRepeat')
    btn.hidden = !series.length
    if (series.length) {
      btn.textContent = 'Als Entwurf übernehmen · ' + series[0].name
      btn.onclick = () => openSeries(series[0].id)
    }
  }
  function showSeries() {
    const host = $('#plSeriesList')
    if (!series.length) {
      host.replaceChildren()
      return
    }
    const index = new Map(items.filter((i) => i.source === 'live').map((i) => [i.report.study_id, i]))
    const previous = host.querySelector('select')?.value
    host.innerHTML =
      '<section><div class="plLine"><h2>Serien</h2><select aria-label="Serie"></select><button>Leaderboard öffnen</button></div><div class="plScroll"></div></section>'
    const menu = host.querySelector('select')
    for (const s of series)
      menu.add(
        new Option(
          s.name + ' · ' + new Date(s.created).toLocaleDateString('de-DE'),
          s.id,
          false,
          s.id === previous
        )
      )
    menu.onchange = () => {
      const s = series[menu.selectedIndex]
      const boards = s.tasks.map((_, i) => PLStatistics.taskBoard(s, i, index))
      const panel = host.querySelector('.plScroll')
      panel.innerHTML = PLStatistics.overview(boards)
      host.querySelector('button').onclick = () => openLeaderboard(s.id)
      for (const button of panel.querySelectorAll('[data-task]'))
        button.onclick = () => openLeaderboard(s.id, +button.dataset.task)
    }
    menu.onchange()
  }
  function showHistory() {
    loadSeries()
    const labels = {
      demo: 'Beispiel',
      workspace: 'Lokal',
      simulation: 'Simulation',
      live: 'Live',
      store: 'Datenbank',
    }
    const entries = all().map((item) => {
      const stamp = item.attempts
        ?.map((a) => a.ended_at ?? a.started_at)
        .sort()
        .at(-1)
      return {
        item,
        title: entryName(item),
        date: stamp ? new Date(stamp).toISOString().slice(0, 10) : 'Ohne Datum',
        suite: item.report?.suite ?? 'Archiv',
        origin: files.includes(item)
          ? 'Datei · ' + (item.report?.origin ?? 'Archiv')
          : (labels[item.source] ?? item.source),
        status: item.legacy ? 'Archiv' : item.report.complete ? 'Abgeschlossen' : 'Offen',
      }
    })
    const filters = $('#plFilters')
    if (!filters.childElementCount)
      filters.innerHTML =
        '<label>Suche<input type="search" placeholder="Aufgabe oder ID"></label>' +
        ['Datum (UTC)', 'Suite', 'Herkunft', 'Status']
          .map((t) => '<label>' + t + '<select></select></label>')
          .join('')
    const keys = ['date', 'suite', 'origin', 'status']
    const choices = $$('#plFilters select')
    choices.forEach((select, i) => {
      const value = select.value
      select.replaceChildren(
        new Option('Alle', ''),
        ...[...new Set(entries.map((e) => e[keys[i]]))].sort().map((v) => new Option(v, v))
      )
      select.value = value
      if (select.selectedIndex < 0) select.selectedIndex = 0
    })
    filters.oninput = () => {
      const query = $('#plFilters input').value.trim().toLowerCase()
      const matches = entries.filter(
        (e) =>
          [e.title, e.item.report?.study_id].join(' ').toLowerCase().includes(query) &&
          choices.every((c, i) => !c.value || e[keys[i]] === c.value)
      )
      $('#plList').innerHTML =
        matches
          .map(
            (e) =>
              '<button><strong>' +
              esc(e.title) +
              '</strong><span>' +
              esc(
                [e.origin, e.suite, e.date, e.status, e.item.report?.study_id.slice(-8)]
                  .filter(Boolean)
                  .join(' · ')
              ) +
              '</span></button>'
          )
          .join('') || '<p>Keine passenden Ergebnisse.</p>'
      $$('#plList button').forEach((el, i) => (el.onclick = () => choose(matches[i].item)))
    }
    filters.oninput()
  }
  const status = {
    accepted: ['✓', 'Bestanden'],
    rejected: ['×', 'Nicht bestanden'],
    pending: ['…', 'Offen'],
    missing: ['–', 'Fehlt'],
    timeout: ['◷', 'Zeitlimit'],
    cancelled: ['⊘', 'Abgebrochen'],
    failed: ['!', 'Ausführungsfehler'],
  }
  const pair = () => visibleVariants()
  const letters = () => ['A', 'ABCDEFGH'[selected]]
  const rounds = () =>
    pairedRounds(
      rowsBySlot(),
      pair().map((v) => v.id)
    )
  function showEvidence() {
    if (!current.plan) {
      pages.evidence.innerHTML =
        '<h1>Artefakte</h1><p>Dieser Eintrag enthält keine Versuche. Öffne Plan und Versuche gemeinsam.</p>' +
        dest('history', 'Zum Verlauf')
      return
    }
    const opts = rounds()
    if (!opts.some((e) => e.round === round)) round = opts[0].round
    const host = pages.evidence
    const solo = soloRun(current.report)
    host.innerHTML =
      '<div class="plLine evPath">' +
      dest('results', 'Übersicht', 'plain') +
      (solo ? '' : dest('rounds', 'Runden', 'plain')) +
      '<strong>' +
      esc(entryName(current)) +
      '</strong></div><div id="plEvidenceContext"></div>' +
      (solo
        ? ''
        : '<div class="plLine evTools"><label>Runde <select id="plRound"></select></label>' +
          '<label>Variante <select id="plSide"></select></label><button id="plArena">' +
          icon('diff') +
          'Blind Arena</button></div>') +
      '<div id="plEvidence"></div>'
    seriesContext()
    if (solo) return window.PLEvidence.render($('#plEvidence'), current, round, pair()[0].id)
    $('#plRound').replaceChildren(
      ...opts.map((e) => new Option(e.round, e.round, false, e.round === round))
    )
    $('#plSide').replaceChildren(
      ...pair().map((v, i) => new Option(letters()[i] + ' · ' + v.id, i, false, i === side))
    )
    $('#plRound').onchange = () => {
      round = +$('#plRound').value
      save()
      evidence()
    }
    $('#plSide').onchange = () => {
      side = +$('#plSide').value
      save()
      evidence()
    }
    $('#plArena').onclick = () => $('#arena').click()
    function evidence() {
      const next = document.createElement('div')
      next.id = 'plEvidence'
      $('#plEvidence').replaceWith(next)
      window.PLEvidence.render(next, current, round, pair()[side].id, pair()[1].id)
    }
    evidence()
  }
  function matrix(host) {
    const entries = rounds().filter((e) => !different || e.cells[0] !== e.cells[1])
    if (offset >= entries.length) offset = 0
    const visible = entries.slice(offset, offset + 10)
    const range = entries.length
      ? offset + 1 + '–' + (offset + visible.length) + ' von ' + entries.length
      : 'Keine unterschiedlichen Ergebnisse'
    const launch = (r, index, full = false) => {
      const key = r.cells[index],
        [symbol, title] = status[key]
      const text = 'Runde ' + r.round + ', ' + letters()[index] + ', ' + title
      return (
        '<button data-round="' +
        r.round +
        '" data-side="' +
        index +
        '" class="plCell ' +
        key +
        '" title="' +
        text +
        '" aria-label="' +
        text +
        '">' +
        letters()[index] +
        ' ' +
        symbol +
        (full ? ' ' + title : '') +
        '</button>'
      )
    }
    host.innerHTML =
      '<div class="plLine"><h2>Welche Runden unterscheiden sich?</h2>' +
      (route === 'results' ? dest('rounds', 'Alle Runden →', 'plain') : '') +
      '<label><input id="plDifferent" type="checkbox" ' +
      (different ? 'checked' : '') +
      '> Nur Unterschiede</label></div>' +
      '<div class="plMatrix">' +
      visible.map((r) => '<div>' + r.round + launch(r, 0) + launch(r, 1) + '</div>').join('') +
      '</div>' +
      '<div class="plLine plLegend"><span>✓ Bestanden　× Nicht bestanden　– Fehlt　… Offen　◷ Zeitlimit　⊘ Abbruch　! Fehler</span>' +
      '<span role="status">' +
      range +
      '</span>' +
      (entries.length > 10
        ? '<button id="plPrev" ' +
          (!offset ? 'disabled' : '') +
          '>Zurück</button><button id="plNext" ' +
          (offset + 10 >= entries.length ? 'disabled' : '') +
          '>Weiter</button>'
        : '') +
      '</div>' +
      '<details><summary>Als Tabelle anzeigen</summary><div class="plScroll"><table><thead><tr><th>Runde</th>' +
      pair()
        .map((v) => '<th>' + esc(label(v)) + '</th>')
        .join('') +
      '</tr></thead><tbody>' +
      visible
        .map(
          (r) =>
            '<tr><td>' +
            r.round +
            '</td><td>' +
            launch(r, 0, true) +
            '</td><td>' +
            launch(r, 1, true) +
            '</td></tr>'
        )
        .join('') +
      '</tbody></table></div></details>'
    for (const el of host.querySelectorAll('[data-round]'))
      el.onclick = () => go('evidence', { round: +el.dataset.round, side: +el.dataset.side })
    function redraw(id) {
      matrix(host)
      $(id).focus({ preventScroll: true })
    }
    $('#plDifferent').onchange = (e) => {
      different = e.target.checked
      offset = 0
      redraw('#plDifferent')
    }
    if ($('#plNext')) {
      $('#plPrev').onclick = () => {
        offset -= 10
        redraw('#plNext')
      }
      $('#plNext').onclick = () => {
        offset += 10
        redraw('#plPrev')
      }
    }
  }
  function summary(board) {
    const vs = pair()
    const match = board.pairs.find((p) => vs.every((v) => p.ids.includes(v.id)))
    const n = match?.n ?? 0
    const costs = vs.map(unitCosts)
    const price = (v) => (v == null ? 'Unbekannt' : esc(money(v)))
    const change = (i) => {
      const [a, b] = costs.map((c) => c[i])
      return a == null || b == null
        ? 'unbekannt'
        : a === b
          ? 'gleich'
          : price(Math.abs(b - a)) + (b > a ? ' mehr' : ' weniger')
    }
    const interval = (ci) => (ci ? num(ci[0] * 100) + '–' + num(ci[1] * 100) + ' %' : 'Unbekannt')
    const [a, b] = letters()
    const line = (name, values) =>
      '<div class="plCost"><span>' +
      name +
      '</span>' +
      values.map((v) => '<b>' + v + '</b>').join('') +
      '</div>'
    const delta = vs[1].accepted - vs[0].accepted
    const complete = current.report.complete && !board.incompatible
    const reason = board.incompatible
      ? 'Modellkonflikt. Einstellungen prüfen und wiederholen.'
      : !current.plan
        ? 'Für Paare fehlen Einzelversuche.'
        : n < vs[0].planned
          ? 'Es fehlen abgeschlossene Paare.'
          : !board.comparable && current.report.origin === 'local'
            ? 'Störungen oder offene Versuche. Lauf unter gleichen Bedingungen wiederholen.'
            : n < 5
              ? 'Weniger als fünf Paare. Weitere Runden nötig.'
              : !match.acceptance.favors
                ? 'Kein belastbarer Vorsprung.'
                : 'Hinweis zur Akzeptanz für ' + esc(match.acceptance.favors) + '.'
    const observation = !complete
      ? 'Noch kein vergleichbares Endergebnis.'
      : !delta
        ? 'Beide Varianten bestehen gleich viele Runden.'
        : esc(label(vs[delta > 0 ? 1 : 0])) +
          ' · ' +
          num(Math.abs(delta)) +
          (Math.abs(delta) === 1 ? ' zusätzlicher Erfolg.' : ' zusätzliche Erfolge.')
    $('#metadata').innerHTML =
      '<span>' +
      esc(current.report.task_class) +
      '</span><span>' +
      n +
      (n === 1 ? ' gepaarte Runde' : ' gepaarte Runden') +
      '</span><span>' +
      num(vs.reduce((s, v) => s + v.started, 0)) +
      ' von ' +
      num(vs[0].planned + vs[1].planned) +
      ' gestartet</span><span>' +
      (current.report.complete ? 'Abgeschlossen' : 'Offen') +
      '</span>'
    return (
      '<div class="plInsight">' +
      icon('info') +
      '<div><strong>' +
      observation +
      '</strong><p>' +
      (complete ? b + ' kostet pro Start ' + change(0) + ', pro Erfolg ' + change(1) + '. ' : '') +
      reason +
      (current.report.origin === 'synthetic' ? ' Aus synthetischen Daten folgt keine Empfehlung.' : '') +
      '</p></div></div>' +
      '<div class="plCards"><section><div class="plLine"><h2>Erfolgsquote</h2><span class="badge">' +
      n +
      (n === 1 ? ' Paar' : ' Paare') +
      '</span></div>' +
      vs
        .map((v, i) => {
          const idx = match?.ids.indexOf(v.id)
          const stable = match?.reliability[idx],
            rate = match?.acceptance.rates[idx]
          return (
            '<div class="plBar side' +
            i +
            '"><div class="plLine"><span>' +
            letters()[i] +
            '</span><strong>' +
            esc(label(v)) +
            '</strong><b>' +
            percent(ratio(v)) +
            '</b></div>' +
            '<progress aria-label="Erfolgsquote ' +
            letters()[i] +
            '" max="' +
            v.planned +
            '" value="' +
            v.accepted +
            '"></progress><small>' +
            points(v) +
            (rate
              ? ' · ' + rate.passed + '/' + n + ' gepaart · 95 %-Intervall ' + interval(rate.interval)
              : '') +
            '</small>' +
            (stable
              ? '<small>Störungsfrei ' +
                stable.passed +
                '/' +
                n +
                ' · 95 %-Intervall ' +
                interval(stable.interval) +
                '</small>'
              : '') +
            '</div>'
          )
        })
        .join('') +
      '</section><section><h2>Aufwand</h2>' +
      line('Arbeitskosten', letters()) +
      line(
        'Pro Start',
        costs.map((c) => price(c[0]))
      ) +
      line(
        'Pro Erfolg',
        costs.map((c) => price(c[1]))
      ) +
      line(
        'Zeit pro Start',
        vs.map((v) => (v.work_s == null || !v.started ? 'Unbekannt' : seconds(v.work_s / v.started)))
      ) +
      line(
        'Prüfung gesamt',
        vs.map((v) => price(v.judge_usd))
      ) +
      '<small>Arbeit inklusive Wiederholungen. Preise können geschätzt sein.</small></section></div>'
    )
  }
  function rendered() {
    const solo = soloRun(current.report)
    seriesContext()
    if (files.includes(current)) $('#origin').textContent = 'Datei · ' + $('#origin').textContent
    else if (current.report?.origin === 'local')
      $('#origin').textContent = 'Lokal · ' + $('#origin').textContent
    for (const button of tabs.querySelectorAll('[data-page]'))
      button.onclick = () => go(button.dataset.page === 'compare' ? 'results' : button.dataset.page)
    for (const el of tabs.querySelectorAll('[data-to]')) {
      el.hidden = !current.plan || (solo && el.dataset.to === 'rounds')
      if (el.dataset.to === 'evidence') el.textContent = solo ? 'Artefakte' : 'Code-Diff'
    }
    for (const el of tabs.querySelectorAll('button:not(#help)')) {
      const active = (el.dataset.to ?? el.dataset.page) === (route === 'results' ? 'compare' : route)
      el.classList.toggle('active', active)
      if (active) el.setAttribute('aria-current', 'page')
      else el.removeAttribute('aria-current')
    }
    $('#plWelcome').hidden = !(
      current.source === 'demo' &&
      all().length === 1 &&
      !sessionStorage.getItem('pl-welcome') &&
      route === 'results'
    )
    $('#plPair').replaceChildren()
    $('#plSummary').replaceChildren()
    $('#view').hidden = route === 'rounds'
    if (!current.report || page !== 'compare') return
    if (current.report.variants.length > 2 || isLive(current.report)) {
      const info = document.createElement('details')
      info.innerHTML =
        (solo ? '<summary>Modell</summary>' : '<summary>Modelle und Varianten</summary>') +
        pair()
          .map(
            (v, i) =>
              '<div class="plLine"><b>' +
              letters()[i] +
              '</b><code>' +
              esc(v.model) +
              '</code><button class="plain">Modell-ID kopieren</button></div>'
          )
          .join('')
      info.querySelectorAll('button').forEach(
        (el, i) =>
          (el.onclick = async () => {
            try {
              await navigator.clipboard.writeText(pair()[i].model)
              el.textContent = 'Kopiert'
            } catch {
              el.textContent = 'Zum Kopieren die ID markieren'
            }
          })
      )
      $('#plPair').append(info)
    }
    if ($('#candidate')) {
      move('#plPair', $('#candidate').parentElement)
      $('#candidate').onchange = (e) => {
        selected = +e.target.value
        side = offset = 0
        render()
      }
    }
    if (solo) return
    const board = route === 'rounds' ? null : PLStatistics.singleBoard(current)
    $('#plSummary').innerHTML =
      (board ? summary(board) : '') + (current.plan ? '<section id="plMatrix"></section>' : '')
    if (current.plan) {
      matrix($('#plMatrix'))
      if (route === 'results') {
        board.pairs = board.pairs.filter((p) => pair().every((v) => p.ids.includes(v.id)))
        $('#plSummary').insertAdjacentHTML(
          'beforeend',
          '<section class="plMore"><details><summary>Vergleich der Paare · Intervalle, Ausreißer und Unterschiede</summary>' +
            PLStatistics.decisions(board) +
            '</details></section>'
        )
      }
    }
  }
  function stage(step) {
    if (restoring || !['pair', 'draft'].includes(route)) return
    save()
    history.pushState({ ...state(), stage: step, id: crypto.randomUUID(), y: 0 }, '')
  }
  function editor(template, ownTask = false) {
    const host = pages.pair
    if (host.dataset.edited && !window.confirm('Ungespeicherten Einzelvergleich verwerfen?')) return
    delete host.dataset.edited
    host.dataset.draftId = crypto.randomUUID()
    host.innerHTML =
      '<div class="plLine"><h1>' +
      (template
        ? 'Benchmark anpassen'
        : ownTask === 'program'
          ? '<span class="plEyebrow">Benchmark-Designer</span>Eigenes Programm'
          : ownTask
            ? 'Eigene Funktion'
            : 'Git-Vergleich') +
      '</h1>' +
      dest(template ? 'library' : 'new', template ? 'Zur Bibliothek' : 'Zur Auswahl') +
      '</div><section></section>'
    host.querySelector('section').append($('#liveForm').content.cloneNode(true))
    host.oninput = (e) => {
      if (!e.target.closest('#confirmPage')) host.dataset.edited = 'yes'
    }
    go('pair')
    return host
  }
  function draft() {
    if (dirty && !window.confirm('Ungespeicherten Entwurf verwerfen?')) return
    dirty = true
    const host = pages.draft
    host.dataset.draftId = crypto.randomUUID()
    host.innerHTML =
      '<h1>Neuer Vergleich</h1><section><p role="alert" id="plDraftError" hidden></p><div class="series">Aufgaben laden …</div></section>'
    go('draft')
    return host.querySelector('.series')
  }
  function finished() {
    dirty = false
    pages.draft.replaceChildren()
  }
  window.addEventListener('beforeunload', (event) => {
    if (dirty || pages.pair.dataset.edited || pages.replay.dataset.edited) {
      event.preventDefault()
      event.returnValue = true
    }
  })
  const originalSave = $('#save').onclick
  $('#save').onclick = () => {
    const data = current.report ?? current.legacy
    showModal(
      'Export prüfen',
      '<p>Nur Kennzahlen und Berichtsdaten. IDs, Modellnamen, Varianten und Metadaten können Rückschlüsse erlauben. Keine Rohprotokolle, Lösungen oder verdeckten Testfälle. Prüfe den Inhalt vor der manuellen Weitergabe.</p><pre>' +
        esc(JSON.stringify(data, null, 2)) +
        '</pre><button class="primary" id="plDownload">JSON herunterladen</button>'
    )
    $('#plDownload').onclick = () => {
      originalSave()
      $('#modal').close()
    }
  }
  window.PLShell = {
    go,
    identify,
    unavailable,
    save,
    picked,
    rendered,
    draft,
    finished,
    variantChanges,
    editor,
    stage,
    series: (tasks) => openSeries(null, false, tasks),
    goal: () => goal,
    route: () => route,
  }
})()
