'use strict'

;(() => {
  const providers = {
    'claude-code': 'Claude Code',
    codex: 'Codex',
    lmstudio: 'LM Studio',
    ollama: 'Ollama',
  }
  const toolNames = {
    list_dir: 'Verzeichnis',
    search: 'Suche',
    read_file: 'Lesen',
    write_file: 'Ändern',
    sql: 'SQLite',
    browser: 'Browser',
    mcp: 'MCP',
    checkpoint: 'Zwischenstand',
    create_file: 'Anlegen',
    delete_file: 'Löschen',
    run: 'Terminal',
    finish: 'Abgabe',
  }

  function callLimit(data) {
    return (
      data.pairs * data.contenders.contenders.reduce((n, a) => n + data.max_steps + Number(a.review), 0)
    )
  }
  function agent(id, provider, model, effort, rules, skills, review) {
    const row = { id, provider, model: model.trim(), rules, skills, review }
    if (provider === 'claude-code' || provider === 'codex') row.effort = effort
    return row
  }
  function outcome(row) {
    if (row.status === 'completed') return row.accepted ? 'Bestanden' : 'Abgelehnt'
    if (row.error === 'step limit') return 'Schrittlimit erreicht'
    if (row.error === 'invalid or missing budget') return 'Budget erschöpft'
    return { cancelled: 'Abgebrochen', timeout: 'Zeitlimit', failed: 'Fehler' }[row.status] || 'Offen'
  }
  const measure = (n, unit) =>
    Number.isFinite(n) ? n.toLocaleString('de-DE', { maximumFractionDigits: 6 }) + ' ' + unit : 'unbekannt'

  if (typeof module !== 'undefined') {
    module.exports = { callLimit, agent, outcome, measure }
    return
  }

  function add(parent, tag, text = '', cls = '') {
    const node = document.createElement(tag)
    node.textContent = text
    if (cls) node.className = cls
    parent.append(node)
    return node
  }
  function field(parent, title, value, options = {}, cls = '') {
    const { tag = 'input', choices, ...attrs } = options
    const label = add(parent, 'label', title, cls)
    const node = add(label, choices ? 'select' : tag)
    if (choices) for (const [id, text] of Object.entries(choices)) node.append(new Option(text, id))
    Object.assign(node, { value, spellcheck: false }, attrs)
    return node
  }
  function button(parent, title, fn, cls = '') {
    const btn = add(parent, 'button', title, cls)
    btn.type = 'button'
    btn.onclick = fn
    return btn
  }

  function setupAgent(parent, id) {
    const box = add(parent, 'fieldset', '', 'arBox')
    add(box, 'legend', 'Variante ' + id)
    const provider = field(box, 'Anbieter', 'claude-code', { choices: providers })
    const model = field(box, 'Modell-ID', 'sonnet', { required: true })
    const effort = field(box, 'Denkaufwand', 'low', {
      choices: { low: 'Niedrig', medium: 'Mittel', high: 'Hoch', xhigh: 'Sehr hoch' },
    })
    const review = field(
      box,
      'Unabhängiges Review',
      '',
      { type: 'checkbox', checked: id === 'B' },
      'confirm'
    )
    const rules = field(
      box,
      'AGENTS.md',
      '',
      { tag: 'textarea', rows: 2, placeholder: 'Optionaler Regeltext' },
      'wide'
    )
    const skills = field(
      box,
      'Skill-Anweisungen',
      '',
      { tag: 'textarea', rows: 2, placeholder: 'Optionaler Text für diese Variante' },
      'wide'
    )
    provider.onchange = () => {
      effort.disabled = ['lmstudio', 'ollama'].includes(provider.value)
      model.value = ''
      model.placeholder = 'Installierte Modell-ID'
    }
    return () =>
      agent(id, provider.value, model.value, effort.value, rules.value, skills.value, review.checked)
  }

  async function render(container, api) {
    container.replaceChildren()
    const root = add(container, 'div', '', 'arPanel')
    add(root, 'h2', 'Fehler an einem festen Git-Stand nachstellen')
    add(
      root,
      'p',
      'Jede Variante arbeitet an derselben Git-Version in einer eigenen temporären Kopie. Terminal und Tests laufen offline in Docker.',
      'small'
    )
    const post = (path, data) => api('POST', '/api/agent-replay/' + path, data)
    const progress = add(root, 'div', '', 'arProgress')
    const response = add(root, 'div')
    const fail = add(root, 'p')
    fail.setAttribute('role', 'alert')
    const warn = (text) => {
      fail.textContent = text
      fail.className = text ? 'note' : ''
    }
    let initial
    try {
      initial = await api('GET', '/api/live')
    } catch {
      warn('Server nicht erreichbar.')
      return
    }
    if (!initial.repos.length) {
      add(
        root,
        'p',
        'Starte das Dashboard mit einem freigegebenen Repository, zum Beispiel mit python3 -m paarlauf ui --repo .',
        'note'
      )
      return
    }
    const form = add(root, 'form')
    const source = add(form, 'fieldset')
    add(source, 'legend', 'Vorher-Stand und Aufgabe')
    const repo = field(source, 'Repository', '0', { choices: initial.repos })
    const scope = field(source, 'Arbeitskopie', 'files', {
      choices: { files: 'Einzelne Dateien', repository: 'Ganzes Repository' },
    })
    const load = field(
      source,
      'Aufgabe und Tests laden · zwei JSON-Dateien',
      '',
      { type: 'file', multiple: true, accept: '.json' },
      'wide'
    )
    const name = field(source, 'Aufgaben-ID', 'altersgrenze', {
      required: true,
      pattern: '[A-Za-z0-9][A-Za-z0-9._\\-]{0,63}',
    })
    const base = field(source, 'Vorher-Commit', '', {
      placeholder: '40 Zeichen, ohne späteren Fix',
      pattern: '[0-9a-f]{40}',
      required: true,
    })
    const head = button(source, 'Aktuelles HEAD einsetzen', async () => {
      head.disabled = true
      const index = repo.value,
        ticket = revision
      try {
        const data = await post('head', { repo: +index })
        if (repo.value === index && ticket === revision) {
          base.value = data.base
          invalidate()
        }
      } catch {
        warn('Git-Stand nicht lesbar. Prüfe das Repository.')
      } finally {
        head.disabled = false
      }
    })
    repo.onchange = () => {
      base.value = ''
    }
    const files = field(source, 'Freigegebene Dateipfade · einer pro Zeile', 'examples/eligible.js', {
      tag: 'textarea',
      rows: 3,
      required: true,
    })
    const protectedFiles = field(source, 'Geschützte Dateien · ein Pfad pro Zeile', '', {
      tag: 'textarea',
      rows: 3,
      placeholder: 'Optional, z. B. tests/test_api.py',
    })
    const preflight = field(
      source,
      'Abhängigkeiten vor dem Start prüfen',
      '',
      { tag: 'textarea', rows: 2, placeholder: 'Optional, z. B. python3 -c "import pytest"' },
      'wide'
    )
    const copyHint = add(
      source,
      'p',
      'Alle versionierten Dateien des Commits sind für den Agenten lesbar. Lokale Änderungen, Git-Historie und nicht versionierte Abhängigkeiten bleiben draußen. Abhängigkeiten müssen im lokalen Docker-Image vorliegen. Änderungen an geschützten Dateien führen zur Ablehnung.',
      'small wide'
    )
    const task = field(
      source,
      'Aufgabe',
      'Exportiere solve als CommonJS-Funktion. Nur ganzzahlige Altersangaben ab 18 sind gültig.',
      { tag: 'textarea', rows: 3, required: true }
    )
    const acceptance = add(form, 'fieldset')
    add(acceptance, 'legend', 'Akzeptanztests')
    const visible = field(
      acceptance,
      'Sichtbarer Testbefehl vor jeder Abgabe',
      '',
      { tag: 'textarea', rows: 2, placeholder: 'Optional, z. B. python3 -m unittest' },
      'wide'
    )
    const example = [18, 18.5].map((age) => ({
      command: 'node -p \u0027require("./examples/eligible.js")(' + age + ')\u0027',
      expected: String(age === 18),
    }))
    const checks = field(
      acceptance,
      'Verdeckte Akzeptanztests · JSON',
      JSON.stringify(example, null, 2),
      { tag: 'textarea', rows: 7, required: true },
      'wide'
    )
    const scoring = caseBuilder(checks, true, () => scope.value === 'repository')
    function syncScope() {
      const whole = scope.value === 'repository'
      files.parentElement.hidden = files.disabled = whole
      protectedFiles.parentElement.hidden = protectedFiles.disabled = copyHint.hidden = !whole
      preflight.parentElement.hidden = preflight.disabled = !whole
      scoring(whole)
    }
    scope.onchange = syncScope
    syncScope()
    checks.addEventListener('input', () => {
      let rows
      try {
        rows = JSON.parse(checks.value)
      } catch {}
      const valid =
        Array.isArray(rows) &&
        rows.length >= 1 &&
        rows.length <= 8 &&
        rows.every(
          (row) =>
            typeof row?.command === 'string' && row.command.trim() && typeof row.expected === 'string'
        )
      checks.setCustomValidity(
        valid
          ? ''
          : 'Gib eine JSON-Liste mit 1 bis 8 Tests an. Jeder Test braucht „command“ und „expected“ als Text.'
      )
    })
    add(
      acceptance,
      'p',
      'Beispiel für das Paarlauf-Repository. Passe Pfade, Aufgabe und Tests an. Pro Test muss der Befehl mit Status 0 enden und die erwartete Ausgabe liefern. Optional enthält „files“ zusätzliche Testdateien als Pfad-Text-Paare.',
      'small wide'
    )
    load.onchange = async () => {
      const ticket = revision
      const chosen = Array.from(load.files)
      load.value = ''
      try {
        if (chosen.length !== 2 || chosen.some((f) => f.size > 262144)) throw Error()
        const data = await Promise.all(chosen.map(async (f) => JSON.parse(await f.text())))
        if (ticket !== revision) return
        const t = data.find((v) => v?.schema_version === 1),
          cases = data.find(Array.isArray)
        const whole = t?.scope === 'repository'
        const paths = whole ? (t.protected ?? []) : t?.files
        if (
          !cases ||
          !Array.isArray(paths) ||
          !paths.every((v) => typeof v === 'string' && v.trim() === v && !/[\r\n]/.test(v)) ||
          ![t.task_id, t.base, t.prompt, t.visible ?? '', t.preflight ?? ''].every(
            (v) => typeof v === 'string'
          ) ||
          (whole ? 'files' in t : 'scope' in t || 'protected' in t || 'preflight' in t) ||
          Object.keys(t).some(
            (k) =>
              ![
                'task_id',
                'base',
                'prompt',
                'visible',
                'files',
                'protected',
                'scope',
                'schema_version',
                'preflight',
              ].includes(k)
          )
        )
          throw Error()
        scope.value = whole ? 'repository' : 'files'
        syncScope()
        name.value = t.task_id
        base.value = t.base
        task.value = t.prompt
        visible.value = t.visible ?? ''
        preflight.value = t.preflight ?? ''
        protectedFiles.value = whole ? paths.join('\n') : ''
        files.value = whole ? '' : paths.join('\n')
        checks.value = JSON.stringify(cases, null, 2)
        checks.dispatchEvent(new Event('input', { bubbles: true }))
        warn('Aufgabe und Tests geladen. Prüfe Repository, Befehle und Testdateien vor der Freigabe.')
      } catch {
        warn('Wähle die Aufgaben-JSON und die Liste der Akzeptanztests gemeinsam aus.')
      }
    }
    const agentsTitle = add(form, 'h3', 'Agenten vergleichen')
    const group = add(form, 'div', '', 'arAgents')
    const variants = ['A', 'B'].map((id) => setupAgent(group, id))
    const limits = add(form, 'fieldset', '', 'arLimits')
    add(limits, 'legend', 'Grenzen pro Versuch und Reihenfolge')
    const preset = field(limits, 'Zeitprofil', 'custom', {
      choices: {
        custom: 'Eigene Grenzen',
        standard: 'Standard · 10 min',
        professional: 'Professional · 1 h',
        extreme: 'Extreme · 4 h',
      },
    })
    const inputs = {}
    for (const [key, title, value, min, max] of [
      ['max_steps', 'Schritte', 12, 1, 500],
      ['wall_s', 'Arbeitszeit (s)', 120, 10, 14400],
      ['tokens', 'Tokens', 100000, 1, 20000000],
      ['usd', 'USD nur für Claude', 1, 0.01, 1000],
      ['pairs', 'Wiederholungen', 1, 1, 10],
      ['seed', 'Startwert', 42, 0, 4294967295],
    ]) {
      inputs[key] = field(limits, title, value, {
        type: 'number',
        required: true,
        min,
        max,
        step: key === 'usd' ? 0.01 : 1,
      })
    }
    preset.onchange = () => {
      const values = { standard: [600, 40], professional: [3600, 140], extreme: [14400, 500] }[preset.value]
      if (values) [inputs.wall_s.value, inputs.max_steps.value] = values
    }
    for (const key of ['wall_s', 'max_steps'])
      inputs[key].oninput = () => {
        preset.value = 'custom'
      }
    add(
      limits,
      'p',
      'Das Zeitprofil setzt Dauer und Schritte. Token- und Dollargrenzen bleiben unverändert.',
      'small wide'
    )
    const next = add(form, 'button', 'Vorschau prüfen', 'primary')
    next.type = 'submit'
    const approval = add(root, 'div')
    let revision = 0
    function invalidate() {
      revision++
      approval.replaceChildren()
      warn('')
    }
    creationModes(
      form,
      next,
      [
        [
          'Repository und Aufgabe',
          'Wähle den Stand vor der Änderung und den Umfang der Arbeitskopie. Mit HEAD übernimmst du den letzten Commit. Prüfe, ob die Beispielpfade in deinem Repository existieren.',
          [source],
        ],
        [
          'Tests festlegen',
          'Der sichtbare Befehl hilft beiden Agenten. Die verdeckten Tests bewerten das Ergebnis erst nach der Abgabe. Prüfe die Beispieltests und ersetze sie durch deine eigenen.',
          [acceptance],
        ],
        [
          'Agenten vergleichen',
          'Wähle für A und B Anbieter und Modell. Wenn du eine Regel oder einen Skill untersuchst, ändere nur diese eine Einstellung.',
          [agentsTitle, group],
        ],
        [
          'Grenzen festlegen',
          'Pro Wiederholung laufen beide Varianten. Begrenze Schritte, Zeit und Verbrauch. Die Vorschau zeigt dir vor dem Start, welche Inhalte die Anbieter erhalten.',
          [limits],
        ],
      ],
      {
        onChange: invalidate,
        draft: {
          kind: 'repository',
          apply: (draft) => {
            scope.value = 'files'
            syncScope()
            name.value = draft.task_id
            task.value = draft.task
            visible.value = draft.visible
            files.value = draft.files.join('\n')
            checks.value = JSON.stringify(draft.checks, null, 2)
            checks.dispatchEvent(new Event('input', { bubbles: true }))
          },
        },
      }
    )
    container.closest('.plPage')?.addEventListener('pl-leave', invalidate)
    const panel = container.closest('.plPage')
    form.oninput = () => {
      if (panel) panel.dataset.edited = 'yes'
      invalidate()
    }
    form.onsubmit = async (event) => {
      event.preventDefault()
      invalidate()
      const ticket = revision
      let hidden
      try {
        hidden = JSON.parse(checks.value)
      } catch {
        warn('Bitte gib gültiges JSON für die Akzeptanztests ein.')
        return
      }
      const request = {
        repo: +repo.value,
        checks: hidden,
        contenders: { schema_version: 1, contenders: variants.map((v) => v()) },
        task: { schema_version: 1, task_id: name.value, base: base.value, prompt: task.value },
      }
      const paths = (node) =>
        node.value
          .split(/\r?\n/)
          .map((x) => x.trim())
          .filter(Boolean)
      if (scope.value === 'repository') {
        request.task.scope = 'repository'
        if (preflight.value.trim()) request.task.preflight = preflight.value
        request.task.protected = paths(protectedFiles)
      } else request.task.files = paths(files)
      if (visible.value.trim()) request.task.visible = visible.value
      for (const [k, v] of Object.entries(inputs)) request[k] = +v.value
      next.disabled = true
      try {
        const plan = await post('preview', request)
        if (ticket !== revision || !root.isConnected) return
        add(approval, 'h3', 'Freigabe prüfen')
        add(
          approval,
          'p',
          plan.base + ' · ' + plan.hidden_checks + ' verdeckte Tests · ' + plan.order.join(' → ')
        )
        for (const row of request.contenders.contenders)
          add(
            approval,
            'p',
            [row.id, providers[row.provider], row.model, row.review ? 'Mit Review' : 'Direkt'].join(' · ')
          )
        if (plan.freeze) {
          const manifest = add(approval, 'details')
          add(
            manifest,
            'summary',
            'Ganzes Repository · ' +
              Object.keys(plan.files).length +
              ' Dateien · ' +
              plan.bytes.toLocaleString('de-DE') +
              ' Bytes'
          )
          const locked = new Set(request.task.protected)
          add(
            manifest,
            'pre',
            Object.entries(plan.files)
              .map(([p, n]) => p + ' · ' + n + ' B' + (locked.has(p) ? ' · geschützt' : ''))
              .join('\n')
          )
          add(approval, 'p', 'Docker-Image · ' + plan.image, 'small')
          if (request.task.preflight) add(approval, 'pre', request.task.preflight)
          add(approval, 'p', 'Freigabe · SHA-256 · ' + plan.freeze, 'small')
        }
        for (const [path, text] of Object.entries(plan.sources)) {
          const details = add(approval, 'details')
          add(details, 'summary', path + ' · ' + plan.files[path] + ' Bytes')
          add(details, 'pre', text)
        }
        add(
          approval,
          'p',
          'Bis zu ' +
            callLimit(request) +
            ' Modellanfragen. Aufgabe, Regeln, Skills, Dateien und sichtbare Testergebnisse können an die ausgewählten Anbieter gehen. Prüfe alle Inhalte auf vertrauliche Daten. Nur Claude hat ein geschätztes USD-Limit. Tokenlimits werden nach jeder Antwort geprüft.',
          'note'
        )
        const diagnostics = analyzerChoice(
          add(approval, 'div'),
          plan.analyzer,
          request.contenders.contenders.some((v) => v.provider === 'claude-code')
        )
        const fresh = previewGuard()
        const confirm = field(
          approval,
          plan.freeze
            ? 'Ich gebe den gesamten Commit für die ausgewählten Anbieter frei und erlaube kostenpflichtige Anfragen.'
            : 'Ich habe die Inhalte geprüft und erlaube die kostenpflichtigen Anfragen.',
          '',
          { type: 'checkbox' },
          'confirm'
        )
        confirm.onchange = () => {
          start.disabled = !confirm.checked
        }
        const start = button(
          approval,
          'Vergleich starten',
          async () => {
            if (ticket !== revision || !confirm.checked || start.disabled) return
            if (!fresh()) {
              invalidate()
              warn('Vorschau abgelaufen. Bitte erneut prüfen.')
              return
            }
            start.disabled = confirm.disabled = true
            try {
              const job = await post('start', {
                id: plan.id,
                confirm: true,
                ...(plan.freeze ? { freeze: plan.freeze } : {}),
                ...diagnostics(),
              })
              invalidate()
              if (panel) delete panel.dataset.edited
              if (window.PLShell) return displayJob(job, !panel?.hidden)
              monitor(job)
              progress.scrollIntoView({ block: 'nearest' })
            } catch {
              warn('Start fehlgeschlagen. Prüfe laufende Aufträge und erstelle eine neue Vorschau.')
            }
          },
          'primary'
        )
        start.disabled = true
        approval.scrollIntoView({ block: 'nearest' })
      } catch {
        warn(
          'Vorschau fehlgeschlagen. Prüfe Commit, relative Dateipfade, Tests und Modelle.' +
            (request.task.scope
              ? ' Verlinkte Dateien, Submodule, typische Schlüsseldateien und Repos über 128 MiB werden abgewiesen.'
              : '')
        )
      } finally {
        next.disabled = false
      }
    }

    async function monitor(job) {
      if (!root.isConnected || !job?.replay) return
      progress.replaceChildren()
      const running = ['running', 'stopping'].includes(job.state)
      add(progress, 'strong', job.name + ' · ' + (running ? 'Läuft' : job.message || 'Beendet'))
      if (job.analyzer) add(progress, 'p', analyzerStatus(job.analyzer, running), 'small')
      if (running) {
        if (job.events.length) add(progress, 'p', job.events.at(-1).message, 'small')
        if (job.state === 'running')
          button(progress, 'Abbrechen', async () => {
            try {
              await api('POST', '/api/live/cancel', { id: job.id })
            } catch {
              warn('Lauf bereits beendet oder nicht erreichbar.')
            }
          })
        setTimeout(async () => {
          if (!root.isConnected) return
          try {
            await monitor((await api('GET', '/api/live')).job)
          } catch {
            warn('Verbindung unterbrochen. Prüfe den Lauf im Terminal.')
          }
        }, 1500)
        return
      }
      response.replaceChildren()
      try {
        const result = await post('results', { id: job.id })
        for (const row of result.attempts) {
          const box = add(response, 'details')
          add(
            box,
            'summary',
            [
              row.slot_id,
              outcome(row),
              measure(row.elapsed_s, 's'),
              measure(row.tokens, 'Tokens'),
              'Kosten ' + measure(row.cost_usd, 'USD'),
            ].join(' · ')
          )
          add(
            box,
            'p',
            row.steps +
              ' Schritte · ' +
              row.files_changed.length +
              ' geänderte Dateien · Prüfzeit ' +
              measure(row.judge_s, 's')
          )
          add(box, 'p', row.tools.map((t) => toolNames[t] || t).join(' → '), 'small')
          add(box, 'p', row.files_changed.join(', '), 'small')
        }
        add(
          response,
          'p',
          window.PLShell
            ? 'Die Studie ist auch im Verlauf verfügbar.'
            : 'Die Studie ist auch unter „Experimente“ verfügbar.',
          'small'
        )
      } catch {
        if (job.state === 'done') warn('Versuchsdetails nicht lesbar.')
      }
    }
    await monitor(initial.job)
  }

  window.PLAgentReplay = { title: 'Repository-Agenten', render }
})()
