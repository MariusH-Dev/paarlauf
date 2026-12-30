'use strict'

;(() => {
  const criteria = {
    patch: ['Verständlichkeit', 'Umfang der Änderung', 'Wartbarkeit', 'Umgang mit Randfällen'],
    code: ['Lesbarkeit', 'Struktur', 'Wartbarkeit', 'Umgang mit Randfällen'],
    av: ['Bewegung', 'Musikalischer Aufbau', 'Synchronität', 'Gesamteindruck'],
  }
  const sides = ['Nr. 1', 'Nr. 2']
  const modeLabel = { patch: 'Änderungen im Repository', code: 'Quellcode', av: 'Bild und Musik' }
  const maxVotes = 50

  function pairsFor(item) {
    if (
      !item.report?.complete ||
      !Number.isInteger(item.studyIndex) ||
      !(item.source === 'live' || /^CLI \d+$/.test(item.source))
    )
      return []
    if (item.report.suite === 'agent-replay-v1') {
      if (!item.plan?.slots) return []
      const { selectAttempt } = typeof module !== 'undefined' ? require('./evidence.js') : window.PLEvidence
      const pairs = []
      for (const round of new Set(item.plan.slots.map((s) => s.repetition))) {
        const ids = item.report.variants
          .map((v) => v.id)
          .filter((id) => {
            const side = selectAttempt(item, round, id)
            return (
              /^[A-H]$/.test(id) &&
              side?.patch &&
              side.rows.length === 1 &&
              side.row.status === 'completed' &&
              !side.row.evaluation?.model_conflict
            )
          })
          .sort()
        for (const [i, left] of ids.entries())
          for (const right of ids.slice(i + 1)) {
            pairs.push({ ids: [left, right], patch: true, round })
          }
      }
      return pairs
    }
    const choices = []
    for (const id of item.report.variants
      .map((v) => v.id)
      .filter((id) => /^[A-H]$/.test(id))
      .sort()) {
      const slot = id + '1'
      const row = item.attempts?.find((r) => r.slot_id === slot)
      if (row?.status !== 'completed' || row.evaluation?.model_conflict) continue
      const code = !!item.sourceSlots?.includes(slot) && /^solution\./.test(item.artifacts?.[slot])
      const av = item.source === 'live' && row.evaluation?.ram?.capture === true
      if (code || av) choices.push({ id, code, av })
    }
    const pairs = []
    for (const [i, left] of choices.entries())
      for (const right of choices.slice(i + 1)) {
        const code = left.code && right.code,
          av = left.av && right.av
        if (code || av) pairs.push({ ids: [left.id, right.id], code, av })
      }
    return pairs
  }

  function historyKey(item, mode, ids, round) {
    return (
      [
        'paarlauf.arena.v1',
        item.report.study_id,
        item.report.report_id,
        mode,
        [...ids].sort().join(''),
      ].join('.') + (round ? '.' + round : '')
    )
  }

  function validScores(mode, values) {
    return (
      Array.isArray(values) &&
      values.length === criteria[mode].length &&
      values.every((n) => Number.isInteger(n) && n >= 1 && n <= 5)
    )
  }

  function ballot(mode, order, scores, choice) {
    if (
      !['left', 'right', 'tie'].includes(choice) ||
      scores.length !== 2 ||
      !scores.every((s) => validScores(mode, s))
    )
      throw Error('Vergib alle Punkte und wähle dein Gesamturteil.')
    return {
      at: Date.now(),
      pick: choice === 'tie' ? 'tie' : order[choice === 'left' ? 0 : 1],
      scores: { [order[0]]: scores[0], [order[1]]: scores[1] },
    }
  }

  function results(raw, mode, [a, b]) {
    let rows
    try {
      rows = JSON.parse(raw)
    } catch {
      return []
    }
    if (!Array.isArray(rows)) return []
    return rows
      .slice(0, maxVotes)
      .filter(
        (r) =>
          r &&
          Number.isSafeInteger(r.at) &&
          r.at > 0 &&
          r.at <= 8640000000000000 &&
          [a, b, 'tie'].includes(r.pick) &&
          validScores(mode, r.scores?.[a]) &&
          validScores(mode, r.scores?.[b])
      )
      .map((r) => ({ at: r.at, pick: r.pick, scores: { [a]: r.scores[a], [b]: r.scores[b] } }))
  }

  function summarize(rows, [a, b]) {
    const tally = { [a]: 0, [b]: 0, tie: 0 }
    for (const row of rows) tally[row.pick]++
    return tally
  }

  if (typeof module !== 'undefined') {
    module.exports = { pairsFor, ballot, results, summarize, historyKey }
    return
  }

  function openArena() {
    const groups = items.map((item) => ({ item, pairs: pairsFor(item) })).filter((g) => g.pairs.length)
    if (!groups.length) {
      showModal(
        'Blind Arena',
        '<div class="arena"><p>Es gibt noch kein passendes Paar. Schließe einen Live-Vergleich mit zwei gespeicherten Lösungen oder zwei Aufnahmen ab und öffne die Arena erneut.</p></div>'
      )
      return
    }
    showModal(
      'Blind Arena',
      '<div class="arena"><p>Vergleiche zwei Ergebnisse ohne Modellnamen und Messwerte. Die Seiten werden vor jeder Runde neu ausgelost.</p>' +
        '<label>Experiment<select id="arenaStudy"></select></label>' +
        '<div class="arenaChoices"><label>Paar<select id="arenaPair"></select></label>' +
        '<label>Bewerten<select id="arenaMode"></select></label></div>' +
        '<p class="small">Kommentare im Code oder der Stil einer Lösung können die Herkunft verraten. Bewertungen bleiben in diesem Browser und ändern den technischen Bericht nicht.</p>' +
        '<div class="row"><button id="arenaHistory" class="plain"></button><span class="spacer"></span><button class="primary" id="arenaStart">Blind vergleichen</button></div></div>'
    )
    const study = $('#arenaStudy'),
      pair = $('#arenaPair'),
      mode = $('#arenaMode'),
      history = $('#arenaHistory')
    groups.forEach(({ item }, i) =>
      study.add(new Option(entryName(item) + ' · ' + item.report.study_id.slice(-8), i))
    )
    study.selectedIndex = Math.max(
      0,
      groups.findIndex((g) => g.item === current)
    )
    function options() {
      const { item, pairs } = groups[study.selectedIndex]
      const { ids, round } = pairs[pair.selectedIndex]
      const key = historyKey(item, mode.value, ids, round)
      return { item, ids, key, round, mode: mode.value }
    }
    function updateHistory() {
      const { ids, mode, key } = options()
      const n = readVotes(key, mode, ids).length
      history.hidden = !n
      history.textContent = 'Verlauf (' + n + ')'
    }
    pair.onchange = () => {
      const choice = groups[study.selectedIndex].pairs[pair.selectedIndex]
      mode.replaceChildren()
      for (const k of ['av', 'code', 'patch']) if (choice[k]) mode.add(new Option(modeLabel[k], k))
      updateHistory()
    }
    study.onchange = () => {
      const { item, pairs } = groups[study.selectedIndex]
      pair.replaceChildren(
        ...pairs.map(
          ({ ids, round }, i) =>
            new Option('Variante ' + ids.join(' und ') + (round ? ' · Runde ' + round : ''), i)
        )
      )
      if (item === current) {
        const vs = variants()
        const wanted = [vs[0].id, vs[selected]?.id].sort().join()
        pair.selectedIndex = Math.max(
          0,
          pairs.findIndex((p) => p.ids.join() === wanted)
        )
      }
      pair.onchange()
    }
    mode.onchange = updateHistory
    study.onchange()
    history.onclick = () => showHistory(options())
    $('#arenaStart').onclick = () => startRound(options())
  }

  function readVotes(key, mode, ids) {
    try {
      return results(localStorage.getItem(key), mode, ids)
    } catch {
      return []
    }
  }

  function description(item, id) {
    const v = item.report.variants.find((v) => v.id === id)
    return [
      id,
      providerName(providerId(v)),
      v.model,
      effortName(v),
      workflows[v.workflow] ?? v.workflow,
    ].join(' · ')
  }

  function showHistory(options, submission) {
    const { item, mode, ids, key } = options
    let rows = readVotes(key, mode, ids)
    let stored = true
    if (submission) {
      rows = [submission.vote, ...rows].slice(0, maxVotes)
      try {
        localStorage.setItem(key, JSON.stringify(rows))
      } catch {
        stored = false
      }
    }
    const tally = summarize(rows, ids)
    const order = submission?.order ?? ids
    const winner = submission?.vote.pick
    const info =
      winner === 'tie'
        ? 'Dein Urteil · Gleichstand'
        : winner
          ? 'Deine Wahl · Variante ' + winner
          : 'Verlauf'
    showModal(
      'Blind Arena · ' + modeLabel[mode],
      '<div class="arena"><h3>' +
        info +
        '</h3>' +
        '<div class="arenaPeople">' +
        order
          .map(
            (id, i) =>
              '<div><b>' +
              (submission ? sides[i] + ' · ' : '') +
              num(tally[id]) +
              '× gewählt</b>' +
              '<span>' +
              esc(description(item, id)) +
              '</span></div>'
          )
          .join('') +
        '</div>' +
        '<p>' +
        num(rows.length) +
        ' Bewertungen · ' +
        num(tally.tie) +
        '× Gleichstand · ' +
        esc(entryName(item)) +
        '</p>' +
        (stored
          ? ''
          : '<p role="alert">Der Browser konnte deine Bewertung nicht speichern. Lade das Urteil herunter, um es zu behalten.</p>') +
        '<div id="arenaPast"></div><p class="small">Die letzten 50 Urteile zu diesem Paar bleiben im Browser. Wiederholungen können von derselben Person stammen.</p>' +
        (submission?.comment
          ? '<p class="small">Deine Notiz ist nur im Download dieser Runde enthalten.</p>'
          : '') +
        '<div class="row"><button id="arenaBack">Zur Auswahl</button><button id="arenaForget" class="plain">Verlauf löschen</button><span class="spacer"></span>' +
        '<button id="arenaExport" class="primary">Urteile herunterladen</button></div></div>'
    )
    for (const [i, row] of rows.entries()) {
      const details = document.createElement('details')
      details.open = i === 0
      const summary = document.createElement('summary')
      summary.textContent =
        new Date(row.at).toLocaleString('de-DE') +
        ' · ' +
        (row.pick === 'tie' ? 'Gleichstand' : 'Variante ' + row.pick)
      details.append(summary)
      for (const [j, label] of criteria[mode].entries()) {
        const line = document.createElement('div')
        line.textContent =
          label + ' · ' + order.map((id) => id + ' ' + row.scores[id][j] + '/5').join(' · ')
        details.append(line)
      }
      $('#arenaPast').append(details)
    }
    $('#arenaBack').onclick = openArena
    $('#arenaForget').onclick = () => {
      if (!confirm('Alle Urteile zu diesem Paar im gewählten Modus aus dem Browser löschen?')) return
      try {
        localStorage.removeItem(key)
      } catch {
        return error('#notice', 'Der Browser hat das Löschen blockiert.')
      }
      openArena()
    }
    $('#arenaExport').onclick = () =>
      downloadJson(
        {
          schema_version: 1,
          study_id: item.report.study_id,
          report_id: item.report.report_id,
          mode,
          criteria: criteria[mode],
          votes: rows,
          ...(options.round ? { round: options.round, variants: ids } : {}),
          ...(submission?.comment
            ? { current_note: { at: submission.vote.at, order, comment: submission.comment } }
            : {}),
        },
        'paarlauf-arena.json'
      )
  }

  async function startRound(options) {
    const { item, mode, ids } = options
    const order = crypto.getRandomValues(new Uint8Array(1))[0] % 2 ? [...ids].reverse() : [...ids]
    const id = item.report.study_id,
      modal = $('#modal')
    let player
    if (mode === 'av') {
      // Reuse the checked capture player. Only the slot request needs the real identity.
      const ready = watchClips(
        id,
        order.map((v, i) => ({ slot: v + '1', id: sides[i], name: 'Aufnahme' }))
      )
      $('#modalTitle').textContent = 'Blind Arena · Bild und Musik'
      player = $('#player')
      player.classList.add('arena')
      await ready
      if (!modal.open || !player.isConnected || $('#controls').hidden) return
    } else {
      showModal(
        'Blind Arena · ' + modeLabel[mode],
        '<div class="arena arenaCode"><p>Beide Lösungen werden geladen …</p></div>'
      )
      const reader = $('.arenaCode')
      try {
        const data = await Promise.all(
          order.map(async (v) => {
            if (mode !== 'patch') return api('live/source', { id, study: item.studyIndex, slot: v + '1' })
            const side = window.PLEvidence.selectAttempt(item, options.round, v)
            const { patch } = await api('live/evidence', { ...side.request, name: 'patch.json' })
            const text = Object.entries(patch)
              .map(
                ([name, { before, after }]) =>
                  name + '\n\nVorher\n' + (before ?? '–') + '\n\nNachher\n' + (after ?? '–')
              )
              .join('\n\n──────────\n\n')
            return { text: text || 'Keine Änderungen' }
          })
        )
        if (!modal.open || !reader.isConnected) return
        reader.replaceChildren()
        for (const [i, source] of data.entries()) {
          const col = document.createElement('div'),
            label = document.createElement('b'),
            code = document.createElement('pre')
          label.textContent = sides[i]
          code.setAttribute('aria-label', 'Quellcode ' + sides[i])
          code.tabIndex = 0
          code.textContent = source.text
          col.append(label, code)
          reader.append(col)
        }
      } catch (e) {
        if (reader.isConnected) reader.textContent = e.message
        return
      }
    }
    const form = document.createElement('form')
    form.className = 'arenaRating'
    form.innerHTML =
      '<p>Vergib für jede Seite 1 (schwach) bis 5 (sehr gut) Punkte. Dein Gesamturteil ist unabhängig von der Summe.</p>' +
      '<div class="arenaGrid"><b>Kriterium</b><b>' +
      sides[0] +
      '</b><b>' +
      sides[1] +
      '</b>' +
      criteria[mode]
        .map(
          (label, i) =>
            '<span>' +
            label +
            '</span>' +
            sides
              .map(
                (side, j) =>
                  '<select required aria-label="' +
                  label +
                  ' ' +
                  side +
                  '" name="score' +
                  j +
                  i +
                  '">' +
                  '<option value="">–</option><option>1</option><option>2</option><option>3</option><option>4</option><option>5</option></select>'
              )
              .join('')
        )
        .join('') +
      '</div>' +
      '<fieldset><legend>Was überzeugt dich insgesamt?</legend>' +
      [
        ['left', sides[0]],
        ['tie', 'Gleichstand'],
        ['right', sides[1]],
      ]
        .map(
          ([value, label]) =>
            '<label><input type="radio" name="choice" value="' + value + '" required>' + label + '</label>'
        )
        .join('') +
      '</fieldset>' +
      '<label>Notiz zur Runde · optional, nur für den Download<textarea name="comment" rows="2" maxlength="1000" autocomplete="off"></textarea></label>' +
      '<button class="primary">Werten und auflösen</button>'
    $('#content').append(form)
    modal.addEventListener(
      'close',
      () => {
        if (form.isConnected) $('#content').replaceChildren()
      },
      { once: true }
    )
    form.onsubmit = (event) => {
      event.preventDefault()
      const data = new FormData(form)
      const scores = sides.map((_, j) => criteria[mode].map((_, i) => +data.get('score' + j + i)))
      const vote = ballot(mode, order, scores, data.get('choice'))
      const submission = { vote, order, comment: data.get('comment').trim() }
      form.querySelector('button').disabled = true
      // Close first so the existing player's close handler stops audio and releases the capture.
      if (player) {
        modal.addEventListener('close', () => showHistory(options, submission), { once: true })
        modal.close()
      } else showHistory(options, submission)
    }
  }

  $('#arena').onclick = openArena
})()
