'use strict'

;(() => {
  const missing = 'Kein eindeutiges Artefakt für diesen Versuch'
  const choices = new Map()

  // Resolve the plan first. Neither display letters nor array order identify a slot.
  function selectAttempt(item, round, variant, attempt) {
    const { plan, report, source, studyIndex } = item
    if (!plan || !report || ['study_id', 'task_id', 'suite', 'origin'].some((k) => plan[k] !== report[k]))
      return null
    const slots = plan.slots.filter((s) => s.repetition === round && s.variant_id === variant)
    if (slots.length !== 1) return null
    const slot = slots[0].id
    const rows = item.attempts.filter((r) => r.slot_id === slot).sort((a, b) => a.attempt_no - b.attempt_no)
    const number = attempt ?? rows.at(-1)?.attempt_no
    const matches = rows.filter((r) => r.attempt_no === number)
    const row = matches.length === 1 ? matches[0] : null
    const local =
      plan.origin === 'local' &&
      Number.isInteger(studyIndex) &&
      (studyIndex === 0 ? source === 'live' : studyIndex > 0 && source === 'CLI ' + studyIndex)
    const request =
      local && row
        ? {
            id: report.study_id,
            study: studyIndex,
            revision: report.report_id,
            round,
            variant,
            slot,
            attempt: number,
          }
        : null
    const sample =
      source === 'demo' &&
      plan.origin === 'synthetic' &&
      plan.study_id === 'demo-review' &&
      plan.suite === 'demo-v1' &&
      item.demoEvidence?.[slot]
    const demo = row && sample && sample.attempt_no === number ? sample : null
    const patch = !!request && plan.suite === 'agent-replay-v1' && row.patch === true
    const unique = request && rows.length === 1 && plan.suite !== 'agent-replay-v1'
    const names = demo ? Object.keys(demo.files) : unique ? (item.artifactFiles?.[slot] ?? []) : []
    const capture = !!unique && !!row.evaluation?.ram?.capture && !!item.captureSlots?.includes(slot)
    return { variant, slot, row, rows, request, demo, patch, names, capture }
  }

  // A path in a patch is only a display label. Both sides come from the same
  // verified journal record, including deletions and newly created empty files.
  function patchGroups(patches) {
    const groups = []
    const file = (label, name, text) => ({ label, name, text: text ?? '' })
    if (patches.length === 2) {
      const [a, b] = patches
      const entries = []
      for (const [name, left] of Object.entries(a.patch)) {
        if (!Object.hasOwn(b.patch, name)) continue
        const right = b.patch[name]
        if (left.before !== right.before) continue
        const versions = patches.map((p) => {
          const text = p.patch[name].after
          return file(p.label + (text === null ? ' · gelöscht' : ''), name, text)
        })
        entries.push({ title: name, key: JSON.stringify(['pair', name]), files: versions })
      }
      if (entries.length) groups.push({ label: a.label + ' ↔ ' + b.label, entries })
    }
    for (const { label, patch } of patches) {
      for (const [name, { before, after }] of Object.entries(patch)) {
        const old = file(label + ' · vorher', name, before)
        const next = file(label + ' · nachher', name, after)
        const key = (mode) => JSON.stringify([label, name, mode])
        const state = before === null ? 'Neu' : after === null ? 'Gelöscht' : 'Geändert'
        const entries = [{ title: state + ' · Diff', key: key('diff'), files: [old, next] }]
        if (before !== null) entries.push({ title: 'Vorher', key: key('before'), files: [old] })
        if (after !== null) entries.push({ title: 'Nachher', key: key('after'), files: [next] })
        groups.push({ label: label + ' · ' + name, entries })
      }
    }
    return groups
  }

  function add(parent, tag, text, cls) {
    const node = document.createElement(tag)
    if (text != null) node.textContent = text
    if (cls) node.className = cls
    parent.append(node)
    return node
  }
  function action(parent, title, fn, cls) {
    const button = add(parent, 'button', title, cls)
    button.onclick = fn
    return button
  }
  function details(parent, { row, demo }) {
    if (demo) add(parent, 'p', demo.check, 'evCheck')
    const e = row.evaluation
    if (e?.ram) {
      const info = passedTests(row)
      if (info !== '–') add(parent, 'p', info.includes('/') ? info + ' Prüfungen bestanden' : info)
      const checks = []
      for (const [key, name] of [
        ['movement', 'Bewegung'],
        ['sound', 'Ton'],
      ]) {
        if (e.ram[key] != null) checks.push(name + (e.ram[key] ? ' erkannt' : ' fehlt'))
      }
      if (checks.length) add(parent, 'small', checks.join(' · '))
    } else if (e && row.status === 'completed' && row.defects != null && row.defects <= e.checks) {
      add(parent, 'p', num(e.checks - row.defects) + ' von ' + num(e.checks) + ' Prüfungen bestanden')
    } else if (row.defects != null) {
      add(parent, 'p', num(row.defects) + (row.defects === 1 ? ' erfasster Fehler' : ' erfasste Fehler'))
    }
    if (e?.project) {
      const labels = {
        correctness: 'Korrektheit',
        regression: 'Regression',
        performance: 'Laufzeit',
        resources: 'Ressourcen',
        tools: 'Werkzeuge',
        quality: 'Codequalität',
      }
      const p = e.project
      add(parent, 'small', 'Gespeicherte Zwischenstände · ' + p.checkpoints)
      if (p.protected_changed) add(parent, 'p', 'Abgelehnt wegen Änderung einer geschützten Datei.')
      if (p.total) {
        add(parent, 'p', p.earned + ' / ' + p.total + ' Punkte')
        for (const [key, d] of Object.entries(p.dimensions))
          add(parent, 'p', labels[key] + ' · ' + d.earned + ' / ' + d.total)
      }
    } else if (e?.program) {
      const p = e.program
      add(
        parent,
        'small',
        (programLanguages[p.language] ?? 'Sprache unbekannt') +
          ' · ' +
          p.earned +
          ' / ' +
          p.total +
          ' Punkte'
      )
      for (const c of p.cases)
        add(
          parent,
          'p',
          c.label +
            ' · ' +
            programStatus[c.status] +
            ' · ' +
            (c.status === 'ok' ? c.weight : 0) +
            ' / ' +
            c.weight
        )
    } else if (!demo && e && !e.ram) add(parent, 'small', 'Keine einzelnen Testfälle gespeichert.')
    const diag = add(parent, 'details')
    add(diag, 'summary', 'Messwerte und Prüfung')
    const metrics = add(diag, 'dl')
    const metric = (title, value) => {
      add(metrics, 'dt', title)
      add(metrics, 'dd', value === '–' ? 'Unbekannt' : value)
    }
    metric('Arbeitszeit', seconds(row.elapsed_s))
    metric('Arbeit', money(row.cost_usd))
    metric('Tokens', num(row.tokens))
    metric('Prüfzeit', seconds(e?.judge_s))
    metric('Prüfkosten', money(row.judge_cost_usd))
    if (row.recall != null) metric('Recall', percent(row.recall * 100))
    if (e?.reproduced != null) metric('Review-Befund reproduziert', e.reproduced ? 'Ja' : 'Nein')
    if (e?.ram) {
      for (const [k, title] of [
        ['bytes', 'Größe'],
        ['limit', 'Limit'],
        ['buffer_bytes', 'Metal-Puffer'],
        ['peak_rss_kib', 'Spitzenspeicher'],
      ]) {
        if (e.ram[k] != null) metric(title, num(e.ram[k]) + (k === 'peak_rss_kib' ? ' KiB' : ' B'))
      }
      if (e.ram.device) metric('GPU', e.ram.device)
      if (e.ram.gpu_ns != null) metric('GPU-Zeit · Median', num(e.ram.gpu_ns / 1e6, 2) + ' ms')
    }
    if (e?.model_conflict) add(diag, 'p', 'Die gemeldete Modell-ID weicht vom gewählten Modell ab.')
    const q = row.quality
    if (q) {
      const review = add(parent, 'details')
      add(
        review,
        'summary',
        'Separate KI-Bewertung' + (q.score == null ? '' : ' · ' + num(q.score, 1) + ' / 100')
      )
      add(review, 'small', q.model + ' · ohne Einfluss auf das Prüfergebnis')
      if (!q.ratings) add(review, 'p', 'Keine Einzelbewertungen verfügbar.')
      for (const [i, r] of (q.ratings ?? []).entries()) {
        add(review, 'strong', q.guidelines[i] + ' · ' + (r.score == null ? 'Offen' : num(r.score) + ' / 5'))
        add(review, 'p', r.reason)
      }
    }
  }
  function sampleDiff(parent, entries) {
    const [a, b] = entries.map((s) => s.demo.files['solution.js'].split('\n'))
    const pre = add(parent, 'pre', null, 'evSample')
    pre.tabIndex = 0
    pre.setAttribute('aria-label', 'Beispiel-Diff der ausgewählten Runde')
    for (const line of lineDiff(a, b).rows) {
      if (!line.changed) add(pre, 'span', '     ' + a[line.a])
      else {
        if (line.a != null) add(pre, 'span', '− ' + entries[0].variant + '  ' + a[line.a], 'evMinus')
        if (line.b != null) add(pre, 'span', '+ ' + entries[1].variant + '  ' + b[line.b], 'evPlus')
      }
    }
  }
  function render(host, item, round, variantId, otherId) {
    const { report } = item
    const ids = [report.baseline_id]
    if (report.variants.length > 1)
      ids.push(
        otherId ??
          (variantId === report.baseline_id
            ? report.variants.find((v) => v.id !== variantId)?.id
            : variantId)
      )
    const scope = JSON.stringify([item.source, item.studyIndex, report.report_id, round, ids])
    if (!choices.has(scope)) {
      if (choices.size >= 100) choices.delete(choices.keys().next().value)
      choices.set(scope, { attempts: new Map(), files: new Map() })
    }
    const state = choices.get(scope)
    const sides = ids.map((id) => selectAttempt(item, round, id, state.attempts.get(id)))
    host.replaceChildren()
    if (!ids.includes(variantId) || ids[0] === ids[1] || sides.some((s) => !s)) {
      add(host, 'section', missing)
      return
    }
    const view = add(host, 'section')
    const heading = add(view, 'div', null, 'plLine')
    add(heading, 'h1', 'Runde ' + num(round))
    const demo = sides.every((s) => s.demo)
    if (demo) add(heading, 'span', 'Synthetisches Beispiel', 'badge demo')
    const groups = sourceGroups(
      sides.map((s) => ({
        slot: s.slot,
        variant: s.variant,
        label: s.variant + ' · ' + s.slot + ' · Versuch ' + s.row?.attempt_no,
        name: s.names[0],
        names: s.names,
        read: async (name) =>
          s.demo ? s.demo.files[name] : (await api('live/evidence', { ...s.request, name })).text,
      }))
    )
    const cards = add(view, 'div', null, 'evSides')
    const controls = add(view, 'div', null, 'plLine evActions')
    const message = add(view, 'p')
    message.setAttribute('role', 'status')
    const active = sides.find((s) => s.variant === variantId)
    const open = (entries, key, context) => {
      const memory = JSON.stringify([context, variantId, ...sides.map((s) => s.row?.attempt_no)])
      const initial = context === 'source' ? active.slot : entries[0].entries[0].key
      openExplorer(entries, key ?? state.files.get(memory) ?? initial, (chosen) =>
        state.files.set(memory, chosen)
      )
    }
    let generation = 0
    const patches = async (button, selected) => {
      const token = ++generation
      button.disabled = true
      message.textContent = 'Patch wird geprüft …'
      try {
        const data = await Promise.all(
          selected.map(async (side) => ({
            label: side.variant,
            patch: (await api('live/evidence', { ...side.request, name: 'patch.json' })).patch,
          }))
        )
        if (token !== generation || !view.isConnected || view.closest('[hidden]')) return
        const empty = data.filter((p) => !Object.keys(p.patch).length)
        message.textContent = empty.map((p) => p.label + ' · Keine Dateien geändert.').join(' ')
        if (!empty.length)
          open(
            patchGroups(data),
            null,
            selected.map((s) => s.variant)
          )
      } catch {
        if (token === generation) message.textContent = missing
      } finally {
        button.disabled = false
      }
    }
    for (const side of sides) {
      const { row, slot, variant, rows } = side
      const card = add(cards, 'div', null, 'evSide')
      card.setAttribute('role', 'group')
      card.setAttribute('aria-label', 'Variante ' + variant)
      if (variantId === variant) card.setAttribute('aria-current', 'true')
      const title = add(card, 'div', null, 'plLine')
      const symbol = !row
        ? '–'
        : ({ failed: '!', timeout: '◷', cancelled: '⊘', completed: row.accepted ? '✓' : '×' }[row.status] ??
          '…')
      add(title, 'h2', variant + ' · ' + symbol + ' ' + (row ? statusName(row) : 'Kein Versuch'))
      if (sides.length > 1 && variantId === variant) add(title, 'span', 'Ausgewählt', 'badge')
      const model = report.variants.find((v) => v.id === variant)?.model
      if (model && model !== 'Demo') {
        const line = add(card, 'div', null, 'plLine')
        add(line, 'small', model)
        if (model.length > 24)
          action(
            line,
            'Modell-ID kopieren',
            async () => {
              try {
                await navigator.clipboard.writeText(model)
                message.textContent = 'Modell-ID kopiert.'
              } catch {
                message.textContent = 'Bitte markiere und kopiere die Modell-ID manuell.'
              }
            },
            'plain'
          )
      }
      const info = add(card, 'div', null, 'plLine evSlot')
      add(info, 'span', 'Slot ' + slot)
      if (rows.length > 1) {
        const label = add(info, 'label', 'Versuch ')
        const select = add(label, 'select')
        select.setAttribute('aria-label', 'Versuch für ' + variant)
        for (const r of rows)
          select.add(new Option(r.attempt_no + ' · ' + statusName(r), r.attempt_no, false, r === row))
        select.onchange = () => {
          state.attempts.set(variant, +select.value)
          render(host, item, round, variantId, otherId)
          const buttons = host.querySelectorAll('.evSlot select')
          buttons[[...cards.querySelectorAll('select')].indexOf(select)]?.focus({ preventScroll: true })
        }
      } else if (row) add(info, 'span', 'Versuch ' + num(row.attempt_no))
      if (row) details(card, side)
      const buttons = add(card, 'div', null, 'plLine evButtons')
      if (side.names.length) {
        const title = side.names[0].startsWith('solution.') ? 'Quelltext öffnen' : side.names[0] + ' öffnen'
        action(buttons, title, () => open(groups, slot, 'source')).setAttribute(
          'aria-label',
          variant + ' · ' + title
        )
      }
      if (side.patch)
        action(buttons, 'Patch öffnen', (e) => patches(e.currentTarget, [side])).setAttribute(
          'aria-label',
          variant + ' · Patch öffnen'
        )
      if (!side.names.length && !side.patch && !side.capture) add(buttons, 'p', missing, 'evMissing')
      if (
        side.request &&
        item.finder &&
        item.artifacts?.[slot] &&
        rows.length === 1 &&
        /^[A-H]1$/.test(slot)
      ) {
        action(
          buttons,
          'Im Finder zeigen',
          async () => {
            message.textContent = ''
            try {
              await api('live/reveal', { id: report.study_id, study: item.studyIndex, slot })
            } catch (e) {
              message.textContent = e.message
            }
          },
          'plain'
        )
      }
    }
    if (groups.some((g) => g.entries.some((e) => e.key === 'diff'))) {
      action(controls, 'Code-Diff öffnen', () => open(groups, 'diff', 'source'), 'primary')
    }
    if (active.names.length) action(controls, 'Code-Explorer', () => open(groups, null, 'source'))
    if (sides.length === 2 && sides.every((s) => s.patch))
      action(controls, 'Patches vergleichen', (e) => patches(e.currentTarget, sides), 'primary')
    const clips = sides.filter((s) => s.capture)
    if (clips.length) {
      const title =
        clips.length === 2 ? 'Aufnahmen synchron vergleichen' : 'Aufnahme ' + clips[0].variant + ' öffnen'
      action(controls, title, () =>
        watchClips(
          report.study_id,
          clips.map((s) => ({
            slot: s.slot,
            id: s.variant,
            name: s.slot,
            evidence: { ...s.request, name: 'capture.bin' },
          }))
        )
      )
      add(view, 'small', 'Kann Lichtblitze, schnelle Bewegungen und laute Töne enthalten. Start stumm.')
    }
    if (demo) sampleDiff(view, sides)
    if (groups.length || sides.some((s) => s.patch))
      add(view, 'small', 'Nur Text · Dateien werden nicht ausgeführt.')
  }
  if (typeof module !== 'undefined') module.exports = { selectAttempt, patchGroups }
  else window.PLEvidence = { render, selectAttempt }
})()
