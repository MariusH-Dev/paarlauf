'use strict'

;(() => {
  const allKnown = (values) => values.length > 0 && values.every(Number.isFinite)
  const sum = (values) => (allKnown(values) ? values.reduce((a, b) => a + b, 0) : null)
  const median = (values) => {
    if (!allKnown(values)) return null
    const sorted = [...values].sort((a, b) => a - b),
      mid = Math.floor(values.length / 2)
    return (sorted[mid] + sorted[sorted.length - 1 - mid]) / 2
  }
  const ids = 'ABCDEFGH'

  // Wilson score limits for a binomial proportion. Never infer observations from planned counts.
  function wilson(passed, n) {
    if (!n) return null
    const p = passed / n,
      z = 1.96,
      d = 1 + (z * z) / n
    const center = (p + (z * z) / (2 * n)) / d,
      half = (z * Math.sqrt((p * (1 - p) + (z * z) / (4 * n)) / n)) / d
    return [passed ? center - half : 0, passed === n ? 1 : center + half]
  }

  // Rounded two-sided t critical values. Round degrees of freedom down between table entries.
  const critical = [
    null,
    12.706,
    4.303,
    3.182,
    2.776,
    2.571,
    2.447,
    2.365,
    2.306,
    2.262,
    2.228,
    2.201,
    2.179,
    2.16,
    2.145,
    2.131,
    2.12,
    2.11,
    2.101,
    2.093,
    2.086,
    2.08,
    2.074,
    2.069,
    2.064,
    2.06,
    2.056,
    2.052,
    2.048,
    2.045,
    2.042,
  ]
  function describe(values) {
    const n = values.length
    if (!n) return { mean: null, sd: null, interval: null, outliers: [] }
    const mean = sum(values) / n
    const sd = n > 1 ? Math.sqrt(sum(values.map((x) => (x - mean) ** 2)) / (n - 1)) : null
    const t = critical[n - 1] ?? (n > 120 ? 1.98 : n > 60 ? 2.001 : n > 40 ? 2.021 : 2.042)
    const half = (t * sd) / Math.sqrt(n)
    const ordered = [...values].sort((a, b) => a - b)
    const quantile = (q) => {
      const f = q * (n - 1),
        lo = Math.floor(f)
      return ordered[lo] + (ordered[Math.ceil(f)] - ordered[lo]) * (f - lo)
    }
    const low = quantile(0.25),
      high = quantile(0.75),
      margin = 1.5 * (high - low)
    const outliers = []
    if (n >= 5)
      values.forEach((v, i) => {
        if (v < low - margin || v > high + margin) outliers.push(i)
      })
    return {
      mean,
      sd,
      interval: n > 1 && Number.isFinite(half) ? [mean - half, mean + half] : null,
      outliers,
    }
  }

  const metrics = {
    elapsed_s: 'Zeit (s)',
    cost_usd: 'Kosten (USD)',
    tokens: 'Tokens',
    defects: 'Mängel',
    grade: 'Codepunkte',
  }
  function pairedEvidence(board, items, rounds) {
    if (board.incompatible || items.some((item) => !item.plan)) return []
    const byVariant = new Map(board.rows.map((r) => [r.id, new Map()]))
    for (const item of items) {
      const groups = new Map(item.plan.slots.map((s) => [s.id, []]))
      for (const a of item.attempts) groups.get(a.slot_id).push(a)
      for (const slot of item.plan.slots) {
        const group = groups.get(slot.id).sort((a, b) => a.attempt_no - b.attempt_no)
        const last = group.at(-1)
        if (!last || last.status == null) continue
        const evaluated = group.filter((a) => a.status === 'completed').at(-1)
        const total = (key) => sum(group.map((a) => a[key]))
        const round = rounds?.get(item.report.study_id) ?? slot.repetition
        byVariant.get(slot.variant_id).set(round, {
          stable: group.every((a) => a.status === 'completed'),
          pass: group.some((a) => a.accepted === true),
          elapsed_s: total('elapsed_s'),
          cost_usd: total('cost_usd'),
          tokens: total('tokens'),
          defects: evaluated?.defects,
          grade:
            !board.reviewDrift && evaluated?.quality?.status === 'done' ? evaluated.quality.score : null,
        })
      }
    }
    const pairs = []
    for (const [i, left] of board.rows.entries())
      for (const right of board.rows.slice(i + 1)) {
        const ids = [left.id, right.id],
          [a, b] = ids.map((id) => byVariant.get(id))
        const matched = [...a.keys()].filter((k) => b.has(k)).sort((x, y) => x - y)
        const n = matched.length,
          planned = left.planned
        const ratesFor = (field) =>
          [a, b].map((group) => {
            const passed = matched.filter((k) => group.get(k)[field]).length
            return { passed, interval: wilson(passed, n) }
          })
        const rates = ratesFor('pass'),
          reliability = ratesFor('stable')
        const ready =
          board.comparable && n === planned && n >= 5 && reliability.every((r) => r.passed === n)
        const outcomes = { both: 0, left: 0, right: 0, neither: 0 }
        const undisrupted = { ...outcomes }
        for (const k of matched) {
          const leftPassed = a.get(k).pass,
            rightPassed = b.get(k).pass
          const outcome = leftPassed ? (rightPassed ? 'both' : 'left') : rightPassed ? 'right' : 'neither'
          outcomes[outcome]++
          if (a.get(k).stable && b.get(k).stable) undisrupted[outcome]++
        }
        const [x, y] = rates.map((r) => r.interval)
        const favors = ready ? (x[0] > y[1] ? left.id : y[0] > x[1] ? right.id : null) : null
        const details = {}
        for (const key of Object.keys(metrics)) {
          const sample = matched.filter(
            (k) => Number.isFinite(a.get(k)[key]) && Number.isFinite(b.get(k)[key])
          )
          const stats = [a, b].map((group) => {
            const values = sample.map((k) => group.get(k)[key])
            const info = describe(values)
            info.outliers = info.outliers.map((i) => ({ round: sample[i], value: values[i] }))
            return info
          })
          const delta = describe(sample.map((k) => b.get(k)[key] - a.get(k)[key]))
          delete delta.outliers
          const ci = delta.interval
          let better = null
          if (ready && sample.length === n && ci && (ci[0] > 0 || ci[1] < 0))
            better = ids[Number(ci[0] > 0 === (key === 'grade'))]
          details[key] = { n: sample.length, stats, delta, favors: better }
        }
        const efficiency = [a, b].map((group, j) => {
          const per = (key) => {
            const value = sum(matched.map((k) => group.get(k)[key]))
            return value == null || !rates[j].passed ? null : value / rates[j].passed
          }
          return { elapsed_s: per('elapsed_s'), tokens: per('tokens'), cost_usd: per('cost_usd') }
        })
        pairs.push({
          ids,
          n,
          planned,
          acceptance: { rates, favors, outcomes, undisrupted },
          reliability,
          metrics: details,
          efficiency,
        })
      }
    return pairs
  }

  function collect(variant, items, planned) {
    const found = items.map((x) => x.report.variants.find((v) => v.id === variant.id))
    const slots = items.flatMap((item) =>
      (item.plan?.slots ?? [])
        .filter((s) => s.variant_id === variant.id)
        .map((s) => (item.attempts ?? []).filter((a) => a.slot_id === s.id))
    )
    const totals = (field) => found.reduce((n, v) => n + v[field], 0)
    const statuses = (field) => found.reduce((n, v) => n + (v.by_status[field] ?? 0), 0)
    const started = totals('started'),
      accepted = totals('accepted')
    const complete =
      started === planned && totals('planned') === planned && items.every((x) => x.report.complete)
    const completed = items.some((i) => !i.plan)
      ? totals('attempts') === started
        ? statuses('completed')
        : null
      : slots.filter((group) => group.some((a) => a.status === 'completed')).length
    const evidence = complete && slots.length === planned && slots.every((group) => group.length > 0)
    const times = evidence ? slots.map((group) => sum(group.map((a) => a.elapsed_s))) : []
    const last = slots.map((group) =>
      [...group]
        .sort((a, b) => a.attempt_no - b.attempt_no)
        .filter((a) => a.status === 'completed')
        .at(-1)
    )
    const grades = evidence ? last.map((a) => (a?.quality?.status === 'done' ? a.quality.score : null)) : []
    const graded = grades.filter(Number.isFinite).length
    const usd = complete ? sum(found.map((v) => v.work_usd)) : null
    const ram = (key) => (evidence ? median(last.map((a) => a?.evaluation?.ram?.[key])) : null)
    const problems = statuses('timeout') + statuses('cancelled') + statuses('failed')
    return {
      ...variant,
      planned,
      started,
      accepted,
      completed,
      problems,
      workSeconds: complete ? sum(found.map((v) => v.work_s)) : null,
      median: median(times),
      min: allKnown(times) ? Math.min(...times) : null,
      max: allKnown(times) ? Math.max(...times) : null,
      tokens: evidence ? sum(slots.flat().map((a) => a.tokens)) : null,
      usd,
      perSuccess: usd == null || !accepted ? null : usd / accepted,
      judgeUsd: complete ? sum(found.map((v) => v.judge_usd)) : null,
      defects: complete && totals('defects_samples') === planned ? totals('defects_total') : null,
      grade: graded === planned ? sum(grades) / planned : null,
      graded,
      renderNs: ram('render_ns'),
      gpuNs: ram('gpu_ns'),
      bufferBytes: ram('buffer_bytes'),
      binaryBytes: ram('binary_bytes'),
      peakKiB: ram('peak_rss_kib'),
      cpuUs: ram('cpu_us'),
    }
  }

  function seriesTotals(boards) {
    if (boards.some((b) => b.incompatible)) return null
    return boards[0].rows.map(({ id, cli, model, config, workflow }, i) => {
      const total = (key) => sum(boards.map((b) => b.rows[i][key]))
      const accepted = total('accepted'),
        completed = total('completed')
      return {
        id,
        cli,
        model,
        config,
        workflow,
        accepted,
        completed,
        rejected: completed - accepted,
        planned: total('planned'),
        started: total('started'),
        problems: total('problems'),
        workSeconds: total('workSeconds'),
        usd: total('usd'),
        judgeUsd: total('judgeUsd'),
      }
    })
  }

  function reviewDrift(items, rows) {
    const graders = new Set(
      items.flatMap((item) =>
        (item.attempts ?? [])
          .map((a) => a.quality)
          .filter((q) => q?.status === 'done')
          .map((q) => JSON.stringify([q.provider, q.model, q.delivered_model, q.guidelines]))
      )
    )
    if (graders.size < 2) return false
    for (const row of rows) row.grade = null
    return true
  }

  function studyKey(item) {
    // The slot order and its seed vary across repetitions. Compare the remaining conditions.
    const { plan, report } = item,
      c = plan.conditions,
      b = plan.budget
    return JSON.stringify([
      report.suite,
      report.base,
      c.tools,
      c.environment,
      c.prompt,
      c.fixtures,
      c.hidden_checks,
      c.rubric,
      c.accounting,
      b.wall_s,
      b.usd,
      b.tokens,
      b.max_attempts,
      report.variants.map((v) => [v.id, v.cli, v.model, v.config, v.workflow]),
    ])
  }

  function taskBoard(series, task, index) {
    const name = series.tasks[task],
      jobs = series.queue.filter((j) => j.task === task)
    const configs = series.contenders.map((v, i) => ({
      id: ids[i],
      cli: v.cli,
      model: v.model,
      workflow: v.workflow,
      config: v.effort === 'server-default' ? v.effort : 'effort-' + v.effort,
    }))
    const seen = new Set(),
      rounds = new Set(),
      items = [],
      keys = new Set()
    const served = configs.map(() => new Set())
    let incompatible = jobs.length !== series.repeats,
      conflict = false
    for (const job of jobs) {
      if (seen.has(job.id) || rounds.has(job.round) || job.round < 1 || job.round > series.repeats) {
        incompatible = true
        continue
      }
      seen.add(job.id)
      rounds.add(job.round)
      const item = index.get(job.id)
      if (!item) continue
      const { plan, report } = item
      if (
        job.state === 'pending' ||
        item.source !== 'live' ||
        !plan ||
        report.origin !== 'local' ||
        report.task_id !== name ||
        report.study_id !== job.id ||
        report.variants.length !== configs.length ||
        plan.conditions.seed !== (job.seed ?? plan.conditions.seed) ||
        plan.slots.map((s) => s.variant_id).join('') !== job.order.join('') ||
        !configs.every((v, i) => {
          const actual = report.variants[i]
          const slot = plan.slots.find((s) => s.variant_id === v.id)
          const attempt = item.attempts?.find((a) => a.slot_id === slot?.id)
          const provider = attempt?.evaluation?.provider
          if (attempt?.status === 'completed')
            served[i].add(JSON.stringify(attempt.evaluation?.models ?? []))
          return (
            (!provider || provider === v.cli) &&
            actual.planned === 1 &&
            actual.id === v.id &&
            actual.model === v.model &&
            actual.config === v.config &&
            actual.workflow === v.workflow
          )
        })
      ) {
        incompatible = true
        continue
      }
      if (item.attempts?.some((a) => a.evaluation?.model_conflict)) conflict = true
      keys.add(studyKey(item))
      items.push(item)
    }
    incompatible ||= keys.size > 1 || conflict || served.some((models) => models.size > 1)
    const key = JSON.stringify([[...keys][0], served.map((models) => [...models][0])])
    const rows = configs.map((v) => collect(v, incompatible ? [] : items, series.repeats))
    const comparable =
      !incompatible &&
      items.length === series.repeats &&
      jobs.every((j) => j.state === 'done') &&
      items.every((i) => i.report.complete) &&
      rows.every((r) => !r.problems && r.completed === r.planned)
    const analyzerDrift =
      new Set(items.map((i) => String(i.plan.conditions.environment).includes(' claude-analyzer-v1')))
        .size > 1
    const board = {
      name,
      task,
      analyzerDrift,
      signature: series.signature,
      key,
      incompatible,
      comparable,
      rows,
      reviewDrift: reviewDrift(items, rows),
      studies: jobs.map((j) => ({ id: j.id, round: j.round, state: j.state, available: index.has(j.id) })),
    }
    board.pairs = pairedEvidence(board, items, new Map(jobs.map((j) => [j.id, j.round])))
    return board
  }

  function singleBoard(item) {
    const { report, plan } = item
    const rows = report.variants.map(({ id, cli, model, config, workflow, planned }) =>
      collect({ id, cli, model, config, workflow }, [item], planned)
    )
    const incompatible = !!item.attempts?.some((a) => a.evaluation?.model_conflict)
    const comparable =
      rows.length > 1 &&
      !!plan &&
      report.origin === 'local' &&
      report.complete &&
      !incompatible &&
      rows.every((r) => !r.problems && r.completed === r.planned)
    const board = {
      name: report.task_id,
      rows,
      comparable,
      incompatible,
      reviewDrift: reviewDrift([item], rows),
      studies: [{ id: report.study_id, available: true }],
    }
    board.pairs = pairedEvidence(board, [item])
    return board
  }

  function previousSeries(history, series) {
    const i = history.findIndex((s) => s.id === series.id)
    if (i >= 0 && series.signature)
      return history.slice(i + 1).find((p) => p.signature === series.signature && p.state === 'done')
  }

  function compareBoards(board, prior) {
    if (
      !prior ||
      !board.comparable ||
      !prior.comparable ||
      !board.signature ||
      board.signature !== prior.signature ||
      board.task !== prior.task ||
      board.key !== prior.key ||
      board.studies.some((s) => prior.studies.some((p) => s.id === p.id))
    )
      return null
    return board.rows.map((v, i) => {
      const then = prior.rows[i]
      return {
        id: v.id,
        points: (100 * (v.accepted - then.accepted)) / v.planned,
        seconds: v.median == null || then.median == null ? null : v.median - then.median,
        defects: v.defects == null || then.defects == null ? null : v.defects - then.defects,
      }
    })
  }

  if (typeof module !== 'undefined') {
    module.exports = {
      separation,
      wilson,
      describe,
      taskBoard,
      singleBoard,
      previousSeries,
      compareBoards,
      seriesTotals,
    }
    return
  }

  const states = {
    done: 'Abgeschlossen',
    paused: 'Pausiert',
    running: 'Läuft',
    failed: 'Fehler',
    cancelled: 'Abgebrochen',
    interrupted: 'Unterbrochen',
    pending: 'Geplant',
  }
  const date = (value) =>
    new Date(value).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' })
  function signed(value, unit) {
    if (value == null) return '–'
    const digits = Number.isInteger(value) ? 0 : 2
    if (Math.abs(value) < 0.005) value = 0
    return (value > 0 ? '+' : '') + num(value, digits) + ' ' + unit
  }
  const table = (heads, rows) =>
    '<div class="lbTable"><table><thead><tr>' +
    heads.map((h) => '<th scope="col">' + h + '</th>').join('') +
    '</tr></thead><tbody>' +
    rows.map((cells) => '<tr>' + cells.map((cell) => '<td>' + cell + '</td>').join('') + '</tr>').join('') +
    '</tbody></table></div>'
  const badge = (id) => '<b class="lbBadge">' + esc(id) + '</b>'
  const fraction = (n, total) => (n == null ? '–' : num(n) + ' / ' + num(total))

  function identity(v) {
    const adapter = providerName(v.cli) ?? v.cli,
      effort = v.config === 'server-default' ? 'Standard' : v.config.replace(/^effort-/, '')
    const flow = workflows[v.workflow] ?? v.workflow
    const subtitle = v.model === 'Demo' ? 'Demo' : [adapter, effort, flow].join(' · ')
    return (
      '<div class="lbIdentity">' +
      badge(v.id) +
      '<div><strong>' +
      esc(v.model === 'Demo' ? v.workflow : v.model) +
      '</strong>' +
      '<small>' +
      esc(subtitle) +
      '</small></div></div>'
    )
  }

  function advice(board, synthetic, aggregate) {
    if (synthetic) return 'Diese Daten sind synthetisch und erlauben keine Aussage über reale Modelle.'
    if (aggregate)
      return 'Dieser Bericht enthält nur Summen. Für Laufzeitstreuung und eine Einordnung fehlen die einzelnen Versuche.'
    if (board.analyzerDrift)
      return 'Abweichende Bedingungen beim Claude-Analyzer. Wiederhole die Serie durchgehend mit oder ohne Mitschnitt. Die Zusatzzeit kann Messwerte beeinflussen.'
    if (board.incompatible)
      return 'Abweichende Bedingungen, Modellkonflikt oder ungültige Zuordnung. Prüfe die einzelnen Berichte.'
    if (!board.comparable)
      return 'Es fehlen vergleichbare Prüfungen. Die geplante Anzahl bleibt sichtbar. Offene Läufe, Fehler und Zeitlimits beeinflussen die Abdeckung.'
    const rows = board.rows
    if (rows[0].planned === 1)
      return 'Ein Versuch je Variante. Wiederhole die Aufgabe, bevor du den Ablauf änderst.'
    const top = Math.max(...rows.map((r) => r.accepted)),
      group = rows.filter((v) => v.accepted === top)
    if (!top)
      return 'Keine Variante hat die Aufgabe bestanden. Prüfe zuerst die fehlgeschlagenen Testfälle.'
    const names = group.map((r) => r.id).join(', ')
    let text =
      group.length === 1
        ? names + ' bestand diese Aufgabe am häufigsten.'
        : names + ' liegen bei den bestandenen Versuchen gleichauf.'
    if (group.length > 1 && group.every((r) => r.perSuccess != null)) {
      const low = Math.min(...group.map((r) => r.perSuccess)),
        best = group.filter((r) => r.perSuccess === low)
      if (best.length === 1)
        text += ' Von diesen Varianten hatte ' + best[0].id + ' die niedrigsten Arbeitskosten pro Erfolg.'
    }
    if (rows.some((r) => r.usd == null)) text += ' Ein vollständiger Kostenvergleich ist nicht möglich.'
    return text + ' Prüfe die Beobachtung an einer weiteren Aufgabe.'
  }

  function separation({ both, left, right, neither }) {
    const n = both + left + right + neither
    if (!n) return ''
    const note = n < 5 ? ' Wenige Paare, weitere Wiederholungen nötig.' : ''
    if (left + right)
      return 'Unterschiedliche Urteile in ' + (left + right) + ' von ' + n + ' ausgewerteten Paaren.' + note
    const reason =
      both === n
        ? 'alle bestanden. Schwierigeres Folgeproblem prüfen.'
        : neither === n
          ? 'alle gescheitert. Umgebung und Lösbarkeit prüfen.'
          : 'gleiches Urteil für beide Varianten in jeder Runde.'
    return 'Keine Trennung bei der Akzeptanz · ' + reason + note
  }

  function decisions(board) {
    if (!board.pairs.length)
      return '<p class="lbNotice warn">Fehlende Evidenz für einen Paarvergleich. Dafür werden Plan und Versuche benötigt.</p>'
    const range = (ci, format) => (ci ? '[' + ci.map(format).join(' … ') + ']' : '–')
    return (
      '<h3>Entscheidungshilfe</h3>' +
      board.pairs
        .map(({ ids, n, planned, metrics: values, acceptance, reliability, efficiency }, index) => {
          const [a, b] = ids.map(esc),
            missing = []
          if (n < planned) missing.push(num(planned - n) + ' ungepaarte oder offene Runden')
          if (n < 5) missing.push('weniger als fünf Paare')
          const rows = [],
            outliers = [],
            advantages = []
          const decision = (label, id) => {
            if (id) advantages.push(label + ' für ' + esc(id))
          }
          decision('Höhere Erfolgsquote', acceptance.favors)
          const rate = (v) => percent(100 * v)
          for (const [title, rates] of [
            ['Erfolg', acceptance.rates],
            ['Störungsfrei', reliability],
          ]) {
            rows.push([
              title,
              n,
              ...rates.map((r) => fraction(r.passed, n) + '<small>' + range(r.interval, rate) + '</small>'),
              n ? signed((100 * (rates[1].passed - rates[0].passed)) / n, 'PP') : '–',
            ])
          }
          for (const [key, label] of Object.entries(metrics)) {
            const m = values[key],
              format = (v) => num(v, key === 'cost_usd' ? 4 : 2)
            if (m.n < n) missing.push(label + ' fehlen bei ' + num(n - m.n) + ' Paaren')
            if (!m.n) continue
            decision(
              {
                elapsed_s: 'Kürzere Zeit',
                cost_usd: 'Geringere Kosten',
                defects: 'Weniger Mängel',
                grade: 'Höhere Codewertung',
                tokens: 'Weniger Tokens',
              }[key],
              m.favors
            )
            const cell = (s) => format(s.mean) + '<small>' + range(s.interval, format) + '</small>'
            rows.push([
              label,
              m.n,
              ...m.stats.map((s, i) => {
                for (const v of s.outliers)
                  outliers.push(
                    esc(ids[i]) + ' · Runde ' + num(v.round) + ' · ' + label + ' ' + format(v.value)
                  )
                return cell(s) + '<small>σ ' + format(s.sd) + '</small>'
              }),
              cell(m.delta),
            ])
          }
          const lead = advantages.length ? advantages.join(' · ') : 'Kein belastbarer Unterschied'
          const trade = []
          const { both, left, right, neither } = acceptance.outcomes
          if (n)
            trade.push(
              'Bestanden · beide ' +
                num(both) +
                ' · nur ' +
                a +
                ' ' +
                num(left) +
                ' · nur ' +
                b +
                ' ' +
                num(right) +
                ' · keine Variante ' +
                num(neither) +
                '.'
            )
          if (n)
            trade.push(
              'Störungsfreie Paare · ' + (separation(acceptance.undisrupted) || 'Keine auswertbaren Paare.')
            )
          const diff = acceptance.rates[1].passed - acceptance.rates[0].passed
          if (diff)
            trade.push(
              b +
                ' bestand ' +
                num(Math.abs(diff)) +
                ' von ' +
                num(n) +
                ' Runden ' +
                (diff > 0 ? 'mehr' : 'weniger') +
                ' als ' +
                a +
                '.'
            )
          for (const [key, unit] of [
            ['elapsed_s', 's'],
            ['cost_usd', 'USD'],
          ]) {
            const { delta, n: count } = values[key]
            if (delta.mean && count === n)
              trade.push(
                b +
                  ' benötigte im Mittel ' +
                  num(Math.abs(delta.mean), key === 'cost_usd' ? 4 : 2) +
                  ' ' +
                  unit +
                  (delta.mean > 0 ? ' mehr' : ' weniger') +
                  ' als ' +
                  a +
                  '.'
              )
          }
          return (
            '<details ' +
            (index === 0 ? 'open' : '') +
            '><summary>' +
            a +
            ' ↔ ' +
            b +
            ' · ' +
            fraction(n, planned) +
            ' Paare · ' +
            lead +
            '</summary>' +
            (trade.length ? '<p>' + trade.join(' ') + '</p>' : '') +
            (missing.length
              ? '<p class="lbNotice warn">Fehlende Evidenz · ' + missing.join(' · ') + '</p>'
              : '') +
            table(['Messwert', 'Paare', a, b, b + ' − ' + a], rows) +
            '<p class="small">95-%-Intervalle in Klammern · Quoten nach Wilson, sonst Mittelwerte und gepaarte Differenzen mit t-Intervall. Störungsfrei bedeutet, dass alle Versuche der Runde ohne Abbruch, Fehler oder Zeitüberschreitung endeten. Ein abgelehntes Ergebnis zählt als ausgewertet. σ zeigt die Streuung. PP = Prozentpunkte.</p>' +
            table(
              ['Je Erfolg', 'Sekunden', 'Tokens', 'USD'],
              efficiency.map((e, i) => [
                badge(ids[i]),
                seconds(e.elapsed_s),
                num(e.tokens, 1),
                money(e.cost_usd),
              ])
            ) +
            '<p class="small">Ausreißer nach IQR · ' +
            (outliers.join(' / ') || 'keine markiert') +
            '</p></details>'
          )
        })
        .join('') +
      '<p class="small">Hinweise je Ziel gelten nur für diese Aufgabe ab fünf vollständigen, störungsfreien lokalen Paaren. Unsichere Ziele bleiben offen. Kleine Stichproben, mehrere Vergleiche und unterschiedliche Tokenizer schränken die Aussage ein. An einer neuen Aufgabe gegenprüfen.</p>'
    )
  }

  function ranking(board, prior, previous, synthetic, aggregate) {
    const { rows, comparable, incompatible } = board
    const ready = comparable && !synthetic
    const sorted = ready ? [...rows].sort((a, b) => ratio(b) - ratio(a)) : rows
    const explained = advice(board, synthetic, aggregate)
    if (incompatible) return '<p class="lbNotice warn">' + esc(explained) + '</p>'
    const delta = compareBoards(board, prior)
    const scored = rows.some((r) => r.graded)
    const headers = ['Variante', 'Bestanden', 'Geprüft', 'Mängel', 'Zeit · Median', 'USD / Erfolg']
    if (scored) headers.push('Code / 100')
    if (delta) headers.push('Δ Erfolg')
    let out = table(
      headers,
      sorted.map((v) => {
        const change = delta?.find((d) => d.id === v.id)
        const cells = [
          identity(v),
          '<div class="lbRatio"><strong>' +
            percent(ratio(v)) +
            '</strong><span>' +
            fraction(v.accepted, v.planned) +
            '</span></div>' +
            '<progress max="' +
            v.planned +
            '" value="' +
            v.accepted +
            '" aria-label="Bestanden"></progress>',
          fraction(v.completed, v.planned) +
            (v.problems ? '<small>' + num(v.problems) + ' Störungen</small>' : ''),
          num(v.defects),
          seconds(v.median) +
            (v.min == null || v.planned === 1
              ? ''
              : '<small>' + seconds(v.min) + ' – ' + seconds(v.max) + '</small>'),
          money(v.perSuccess),
        ]
        if (scored) cells.push(num(v.grade, 1))
        if (change)
          cells.push(
            '<b class="' +
              (change.points < 0 ? 'lbDown' : change.points > 0 ? 'lbUp' : '') +
              '">' +
              signed(change.points, 'PP') +
              '</b>'
          )
        return cells
      })
    )
    out +=
      '<p class="lbNotice' +
      (!comparable && !synthetic ? ' warn' : '') +
      '">' +
      icon('info') +
      '<span>' +
      esc(explained) +
      '</span></p>'
    out += decisions(board)
    if (previous) {
      out += '<h3>Veränderung seit ' + esc(date(previous.created)) + '</h3>'
      if (delta) {
        const regressions = delta.filter((d) => d.points < 0).map((d) => d.id)
        out +=
          '<p class="small">' +
          (regressions.length
            ? 'Rückgang der Erfolgsquote bei ' + esc(regressions.join(', ')) + '. '
            : '') +
          'Aktuell minus vorherige Serie. PP = Prozentpunkte. Änderungen zeigen Beobachtungen, keine gesicherte Ursache.</p>'
        out += table(
          ['Variante', 'Erfolgsquote', 'Mängel', 'Zeit · Median'],
          delta.map((d) => [
            badge(d.id),
            signed(d.points, 'PP'),
            signed(d.defects, ''),
            signed(d.seconds, 's'),
          ])
        )
      } else
        out +=
          '<p class="small">Keine Differenz berechnet. Ergebnisse fehlen oder Messbedingungen haben sich geändert.</p>'
    }
    out +=
      '<details><summary>Aufwand und Verbrauch</summary>' +
      table(
        ['Variante', 'Arbeitskosten', 'Prüfkosten', 'Arbeitstokens'],
        rows.map((v) => [badge(v.id), money(v.usd), money(v.judgeUsd), num(v.tokens)])
      ) +
      '</details>'
    if (rows.some((v) => v.renderNs != null)) {
      const unit = (n, u) => (n == null ? '–' : num(n) + ' ' + u)
      const ms = (ns) => (ns == null ? '–' : num(ns / 1e6, 2) + ' ms')
      const metal = rows.some((v) => v.gpuNs != null)
      out +=
        '<details><summary>' +
        (metal ? 'Metal' : 'Native Leistung') +
        ' · Mediane</summary>' +
        table(
          metal
            ? ['Variante', 'Renderzeit', 'GPU-Zeit', 'Metal-Puffer']
            : ['Variante', 'Renderzeit', 'CPU-Zeit', 'Binary', 'Spitzen-RSS'],
          rows.map((v) => [
            badge(v.id),
            ms(v.renderNs),
            ...(metal
              ? [ms(v.gpuNs), unit(v.bufferBytes, 'B')]
              : [unit(v.cpuUs, 'µs'), unit(v.binaryBytes, 'B'), unit(v.peakKiB, 'KiB')]),
          ])
        ) +
        '</details>'
    }
    out +=
      '<p class="small">Bestanden und geprüft beziehen sich auf alle geplanten Läufe. Zeit mit Minimum und Maximum. ' +
      '– = unbekannt oder nicht anwendbar. Tokenzahlen sind modellabhängig.' +
      (board.reviewDrift
        ? ' Codevergleich entfällt wegen unterschiedlicher Prüfmodelle oder Richtlinien.'
        : scored
          ? ' Codepunkte sind getrennte AI-Einschätzungen.'
          : '') +
      '</p>'
    return out
  }

  function overview(boards) {
    const rows = boards[0].rows,
      totals = seriesTotals(boards)
    let out = '<h3>Gesamte Serie</h3>'
    if (totals) {
      out +=
        table(
          [
            'Variante',
            'Bestanden',
            'Nicht bestanden',
            'Störungen',
            'Arbeitszeit',
            'Arbeit · USD',
            'Prüfung · USD',
          ],
          totals.map((v) => [
            identity(v),
            fraction(v.accepted, v.planned),
            num(v.rejected),
            num(v.problems),
            seconds(v.workSeconds),
            money(v.usd),
            money(v.judgeUsd),
          ])
        ) +
        '<p class="small">Bestanden / geplant über alle Aufgaben. Störungen zählen Fehler, Abbrüche und Zeitlimits. ' +
        'Offene Läufe zählen nur zur Planung. – = Summe unvollständig oder unbekannt.</p>'
    } else {
      out +=
        '<p class="lbNotice warn">Abweichende Bedingungen oder Modellkonflikt. Gesamtsummen entfallen.</p>'
    }
    return (
      out +
      '<h3>Aufgaben</h3><p class="small">Bestanden / geplant je Aufgabe. Wähle eine Aufgabe für Rangfolge und Messwerte.</p>' +
      table(
        ['Aufgabe', ...rows.map((v) => badge(v.id) + ' ' + esc(v.model) + ' · ' + esc(effortName(v)))],
        boards.map((board, i) => [
          '<button class="plain" data-task="' + i + '">' + esc(board.name) + icon('arrow') + '</button>',
          ...board.rows.map((v) =>
            board.incompatible
              ? '–'
              : '<span class="' +
                (board.comparable && v.accepted === v.planned ? 'lbUp' : '') +
                '">' +
                fraction(v.accepted, v.planned) +
                '</span>' +
                (board.comparable ? '' : '<small>' + fraction(v.completed, v.planned) + ' geprüft</small>')
          ),
        ])
      ) +
      (totals ? '' : '<div class="lbLegend">' + rows.map(identity).join('') + '</div>')
    )
  }

  function historyOptions(series, studies) {
    const used = new Set(series.flatMap((s) => s.queue.map((j) => j.id)))
    const singles = studies.filter((s) => !soloRun(s.report) && !used.has(s.report.study_id))
    return [
      { label: 'Serien', entries: series },
      { label: 'Einzelstudien', entries: singles.filter((i) => i.report.origin !== 'synthetic') },
      { label: 'Beispiele', entries: singles.filter((i) => i.report.origin === 'synthetic') },
    ]
  }

  async function openLeaderboard(id = null, initialTask = null) {
    showModal('Leaderboard', '<div id="lb"><p>Lade lokale Ergebnisse …</p></div>')
    const host = $('#lb')
    try {
      const [{ series }, studies] = await Promise.all([api('live/series-history', {}), api('studies')])
      await window.PLShell?.identify(studies)
      if (!host.isConnected || !$('#modal').open) return
      const index = new Map(studies.filter((i) => i.source === 'live').map((i) => [i.report.study_id, i]))
      const groups = historyOptions(series, studies)
      if (!groups.some((g) => g.entries.length)) {
        host.textContent = 'Noch keine Vergleiche. Sololäufe findest du im Ergebnisverlauf.'
        return
      }
      host.innerHTML =
        '<div class="row lbActions"><div class="switch" id="lbTabs"></div><span class="spacer"></span>' +
        '<button class="plain" id="lbReload">Aktualisieren</button><button id="lbExport">' +
        icon('download') +
        'JSON</button></div>' +
        '<div class="lbFilters"><label>Historie<select id="lbHistory"></select></label>' +
        '<label>Aufgabe<select id="lbTask"></select></label></div>' +
        '<div id="lbInfo"></div><div id="lbResults"></div>'
      const history = $('#lbHistory'),
        task = $('#lbTask'),
        info = $('#lbInfo'),
        results = $('#lbResults')
      let active = 0,
        choice
      function loadGroup(i) {
        active = i
        const group = groups[i]
        for (const [j, button] of [...$('#lbTabs').children].entries())
          button.setAttribute('aria-pressed', j === i)
        history.replaceChildren()
        for (const [n, entry] of group.entries.entries()) {
          const title =
            i === 0
              ? [entry.name, date(entry.created), states[entry.state], entry.id.slice(-6)]
              : [
                  entry.report.task_id,
                  entry.source === 'demo'
                    ? 'Beispiel'
                    : entry.source === 'simulation'
                      ? 'Simulation'
                      : entry.source,
                  entry.report.study_id.slice(-8),
                ]
          history.add(new Option(title.join(' · '), n))
        }
        history.selectedIndex = Math.max(
          0,
          group.entries.findIndex((entry) => (entry.id ?? entry.report?.study_id) === id)
        )
        changeHistory()
      }
      function changeHistory() {
        choice = groups[active].entries[history.selectedIndex]
        const isSeries = active === 0
        task.closest('label').hidden = !isSeries
        task.replaceChildren()
        const boards = isSeries
          ? choice.tasks.map((_, i) => taskBoard(choice, i, index))
          : [singleBoard(choice)]
        const previous = isSeries ? previousSeries(series, choice) : null
        const resume =
          isSeries &&
          !choice.night &&
          !choice.budget_blocked &&
          choice.remaining > 0 &&
          ['paused', 'interrupted', 'cancelled', 'failed'].includes(choice.state)
        if (boards.length > 1) task.add(new Option('Alle Aufgaben', '-1'))
        boards.forEach((b, i) => task.add(new Option(b.name, i)))
        info.innerHTML =
          '<div class="row lbActions"><strong>' +
          esc(isSeries ? choice.name : choice.report.task_id) +
          '</strong>' +
          '<span class="badge' +
          (active === 2 ? ' demo' : '') +
          '">' +
          esc(
            isSeries
              ? states[choice.state]
              : active === 2
                ? 'Synthetisch'
                : choice.report.complete
                  ? 'Abgeschlossen'
                  : 'Offen'
          ) +
          '</span>' +
          '<span class="spacer"></span>' +
          (isSeries
            ? '<button id="lbRepeat">Erneut einrichten</button>' +
              (resume ? '<button class="primary" id="lbResume">Fortsetzen</button>' : '')
            : '<button id="lbDetail">Bericht öffnen</button>') +
          '</div>'
        if (isSeries) {
          if (choice.budget_blocked)
            info.insertAdjacentHTML(
              'beforeend',
              '<p class="lbNotice warn">Kosten unbekannt oder Budget überschritten. Diese Serie lässt sich nicht fortsetzen.</p>'
            )
          $('#lbRepeat').onclick = () => {
            $('#modal').close()
            openSeries(choice.id)
          }
          if (resume)
            $('#lbResume').onclick = () => {
              $('#modal').close()
              openSeries(choice.id, true)
            }
        } else
          $('#lbDetail').onclick = () => {
            $('#modal').close()
            items = studies
            choose(choice)
          }
        function draw() {
          const selected = Number(task.value)
          const board = boards[selected]
          const prior = board && previous ? taskBoard(previous, selected, index) : null
          if (board) {
            results.innerHTML = ranking(board, prior, previous, active === 2, !isSeries && !choice.plan)
            if (isSeries) {
              results.insertAdjacentHTML(
                'beforeend',
                '<h3>Einzelberichte</h3><div class="lbRounds">' +
                  board.studies
                    .map(
                      (s, i) =>
                        '<button data-job="' +
                        i +
                        '" ' +
                        (s.available ? '' : 'disabled') +
                        '>Runde ' +
                        num(s.round) +
                        ' · ' +
                        esc(states[s.state] ?? 'Offen') +
                        '</button>'
                    )
                    .join('') +
                  '</div>'
              )
              for (const button of results.querySelectorAll('[data-job]'))
                button.onclick = () => {
                  $('#modal').close()
                  items = studies
                  choose(index.get(board.studies[+button.dataset.job].id))
                }
            }
          } else {
            results.innerHTML = overview(boards)
            for (const button of results.querySelectorAll('[data-task]'))
              button.onclick = () => {
                task.value = button.dataset.task
                draw()
              }
          }
          $('#lbExport').onclick = () =>
            downloadJson(
              {
                schema_version: 1,
                kind: 'leaderboard',
                origin: isSeries ? 'local' : choice.report.origin,
                id: isSeries ? choice.id : choice.report.study_id,
                boards: (board ? [board] : boards).map(({ key, ...rest }) => rest),
                totals: board ? null : seriesTotals(boards),
                previous: previous?.id ?? null,
                delta: board ? compareBoards(board, prior) : null,
              },
              'paarlauf-leaderboard.json'
            )
        }
        task.onchange = draw
        draw()
      }
      for (const [i, group] of groups.entries()) {
        const button = document.createElement('button')
        button.textContent = group.label + ' · ' + num(group.entries.length)
        button.disabled = !group.entries.length
        button.onclick = () => loadGroup(i)
        $('#lbTabs').append(button)
      }
      history.onchange = changeHistory
      $('#lbReload').onclick = () => openLeaderboard(choice.id ?? choice.report.study_id)
      const preferred = groups.findIndex((group) =>
        group.entries.some((e) => (e.id ?? e.report.study_id) === id)
      )
      loadGroup(preferred < 0 ? groups.findIndex((g) => g.entries.length) : preferred)
      if (active === 0 && initialTask != null) {
        task.value = String(initialTask)
        task.onchange()
      }
    } catch (e) {
      if (host.isConnected) host.textContent = e.message
    }
  }
  window.PLStatistics = { singleBoard, decisions, taskBoard, overview }
  window.openLeaderboard = openLeaderboard
  $('#leaderboard').onclick = () => openLeaderboard()
})()
