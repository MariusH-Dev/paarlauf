'use strict'

;(() => {
  const labels = {
    cpu: 'Prozessor',
    cores: 'Logische Kerne',
    ram_bytes: 'Arbeitsspeicher',
    gpu: 'Grafikprozessor',
    vram_bytes: 'Grafikspeicher',
    unified: 'Gemeinsamer Speicher',
    os: 'System',
    arch: 'Architektur',
    python: 'Python',
    node: 'Node.js',
    docker: 'Docker',
    cpu_pct: 'CPU-Auslastung',
    gpu_pct: 'GPU-Auslastung',
    ram_used_bytes: 'RAM belegt',
    vram_used_bytes: 'VRAM belegt',
    energy_j: 'Energie im Messintervall',
    cost_eur: 'Stromkosten im Intervall',
  }
  function formatReading(key, value) {
    if (value == null) return 'unbekannt'
    if (typeof value === 'boolean') return value ? 'Ja' : 'Nein'
    if (typeof value !== 'number') return String(value)
    const memory = key.endsWith('_bytes')
    const unit = memory
      ? 'GiB'
      : key.endsWith('_s')
        ? key.endsWith('tokens_s')
          ? 'Tokens/s'
          : 's'
        : key.endsWith('_pct')
          ? '%'
          : { energy_j: 'J', cost_eur: '€' }[key]
    const n = memory ? value / 1024 ** 3 : value
    return n.toLocaleString('de-DE', { maximumSignificantDigits: 5 }) + (unit ? ' ' + unit : '')
  }
  function measurementRows(attempts) {
    return attempts.flatMap(({ slot_id, evaluation }) => {
      if (!evaluation?.provider) return []
      const { provider, inference } = evaluation
      const location = ['ollama', 'lmstudio'].includes(provider)
        ? 'lokaler Server'
        : provider === 'pi'
          ? 'Pi · Hardware unbekannt'
          : 'Cloud · Hardware unbekannt'
      return (Array.isArray(inference) ? inference : [{}]).map((entry, i) => [
        slot_id,
        location,
        i + 1,
        ...['ttft_s', 'load_s', 'tokens_s', 'overall_tokens_s'].map((key) =>
          formatReading(key, entry[key])
        ),
      ])
    })
  }
  if (typeof module !== 'undefined') {
    module.exports = { formatReading, measurementRows }
    return
  }
  function evidence(attempts, report) {
    const rows = measurementRows(attempts)
    if (!rows.length) return ''
    const metal = metalDemo(report)
    const program = attempts
      .filter((a) => a.evaluation)
      .map(({ slot_id, evaluation: e }) => [
        slot_id,
        formatReading('judge_s', e.judge_s),
        formatReading('render_s', e.ram?.render_ns == null ? null : e.ram.render_ns / 1e9),
        ...(metal
          ? [
              formatReading('gpu_s', e.ram?.gpu_ns == null ? null : e.ram.gpu_ns / 1e9),
              formatReading('buffer_bytes', e.ram?.buffer_bytes),
            ]
          : [
              formatReading('cpu_s', e.ram?.cpu_us == null ? null : e.ram.cpu_us / 1e6),
              formatReading('ram_bytes', e.ram?.peak_rss_kib == null ? null : e.ram.peak_rss_kib * 1024),
            ]),
      ])
    return (
      table(
        'Inferenz',
        ['ID', 'Hardware', 'Aufruf', 'Erster Text', 'Laden', 'Dekodierung', 'Gesamtrate'],
        rows
      ) +
      table(
        metal ? 'Lichtspur · Apple Metal' : 'Programm im Docker-Runner',
        metal
          ? ['ID', 'Prüfzeit', 'Renderzeit', 'GPU-Zeit', 'Metal-Puffer']
          : ['ID', 'Prüfzeit', 'Renderzeit', 'CPU-Zeit', 'Spitzen-RAM'],
        program
      ) +
      '<p class="small">Gesamtrate einschließlich Eingabeverarbeitung und Wartezeit. ' +
      (metal
        ? 'Renderzeit und GPU-Zeit sind Mediane aus drei Durchläufen auf dem Mac.</p>'
        : 'Die Prüfzeit enthält den Start der Container. Renderzeit, CPU-Zeit und Spitzen-RAM stammen aus nativen Aufzeichnungen.</p>')
    )
  }
  function render(host, request) {
    host.innerHTML =
      '<h3>Hardware dieses Rechners</h3><p>Erfasse das Profil vor einer Serie. Die Kennung fließt in neue Versuchsbedingungen ein. Hardware entfernter Anbieter bleibt unbekannt.</p>' +
      '<button class="primary" id="hwProfile">Profil erfassen</button><div id="hwInfo"></div>' +
      '<h3>Systemlast und Strom</h3><p>Messung über das gesamte System. Hintergrundprozesse zählen mit. Energie und Kosten beziehen sich nur auf verfügbare Sensoren. Details je Modellaufruf und Programm stehen unter „Durchläufe“.</p>' +
      '<div class="row hwOptions"><label>Stromtarif (€/kWh)<input id="hwPrice" type="number" min="0" step="any" placeholder="unbekannt"></label>' +
      '<button id="hwSave" disabled>Tarif speichern</button><label>Dauer in Sekunden<input type="number" id="hwSeconds" min="1" max="10" value="2"></label>' +
      '<button id="hwSample">Jetzt messen</button></div><p role="status"></p><div id="hwReadings"></div>'
    const get = (selector) => host.querySelector(selector)
    const price = get('#hwPrice'),
      status = get('[role=status]')
    const readings = (target, fields) => {
      target.replaceChildren()
      const dl = document.createElement('div')
      dl.className = 'hwGrid'
      for (const [key, { value, source }] of Object.entries(fields)) {
        const term = document.createElement('dt'),
          data = document.createElement('dd'),
          note = document.createElement('small')
        term.textContent = labels[key] ?? key
        data.textContent = formatReading(key, value)
        note.textContent = source
        data.append(note)
        const item = document.createElement('dl')
        item.append(term, data)
        dl.append(item)
      }
      target.append(dl)
    }
    function bind(selector, path, payload, done) {
      const button = get(selector)
      button.onclick = async () => {
        button.disabled = true
        status.textContent = 'Messdaten werden verarbeitet …'
        try {
          const result = await request('POST', '/api/hardware/' + path, payload())
          status.textContent = ''
          done(result)
        } catch (e) {
          status.textContent = e.message
        } finally {
          button.disabled = false
        }
      }
    }
    bind(
      '#hwProfile',
      'profile',
      () => ({}),
      ({ profile, eur_kwh }) => {
        price.value = eur_kwh ?? ''
        get('#hwSave').disabled = false
        readings(get('#hwInfo'), profile.fields)
        const key = document.createElement('small')
        key.textContent = 'Profilkennung · ' + profile.fingerprint
        get('#hwInfo').append(key)
      }
    )
    bind(
      '#hwSave',
      'settings',
      () => ({ eur_kwh: price.value === '' ? null : Number(price.value) }),
      () => {
        status.textContent = 'Tarif gespeichert.'
      }
    )
    bind(
      '#hwSample',
      'monitor',
      () => ({ seconds: Number(get('#hwSeconds').value) }),
      (result) => {
        readings(get('#hwReadings'), result.fields)
        status.textContent =
          'Messdauer ' +
          formatReading('elapsed_s', result.seconds) +
          ' · Gespeicherter Tarif ' +
          (result.eur_kwh == null ? 'unbekannt' : formatReading('cost_eur', result.eur_kwh) + '/kWh')
      }
    )
  }
  window.PLHardware = { title: 'Hardware & Messung', render, evidence }
})()
