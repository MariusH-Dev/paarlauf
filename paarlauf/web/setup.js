'use strict'

window.PLSetup = {
  title: 'Einrichtung',
  async render(host, request) {
    const post = (path, data) => request('POST', '/api/setup/' + path, data)
    host.innerHTML =
      '<h3>1 · Installation prüfen</h3><p>Die Erkennung liest lokale Kataloge und prüft die Werkzeuge. Sie startet keine Modellaufrufe.</p><button>Umgebung erkennen</button><div role="status"></div><div class="setupList"></div>'
    if (window.PLShell) {
      const summary = document.createElement('div')
      summary.className = 'plReadiness'
      summary.textContent = 'Serverberechtigungen werden geprüft …'
      host.before(summary)
      request('GET', '/api/live')
        .then(({ repos, enabled }) => {
          summary.replaceChildren()
          const entries = [
            ['Lokale Auswertung', '✓ Bereit · Import, Entwürfe und Berichte'],
            [
              'Modelle und Vorlagen',
              enabled
                ? '✓ Live-Zugriff freigeschaltet · Freigabe je Lauf'
                : '○ Offline · Für Live-Aufrufe mit --library starten',
            ],
            [
              'Git und Repository-Agenten',
              repos.length
                ? '✓ Freigegebene Repositories · ' + repos.length
                : '○ Kein Repository · Mit --repo PFAD starten',
            ],
          ]
          for (const [name, state] of entries) {
            const box = document.createElement('div'),
              heading = document.createElement('strong')
            heading.textContent = name
            box.append(heading, document.createTextNode(state))
            summary.append(box)
          }
        })
        .catch(() => {
          summary.textContent = 'Serverberechtigungen nicht erreichbar.'
        })
      host.insertAdjacentHTML(
        'beforeend',
        '<details><summary>Voraussetzungen und lokale Daten</summary>' +
          '<p>Für Arbeiten an Code und Demos prüft <code>python3 -m paarlauf doctor</code> den isolierten Docker-Runner. Für lokale Modelle den Server von LM Studio oder Ollama starten. Für Cloud-Modelle die jeweilige CLI installieren und im Terminal anmelden.</p>' +
          '<p>Der private Arbeitsbereich enthält Aufgaben, Code und Messwerte im Klartext. Mit <code>--workspace PFAD</code> legst du beim Start einen anderen Ordner fest. Die optionalen Claude-Protokolle bleiben separat unter <code>~/.paarlauf/claude/</code>.</p></details>'
      )
    }
    const detect = host.querySelector('button'),
      status = host.querySelector('[role=status]'),
      list = host.querySelector('.setupList')
    detect.onclick = async () => {
      detect.disabled = true
      status.textContent = 'Prüfe lokale Installation …'
      list.replaceChildren()
      try {
        const { items, enabled, contenders } = await post('detect')
        status.textContent = enabled ? '' : 'Für Live-Proben die UI mit --library oder --repo starten.'
        const element = (parent, tag, text) => {
          const el = document.createElement(tag)
          el.textContent = text ?? ''
          parent.append(el)
          return el
        }
        const models = []
        for (const [id, info] of Object.entries(items)) {
          const name = providerName(id) ?? { node: 'Node.js', docker: 'Docker' }[id]
          const row = element(list, 'div')
          row.className = 'setupLine'
          const title = element(row, 'strong', name)
          element(title, 'small', info.version ?? info.models.length + ' Modelle')
          const hint = element(row, 'div', info.hint)
          if (info.aliases) element(hint, 'small', 'Claude-Aliase, Verfügbarkeit ungeprüft')
          hint.className = info.status === 'ok' ? 'ok' : ''
          if (!info.models.length) continue
          const select = element(row, 'select')
          select.setAttribute('aria-label', name + ' Modell')
          for (const model of info.models) {
            select.add(new Option(model, model))
            models.push({
              cli: id,
              model,
              effort: isLocal(id) ? 'server-default' : 'low',
              workflow: 'direct',
            })
          }
          const check = element(row, 'button', '2 Proben')
          check.disabled = !enabled || info.status !== 'ok'
          const out = element(row, 'output')
          check.onclick = async () => {
            const model = select.value
            if (
              !confirm(
                'Zwei kostenpflichtige Aufrufe möglich. Nur „Reply with OK only.“ an ' +
                  name +
                  ' · ' +
                  model +
                  ' senden?'
              )
            )
              return
            select.disabled = check.disabled = true
            out.textContent = 'Proben laufen …'
            try {
              const report = await post('verify', { provider: id, model, confirm: true })
              out.textContent =
                report.passed +
                ' von 2 erfolgreich · ' +
                report.results
                  .map(
                    (r) =>
                      ({
                        ok: 'OK',
                        unexpected: 'Abweichende Antwort',
                        failed: 'Fehler',
                        timeout: 'Zeitlimit',
                      })[r.status] +
                      ' · ' +
                      seconds(r.elapsed_s) +
                      ' · ' +
                      num(r.tokens) +
                      ' Tokens · ' +
                      money(r.cost_usd) +
                      (r.timing
                        ? ' · Erster Text ' +
                          seconds(r.timing.ttft_s) +
                          ' · ' +
                          num(r.timing.overall_tokens_s, 2) +
                          ' Tokens/s'
                        : '')
                  )
                  .join(' / ')
            } catch (e) {
              out.textContent = e.message
            } finally {
              select.disabled = check.disabled = false
            }
          }
        }
        element(list, 'h3', '2 · Startmodelle für neue Serien')
        element(
          list,
          'p',
          'Wähle zwei Modelle für den direkten Vergleich. Aufwand und Workflow lassen sich vor der Freigabe anpassen. Bestehende Serien bleiben unverändert.'
        )
        const row = element(list, 'div')
        row.className = 'row setupDefaults'
        const pick = ['A', 'B'].map((key, i) => {
          const label = element(row, 'label', 'Variante ' + key)
          label.className = 'setupChoice'
          const field = element(label, 'select')
          models.forEach((v, j) => field.add(new Option(providerName(v.cli) + ' · ' + v.model, j)))
          const match = models.findIndex(
            (v) => v.cli === contenders?.[i]?.cli && v.model === contenders[i].model
          )
          field.selectedIndex =
            match >= 0 ? match : i ? models.findIndex((v) => v.cli !== models[0]?.cli) : 0
          return field
        })
        const save = element(row, 'button', 'Vorgaben speichern')
        save.className = 'primary'
        const result = element(list, 'output')
        save.onclick = async () => {
          const values = pick.map((s) => models[s.selectedIndex])
          if (values.includes(undefined) || values[0] === values[1]) {
            result.textContent = 'Zwei unterschiedliche Modelle auswählen.'
            return
          }
          try {
            await post('save', { contenders: values })
            result.textContent = 'Lokal gespeichert. Öffne „Neue Serie“ für den Vergleich.'
          } catch (e) {
            result.textContent = e.message
          }
        }
      } catch (e) {
        status.textContent = e.message
      } finally {
        detect.disabled = false
      }
    }
  },
}
