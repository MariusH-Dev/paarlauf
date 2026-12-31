'use strict'

function seriesVariant(v) {
  return [providerName(v.cli), v.model, v.effort !== 'server-default' && v.effort, workflows[v.workflow]]
    .filter(Boolean)
    .join(' · ')
}

async function openSeries(id = null, resume = false, seedTasks = []) {
  const shell = window.PLShell
  const notice = shell ? '#plDraftError' : '#notice'
  if (!shell)
    showModal(
      resume ? 'Serie fortsetzen' : 'Neue Benchmark-Serie',
      '<div class="series"><p>Aufgaben laden …</p></div>'
    )
  const host = shell ? shell.draft() : $('.series')
  if (!host) return
  const visible = () => host.isConnected && (shell ? shell.route() === 'draft' : $('#modal').open)
  const top = () => (shell ? window.scrollTo(0, 0) : $('#modal').scrollTo(0, 0))
  const goal = shell?.goal() ?? 4
  let revision = 0
  host.closest('.plPage,dialog').addEventListener(shell ? 'pl-leave' : 'close', function leave() {
    if (!host.isConnected) {
      this.removeEventListener(shell ? 'pl-leave' : 'close', leave)
      return
    }
    revision++
    if (host.querySelector('#seriesConsent')) {
      if (!shell) host.replaceChildren()
      else if (!resume) renderDraft()
      else
        host.innerHTML = '<p>Die Vorschau ist nicht mehr gültig. Öffne den Lauf für eine neue Freigabe.</p>'
    }
  })
  if (shell)
    host.closest('.plPage').addEventListener('pl-restore', function restore(event) {
      if (!host.isConnected) {
        this.removeEventListener('pl-restore', restore)
        return
      }
      if (host.querySelector('#seriesConsent')) {
        revision++
        if (!resume) renderDraft()
        else host.innerHTML = '<p>Erstelle eine neue Vorschau im Lauf.</p>'
      }
      if (!event.detail && host.querySelector('#sSetup:not([hidden])') && !existingSetup)
        $('#sBack').click()
    })
  const existingSetup = !!id || seedTasks.length > 0
  let renderDraft
  const go = async (action) => {
    error(notice, '')
    try {
      await action()
    } catch (e) {
      if (host.isConnected) error(notice, e.message)
    }
  }
  function progress(active) {
    const labels = ['Aufgaben', 'Varianten &amp; Limits', 'Freigabe']
    return (
      '<div class="seriesSteps">' +
      labels
        .map((label, i) => '<span' + (active === i ? ' aria-current="step"' : '') + '>' + label + '</span>')
        .join('') +
      '</div>'
    )
  }
  async function preview(result, back) {
    const c = result.config
    const tasks = [...new Set(result.queue.map((r) => r.task))]
    const timeLimit =
      c.wall_s == null ? 'Kein Zeitlimit' : 'bis ' + num(Math.ceil((c.wall_s * result.runs) / 60)) + ' min'
    host.innerHTML =
      progress(2) +
      '<h2>Prüfen und starten</h2><p class="small">Lokale Vorschau · Noch keine Modellanfrage. Einmalig gültig für höchstens zehn Minuten.</p><div class="row seriesHeading"><h3>' +
      esc(c.name) +
      '</h3><span class="spacer"></span><span class="badge">Vorschau</span></div>' +
      '<div class="seriesStats"><div>Durchläufe<b>' +
      num(result.runs) +
      '</b></div><div>Max. Modellaufrufe<b>' +
      num(result.max_calls) +
      '</b></div><div>Agentenzeit gesamt<b>' +
      timeLimit +
      '</b></div><div>Claude inkl. Review<b>' +
      (!c.contenders.some((v) => v.cli === 'claude-code') &&
      !tasks.some((i) => c.tasks[i].code_review?.provider === 'claude-code')
        ? '–'
        : result.claude_usd == null
          ? 'Ohne Limit'
          : 'bis ' + money(result.claude_usd)) +
      '</b></div></div>' +
      '<p class="small">Davon bis zu ' +
      num(result.review_calls) +
      ' externe Bewertungen. Zusätzlich fallen Docker-Prüfzeit und ggf. Bewertungszeit an. ' +
      (result.unpriced
        ? 'Für Anbieter außer Claude sind USD-Kosten unbekannt und unbeschränkt. '
        : 'Claude meldet geschätzte Kosten zum API-Tarif. ') +
      'Tokenlimits werden nach jeder Antwort geprüft. Ein einzelner Aufruf kann das Limit überschreiten.</p>' +
      '<h3>Empfänger und Einstellungen</h3>' +
      c.contenders
        .map(
          (v, i) =>
            '<div class="seriesLine">' + tag(i % 2, 'ABCDEFGH'[i]) + esc(seriesVariant(v)) + '</div>'
        )
        .join('') +
      '<p class="small">Je Variante und Aufgabe · ' +
      (c.wall_s == null ? 'kein Zeitlimit' : seconds(c.wall_s)) +
      ' · ' +
      (c.tokens == null ? 'kein Tokenlimit' : num(c.tokens) + ' Tokens') +
      (c.contenders.some((v) => v.cli === 'claude-code')
        ? ' · Claude ' + (c.usd == null ? 'ohne USD-Limit' : money(c.usd))
        : '') +
      '</p>' +
      '<h3>Aufgaben und Freigabe</h3><p class="small">Prüfe den Startcode und die Aufgabe vor dem Versand. Die Testdaten bleiben beim lokalen Prüfer. Eine aktivierte Codebewertung sendet die fertige Lösung, Aufgabe und Regeln an das angegebene Prüfmodell.</p>' +
      tasks
        .map((i) => {
          const t = c.tasks[i],
            review = t.code_review
          return (
            '<details><summary>' +
            esc(t.name) +
            ' · ' +
            result.queue.filter((q) => q.task === i).length +
            '×' +
            (review
              ? ' · Bewertung durch ' + esc(providerName(review.provider) + ' / ' + review.model)
              : '') +
            '</summary><p>' +
            esc(t.task) +
            '</p><pre>' +
            esc(t.source) +
            '</pre><p>Lokale Prüfung · ' +
            JSON.parse(t.checks).length +
            ' Fälle. Verdeckte Antworten bleiben lokal.</p>' +
            '<p class="small">Umgebung · ' +
            esc(result.conditions[i].environment) +
            ' · Prüfregeln · ' +
            esc(result.conditions[i].rubric) +
            ' · Prüfsatz · ' +
            esc(result.conditions[i].hidden_checks) +
            '</p>' +
            (review ? '<pre>' + esc(review.guidelines.join('\n')) + '</pre>' : '') +
            '</details>'
          )
        })
        .join('') +
      '<details><summary>Reihenfolge · Seed ' +
      num(c.seed) +
      '</summary>' +
      result.queue
        .map(
          (r) =>
            '<div>Runde ' +
            num(r.round) +
            ' · ' +
            esc(c.tasks[r.task].name) +
            ' · ' +
            esc(r.order.join(' → ')) +
            '</div>'
        )
        .join('') +
      '</details>' +
      '<p class="small">Aufgaben, Code und Einstellungen werden lokal im Klartext gespeichert. Schließen des Tabs stoppt die Serie nicht. Modelle können Kosten verursachen.</p>' +
      '<div id="seriesDiagnostics"></div>' +
      '<label class="confirm"><input type="checkbox" id="seriesConsent"> Ich gebe diese Aufgaben für die angezeigten Anbieter und Prüfmodelle frei.</label>' +
      '<div class="seriesFoot"><button id="sBack">Zurück</button><button class="primary" id="sStart" disabled>' +
      (resume ? 'Serie fortsetzen' : 'Serie starten') +
      '</button></div>'
    top()
    $('#sBack').onclick = back
    const diagnostics = analyzerChoice(
      $('#seriesDiagnostics'),
      result.analyzer,
      c.contenders.some((v) => v.cli === 'claude-code') ||
        tasks.some((i) => c.tasks[i].code_review?.provider === 'claude-code')
    )
    const start = $('#sStart')
    const consent = $('#seriesConsent')
    const stamp = revision,
      fresh = previewGuard()
    let sent = false
    consent.onchange = () => (start.disabled = sent || !consent.checked)
    start.onclick = () =>
      go(async () => {
        if (sent || !consent.checked || !visible() || stamp !== revision || !start.isConnected) return
        if (!fresh()) {
          start.disabled = consent.disabled = true
          consent.checked = false
          $('#seriesDiagnostics').replaceChildren()
          throw Error('Vorschau abgelaufen. Über Zurück erneut prüfen.')
        }
        sent = true
        start.disabled = consent.disabled = true
        $('#sBack').disabled = true
        let job
        try {
          job = await api('live/series-start', { id: result.id, confirm: true, ...diagnostics() })
        } catch (err) {
          if (host.isConnected) $('#sBack').disabled = false
          throw Error(
            'Start nicht bestätigt. Prüfe den Laufstatus und erstelle bei Bedarf eine neue Vorschau.'
          )
        }
        const active = visible()
        if (host.isConnected && shell) shell.finished()
        else if (active) $('#modal').close()
        dismissed = null
        displayJob(job, active)
        pollLive()
      })
  }
  await go(async () => {
    if (resume) {
      const stamp = revision
      const result = await api('live/series-resume', { id })
      if (stamp !== revision || !visible()) {
        if (host.isConnected) host.textContent = 'Erstelle über „Läufe“ eine neue Vorschau.'
        return
      }
      await preview(result, () => {
        if (shell) {
          shell.finished()
          shell.go('runs')
        } else openLeaderboard(id)
      })
      return
    }
    const library = await api('live/library', {})
    const existing = id ? await api('live/series-config', { id }) : null
    if (!host.isConnected) return
    if (!library.enabled && !shell) {
      host.innerHTML =
        '<p>Starte die lokale Oberfläche mit <code>python3 -m paarlauf ui --library</code> für Live-Serien.</p>'
      return
    }
    const list = [
      ...library.saved
        .filter((s) => !s.program)
        .map((settings) => ({ settings, category: 'Eigene Vorlagen' })),
      ...library.builtins,
    ]
    const selection = new Set()
    for (const settings of existing?.tasks ?? seedTasks) {
      let entry = list.find((e) => JSON.stringify(e.settings) === JSON.stringify(settings))
      if (!entry) {
        entry = { settings, category: 'Aus der Serie' }
        list.unshift(entry)
      }
      selection.add(entry)
    }
    const defaults = existing ? null : await api('setup/defaults', {})
    if (!host.isConnected) return
    const c = existing ?? {
      name: 'Modellvergleich',
      repeats: 1,
      seed: 42,
      wall_s: 300,
      tokens: 100000,
      usd: 2,
      total_usd: null,
      contenders: defaults?.contenders ?? [
        { cli: 'claude-code', model: 'sonnet', effort: 'medium', workflow: 'direct' },
        { cli: 'codex', model: 'gpt-6-sol', effort: 'medium', workflow: 'direct' },
      ],
    }
    if (!existing && !defaults?.contenders && goal < 4) {
      const a = c.contenders[0]
      c.contenders[1] = {
        ...a,
        ...[{ effort: 'high' }, { model: '' }, { cli: 'codex', model: '' }, { workflow: 'self-check' }][
          goal
        ],
      }
    }
    let contender = 1
    function render(configure = false) {
      host.innerHTML =
        progress(0) +
        (library.enabled
          ? ''
          : '<p class="plInsight">Entwurf ohne Versand. Für eine verbindliche Vorschau und den Start nutze python3 -m paarlauf ui --library.</p>') +
        '<div id="sTasks"><div class="seriesSearch"><input type="search" aria-label="Aufgabe suchen" placeholder="Aufgabe suchen …">' +
        '<select aria-label="Kategorie"><option value="">Alle Kategorien</option></select><button id="sAll">Alle sichtbaren</button><button id="sNone" class="plain">Auswahl löschen</button></div>' +
        '<div class="taskList"></div><p class="small">Passe Aufgaben in der Bibliothek an und speichere eine Kopie. Die Serie übernimmt Aufgabe, Startcode, Tests und ggf. die Codebewertung. Modelle und Limits wählst du im nächsten Schritt.</p></div>' +
        '<form id="sSetup" hidden><div class="row seriesHeading"><h3>Varianten</h3><span class="spacer"></span><button type="button" class="plain" id="sAdd">+ Variante hinzufügen</button></div>' +
        '<div class="plLine"><button type="button" id="sCopy">A übernehmen</button><select id="sContender" aria-label="Gegenvariante"></select><span id="sDifferences" role="status"></span></div>' +
        '<div id="sVariants"></div><p class="small">A ist die Referenz. Jede Variante erhält dieselben Aufgaben in einer frischen Sitzung. Die Reihenfolge wechselt anhand des Seeds.</p>' +
        '<div id="sChecks"></div><fieldset><legend>Prüfung und Grenzen</legend><label class="sName">Name<input name="seriesName" required maxlength="100"></label>' +
        field('repeats', 'Wiederholungen', 1, 100, true) +
        field('seed', 'Seed', 0, 4294967295, true) +
        field('wall_s', 'Sekunden je Lauf · optional', 1, 300) +
        field('tokens', 'Tokens je Lauf', 1) +
        field('usd', 'USD je Claude-Lauf', 0.01) +
        field('total_usd', 'Gesamtbudget in USD', 0.01) +
        '</fieldset><p class="small" id="sBudgetInfo"></p></form>' +
        '<div class="seriesFoot"><button id="sBack" hidden>Zurück</button><span id="sCount" role="status"></span><button id="sNext" class="primary">Varianten wählen</button></div>'
      function field(key, title, min, max, required = false) {
        return (
          '<label>' +
          title +
          '<input type="number" name="' +
          key +
          '" min="' +
          min +
          '" ' +
          (min < 1 ? 'step="any"' : 'step="1"') +
          (max == null ? '' : ' max="' + max + '"') +
          (required ? ' required' : ' placeholder="Ohne Limit"') +
          ' value="' +
          esc(c[key] ?? '') +
          '"></label>'
        )
      }
      const tasks = $('#sTasks'),
        form = $('#sSetup'),
        f = form.elements,
        steps = $$('.seriesSteps span')
      const search = $('.seriesSearch input'),
        filter = $('.seriesSearch select'),
        next = $('#sNext')
      f.seriesName.value = c.name
      for (const category of new Set(list.map((e) => e.category)))
        filter.add(new Option(category, category))
      const visible = () =>
        list.filter(
          (e) =>
            (!filter.value || e.category === filter.value) &&
            [e.settings.name, e.category, e.summary]
              .join(' ')
              .toLowerCase()
              .includes(search.value.trim().toLowerCase())
        )
      function update() {
        const count = selection.size * c.contenders.length * Number(f.repeats.value)
        const repeats = +f.repeats.value
        const reviewCount = [...selection].filter((e) => e.settings.code_review).length
        const calls =
          repeats *
          (selection.size * c.contenders.reduce((n, v) => n + (v.workflow === 'test-review' ? 3 : 1), 0) +
            reviewCount * c.contenders.length)
        $('#sCount').textContent =
          c.contenders.length +
          ' Varianten × ' +
          selection.size +
          ' Aufgaben × ' +
          num(repeats) +
          ' Runden = ' +
          num(count) +
          ' Slots · maximal ' +
          num(calls) +
          ' Modellaufrufe'
        const changes = c.contenders.map((v) => shell?.variantChanges(c.contenders[0], v) ?? [])
        const names = { model: 'Modell', cli: 'Anbieter', effort: 'Effort', workflow: 'Workflow' }
        $('#sDifferences').textContent = changes
          .slice(1)
          .map(
            (diff, i) =>
              'BCDEFGH'[i] +
              ' · ' +
              (diff.length > 1 ? 'Mehrere Unterschiede · ' : '') +
              (diff.map((k) => names[k]).join(', ') || 'identisch mit A')
          )
          .join(' / ')
        $$('#sVariants .seriesVariant').forEach((row, i) => {
          const controls = row.querySelectorAll('select')
          const fields = ['cli', 'model', 'effort', 'workflow']
          fields.forEach((key, j) => controls[j].classList.toggle('sChanged', changes[i].includes(key)))
          row.querySelector('input').classList.toggle('sChanged', changes[i].includes('model'))
        })
        $('#sAdd').disabled = c.contenders.length >= 8
        next.disabled = !selection.size || (!form.hidden && !library.enabled)
        const hasClaude = c.contenders.some((v) => v.cli === 'claude-code')
        const priced =
          c.contenders.every((v) => v.cli === 'claude-code') &&
          [...selection].every(
            (e) => !e.settings.code_review || e.settings.code_review.provider === 'claude-code'
          )
        f.usd.disabled = !hasClaude
        f.total_usd.disabled = !priced
        $('#sBudgetInfo').textContent =
          'Für Zeit, Tokens und Kosten gilt nur dann ein Limit, wenn du einen Wert einträgst. ' +
          (priced
            ? 'Mit Gesamtbudget muss die Summe aller Claude-Limits einschließlich Bewertungen ins Budget passen.'
            : 'Ein Gesamtbudget ist nur mit durchgehend bepreisten Claude-Aufrufen möglich.')
      }
      function drawTasks() {
        const results = visible()
        $('.taskList').innerHTML =
          results
            .map((e, i) => {
              const s = e.settings
              return (
                '<label><input type="checkbox" data-choice="' +
                i +
                '" ' +
                (selection.has(e) ? 'checked' : '') +
                '><span><b>' +
                esc(s.name) +
                '</b><small>' +
                esc(e.category) +
                ' · ' +
                (s.ram_kib ? s.ram_kib + ' KiB' : JSON.parse(s.checks).length + ' Tests') +
                (s.code_review ? ' · Codebewertung' : '') +
                '</small></span></label>'
              )
            })
            .join('') || '<p>Keine passende Aufgabe.</p>'
        for (const box of $$('.taskList input'))
          box.onchange = () => {
            const entry = results[+box.dataset.choice]
            if (box.checked) selection.add(entry)
            else selection.delete(entry)
            update()
          }
        update()
      }
      $('#sAll').onclick = () => {
        for (const entry of visible()) {
          if (selection.size >= 64) {
            error(notice, 'Höchstens 64 Aufgaben pro Serie.')
            break
          }
          selection.add(entry)
        }
        drawTasks()
      }
      $('#sNone').onclick = () => {
        selection.clear()
        drawTasks()
      }
      filter.onchange = search.oninput = drawTasks
      function drawVariants() {
        const choices = (values, value, name) =>
          '<select aria-label="' +
          name +
          '">' +
          values
            .map(
              ([k, t]) =>
                '<option value="' +
                esc(k) +
                '" ' +
                (k === value ? 'selected' : '') +
                '>' +
                esc(t) +
                '</option>'
            )
            .join('') +
          '</select>'
        const providers = ['claude-code', 'codex', 'pi', 'lmstudio', 'ollama']
        const rows = $('#sVariants')
        rows.replaceChildren()
        contender = Math.min(contender, c.contenders.length - 1)
        const target = $('#sContender')
        target.replaceChildren(
          ...c.contenders
            .slice(1)
            .map((_, i) => new Option('Variante ' + 'BCDEFGH'[i], i + 1, false, i + 1 === contender))
        )
        target.onchange = () => {
          contender = +target.value
          drawVariants()
        }
        $('#sCopy').onclick = () => {
          c.contenders[contender] = { ...c.contenders[0] }
          drawVariants()
        }
        c.contenders.forEach((v, i) => {
          const row = document.createElement('div'),
            fixed = isLocal(v.cli) || v.cli === 'pi'
          row.className = 'seriesVariant' + (i !== 0 && i !== contender ? ' sOther' : '')
          const levels = fixed
            ? ['server-default']
            : ['low', 'medium', 'high', 'xhigh', ...(v.cli === 'claude-code' ? ['max'] : [])]
          const flows = Object.entries(workflows).filter(
            ([k]) => k !== 'test-review' || ![...selection].some((e) => e.settings.ram_kib)
          )
          row.innerHTML =
            tag(i % 2, 'ABCDEFGH'[i]) +
            choices(
              providers.map((p) => [p, providerName(p)]),
              v.cli,
              'Anbieter'
            ) +
            '<div><select aria-label="Modell"></select><input required aria-label="Modell-ID" placeholder="' +
            (v.cli === 'pi' ? 'Anbieter/Modell' : 'Modell-ID') +
            '"></div>' +
            choices(
              levels.map((k) => [k, k === 'server-default' ? 'Standard' : k]),
              v.effort,
              'Effort'
            ) +
            choices(flows, v.workflow, 'Workflow') +
            '<button type="button" class="plain" aria-label="Variante entfernen" ' +
            (c.contenders.length === 2 || (shell && i === 0) ? 'disabled' : '') +
            '>' +
            icon('close') +
            '</button>'
          rows.append(row)
          const [provider, options, effort, flow] = row.querySelectorAll('select')
          if (shell)
            for (const control of [provider, options, effort, flow]) {
              const label = document.createElement('label')
              label.textContent = control.getAttribute('aria-label')
              const target = control === options ? control.parentElement : control
              target.before(label)
              label.append(target)
            }
          effort.disabled = fixed
          if (!flows.some(([k]) => v.workflow === k)) {
            flow.add(new Option('Test-Review nicht verfügbar', v.workflow, false, true))
            flow.setCustomValidity(
              'Diese Aufgabe unterstützt kein Test-Review. Wähle eine andere Arbeitsweise.'
            )
          }
          const model = row.querySelector('input')
          model.value = v.model
          let custom = false
          const select = () => {
            model.hidden = model.disabled = !!options.value
            v.model = options.value || model.value.trim()
            update()
          }
          const catalog = (ids) => {
            if (!row.isConnected) return
            options.hidden = v.cli === 'pi'
            options.replaceChildren(...ids.map((s) => new Option(s, s)), new Option('Eigene Modell-ID', ''))
            options.value = custom ? '' : ids.includes(v.model) ? v.model : ''
            model.value = v.model
            select()
          }
          options.onchange = () => {
            custom = !options.value
            select()
            if (custom) model.focus()
          }
          catalog(
            v.cli === 'claude-code'
              ? ['sonnet', 'opus', 'haiku', 'fable']
              : v.model && v.cli !== 'pi'
                ? [v.model]
                : []
          )
          if (isLocal(v.cli) || v.cli === 'codex')
            api('live/models', { provider: v.cli })
              .then(({ models }) => {
                catalog(models)
              })
              .catch(() => {
                model.placeholder = 'Modell-ID eingeben'
              })
          provider.onchange = () => {
            v.cli = provider.value
            v.model = ''
            v.effort = ['codex', 'claude-code'].includes(v.cli) ? 'medium' : 'server-default'
            drawVariants()
          }
          effort.onchange = () => {
            v.effort = effort.value
            update()
          }
          flow.onchange = () => {
            flow.setCustomValidity('')
            v.workflow = flow.value
            update()
          }
          model.oninput = () => {
            custom = true
            v.model = model.value.trim()
          }
          row.querySelector('button').onclick = () => {
            c.contenders.splice(i, 1)
            drawVariants()
          }
        })
        update()
      }
      $('#sAdd').onclick = () => {
        c.contenders.push({ ...c.contenders.at(-1), model: '' })
        contender = c.contenders.length - 1
        drawVariants()
        $('#sVariants .seriesVariant:last-child [aria-label="Modell"]').focus()
      }
      form.oninput = () => {
        revision++
        update()
      }
      form.onsubmit = (e) => {
        e.preventDefault()
        next.click()
      }
      function step(variants) {
        error(notice, '')
        tasks.hidden = variants
        form.hidden = !variants
        $('#sBack').hidden = !variants
        steps.forEach((el, i) => {
          if (i === Number(variants)) el.setAttribute('aria-current', 'step')
          else el.removeAttribute('aria-current')
        })
        next.textContent = variants ? 'Vorschau prüfen' : 'Varianten wählen'
        if (variants) {
          $('#sChecks').innerHTML = [...selection]
            .map(
              ({ settings: t }) =>
                '<details><summary>' +
                esc(t.name) +
                ' · Aufgabe und Prüfregeln</summary><p>' +
                esc(t.task) +
                '</p><pre>' +
                esc(t.source) +
                '</pre><p>Docker · Prüfer lokal · ' +
                (t.ram_kib
                  ? 'Limit ' + t.ram_kib + ' KiB'
                  : JSON.parse(t.checks).length + ' Funktionstests') +
                '</p><pre>' +
                esc(t.checks) +
                '</pre><p>' +
                (t.code_review
                  ? 'Zusätzliche Bewertung · ' +
                    esc(t.code_review.model) +
                    ' · ' +
                    esc(t.code_review.guidelines.join(' · '))
                  : 'Keine zusätzliche Modellbewertung') +
                '</p></details>'
            )
            .join('')
          drawVariants()
        } else drawTasks()
        top()
      }
      $('#sBack').onclick = () => {
        revision++
        step(false)
      }
      next.onclick = () =>
        go(async () => {
          if (selection.size > 64) throw Error('Höchstens 64 Aufgaben pro Serie.')
          if (!tasks.hidden) {
            shell?.stage(1)
            return step(true)
          }
          if (!library.enabled) return
          const invalid = c.contenders.findIndex(
            (v, i) =>
              !v.model ||
              !$('#sVariants').children[i].querySelector('[aria-label="Workflow"]').validity.valid
          )
          if (invalid > 0 && invalid !== contender) {
            contender = invalid
            drawVariants()
          }
          if (!form.reportValidity()) return
          c.tasks = [...selection].map((e) => e.settings)
          c.name = f.seriesName.value.trim()
          for (const k of ['repeats', 'seed']) c[k] = +f[k].value
          c.wall_s = f.wall_s.value === '' ? null : f.wall_s.valueAsNumber
          Object.assign(c, budgetLimits(f.usd.disabled ? '' : f.usd.value, f.tokens.value))
          c.total_usd = f.total_usd.disabled || !f.total_usd.value ? null : +f.total_usd.value
          if (c.repeats * selection.size > 500 || selection.size > 64)
            throw Error('Maximal 64 Aufgaben und 500 Aufgaben inklusive Wiederholungen.')
          if (
            new Set(
              c.contenders.map((v) => JSON.stringify([v.cli, v.model.toLowerCase(), v.effort, v.workflow]))
            ).size !== c.contenders.length
          )
            throw Error('Mindestens zwei Varianten sind identisch. Ändere Modell, Effort oder Workflow.')
          if (c.total_usd != null) {
            const grades = c.tasks.filter((t) => t.code_review).length
            const reserve = (c.usd * c.tasks.length + grades) * c.repeats * c.contenders.length
            if (!c.usd || reserve > c.total_usd + 1e-9)
              throw Error(
                'Lege eine Obergrenze je Lauf fest. Die geplanten Limits einschließlich Bewertungen müssen ins Gesamtbudget passen.'
              )
          }
          const stamp = ++revision
          next.disabled = form.inert = true
          try {
            const result = await api('live/series-preview', c)
            if (visible() && stamp === revision) {
              shell?.stage(2)
              await preview(result, () => render(true))
            }
          } finally {
            next.disabled = form.inert = false
          }
        })
      step(configure)
    }
    renderDraft = () => render(true)
    render(!!seedTasks.length || !!existing)
  })
}
$('#series').onclick = () => openSeries()
