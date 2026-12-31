'use strict'

const metalTask = (s) => s?.renderer === 'ram-metal-v1'
const libraryTime = (limit) => (limit == null ? 'Kein Zeitlimit' : 'Zeitlimit ' + limit + ' s')

const measurementOptions = {
  tests: [
    'Funktionstests',
    'Korrektheit der Funktion oder des Programms anhand der hinterlegten Testfälle.',
    'tests correctness',
  ],
  binary: [
    'Binary-Größe',
    'Programmgröße bei C und C++. Native Demos messen zusätzlich die Objektdatei.',
    'effizienz binärgröße executable bytes',
  ],
  cpu: [
    'Rechenleistung',
    'CPU-Zeit, Bauzeit und Laufzeit pro Programmtest oder für 900 Bilder mit Ton.',
    'cpu performance fps durchsatz',
  ],
  gpu: [
    'Mac-GPU',
    'Lichtspur misst drei Renderdurchläufe auf der Mac-GPU mit Metal.',
    'gpu apple silicon macos metal lichtspur solo',
  ],
  memory: [
    'Speicherbedarf',
    'Höchster residenter Speicher pro Programmtest oder in drei Demo-Läufen.',
    'ram rss memory',
  ],
  image: [
    'Bildgenerierung',
    'Prozedurale Animation mit Bildänderung pro Sekunde. Die Bildqualität beurteilst du selbst.',
    'image gen grafik',
  ],
  audio: [
    'Ton & Musik',
    'Prüft die Signaländerung pro Sekunde. Musik und Synchronität bewertest du selbst.',
    'sound audio',
  ],
  code: [
    'Codequalität · optional',
    'Aktiviere die Quellcodebewertung beim Einrichten und lege eigene Regeln fest.',
    'review quellcode guidelines',
  ],
  graded: ['Bewertung aktiv', 'In diesen Vorlagen ist die Quellcodebewertung bereits eingeschaltet.', ''],
  time: ['Agentenzeit', 'Dauer der Agentenarbeit pro Variante.', 'dauer laufzeit'],
  tokens: [
    'Tokenverbrauch',
    'Vom Anbieter gemeldete Tokens. Modelle können unterschiedlich zählen.',
    'tokens',
  ],
  usd: [
    'Kosten in USD',
    'Claude meldet Kosten in USD. Für andere Anbieter bleiben sie unbekannt.',
    'preis dollar',
  ],
}
function measurementsFor(s) {
  const keys = s.ram_kib ? ['image', 'audio'] : ['tests']
  if (s.program) {
    keys.push('cpu', 'memory')
    if (s.program.languages.some((id) => id === 'c' || id === 'cpp')) keys.push('binary')
  }
  if (s.renderer === 'ram-native-v1') keys.unshift('binary', 'cpu', 'memory')
  if (metalTask(s)) keys.unshift('gpu')
  else keys.push('code')
  keys.push('time', 'tokens')
  if (s.code_review) keys.push('graded')
  if (
    s.program
      ? s.contenders.some((v) => v.cli === 'claude-code')
      : [s.codex_model, s.pi_model, s.local_provider].filter(Boolean).length < 2
  )
    keys.push('usd')
  return keys
}
const topicAliases = {
  Spiele: 'games',
  Demoszene: 'demoscene',
  Benutzeroberfläche: 'ui interface',
  Bildverarbeitung: 'image processing',
  Agenten: 'agents',
  Kontext: 'context',
  'Token-Effizienz': 'token efficiency',
  'Speicher & Performance': 'memory performance',
}
function matchesTemplate(entry, query, category, selected, difficulty = '') {
  if (difficulty && String(entry.difficulty) !== difficulty) return false
  const keys = measurementsFor(entry.settings)
  if ((category && category !== entry.category) || !selected.every((key) => keys.includes(key)))
    return false
  const aliases = keys.map((k) => measurementOptions[k][0] + ' ' + measurementOptions[k][2])
  const text = [
    entry.category,
    topicAliases[entry.category],
    entry.settings.name,
    entry.topic,
    entry.summary,
    entry.level,
    entry.settings.task,
    entry.id,
    ...(entry.criteria ?? []),
    ...(entry.requires ?? []),
    ...aliases,
  ]
    .join(' ')
    .toLowerCase()
  return query === 'ui' ? /\bui\b/.test(text) : text.includes(query)
}

const taskFormat = 'paarlauf-template-v1'
function portableTask(settings) {
  if (metalTask(settings)) throw Error('Lichtspur ist als eigener Benchmark verfügbar.')
  if (settings.program) throw Error('Programmvorlagen mit Referenzlösung bleiben privat.')
  if (settings.repo !== null) throw Error('Nur Vorlagen mit eingebettetem Startcode können geteilt werden.')
  const { name, task, source, checks, ram_kib, renderer } = settings
  const data = { format: taskFormat, name, task, source, checks, function: settings.function }
  if (ram_kib != null) data.ram_kib = ram_kib
  if (renderer != null) data.renderer = renderer
  return data
}

// Keep checks as text so the server can revalidate the exact JSON, including
// numeric precision and duplicate keys. Never spread a file into agent settings.
function parseTask(text) {
  const invalid = () => {
    throw Error('Ungültige Vorlage. Wähle eine exportierte Paarlauf-Aufgabe (v1).')
  }
  let data
  try {
    data = JSON.parse(text)
  } catch {
    invalid()
  }
  const fields = ['format', 'name', 'task', 'function', 'source', 'checks', 'ram_kib', 'renderer']
  if (!data || data.format !== taskFormat || Object.keys(data).some((key) => !fields.includes(key)))
    invalid()
  const { name, source, task, checks, ram_kib, renderer } = data
  const valid = (value, bytes) =>
    typeof value === 'string' &&
    value.trim() &&
    !value.includes('\0') &&
    new TextEncoder().encode(value).length <= bytes
  if (
    !valid(name, 480) ||
    name.length > 120 ||
    /[\x00-\x1f\x7f]/.test(name) ||
    !valid(source, 16384) ||
    !valid(task, 4096) ||
    !valid(checks, 16384) ||
    typeof data.function !== 'string' ||
    !/^[a-zA-Z_$][a-zA-Z0-9_$]{0,127}$/.test(data.function)
  )
    invalid()
  const settings = { repo: null, name, source, task, checks, function: data.function }
  let cases
  try {
    cases = JSON.parse(checks, (_, v) => {
      if (typeof v === 'number' && !Number.isFinite(v)) invalid()
      return v
    })
  } catch {
    invalid()
  }
  if (ram_kib !== undefined || renderer !== undefined) {
    if (
      ![4, 16, 64].includes(ram_kib) ||
      data.function !== 'render' ||
      (renderer !== undefined && renderer !== 'ram-native-v1')
    )
      invalid()
    const expected = [renderer ? 'object-size' : 'source-size', 'frame-change', 'audio-variation']
    if (JSON.stringify(cases) !== JSON.stringify(expected)) invalid()
    settings.ram_kib = ram_kib
    if (renderer) settings.renderer = renderer
  } else if (
    !Array.isArray(cases) ||
    !cases.length ||
    cases.length > 16 ||
    cases.some(
      (t) =>
        !t || Object.keys(t).length !== 2 || !Object.hasOwn(t, 'input') || !Object.hasOwn(t, 'expected')
    )
  )
    invalid()
  return settings
}

function templateSharing(enabled) {
  const catalog = $('.catalog'),
    preview = $('#templatePreview'),
    file = $('#templateFile')
  const modal = $('#modal'),
    title = $('#modalTitle'),
    confirm = $('#templateConfirm')
  const choose = $('#importTemplate')
  function show(settings, origin, importing) {
    const scroll = modal.scrollTop
    catalog.hidden = true
    preview.hidden = false
    title.textContent = importing ? 'Import prüfen' : 'Export prüfen'
    const suite = settings.ram_kib
      ? (settings.renderer ? 'Native Demo' : 'JavaScript-Demo') + ' · ' + settings.ram_kib + ' KiB'
      : 'JavaScript · ' + JSON.parse(settings.checks).length + ' Tests'
    $('#taskSummary').textContent = suite + ' · ' + settings.function + '()'
    $('#sharedName').value = settings.name
    $('#sharedTask').value = settings.task
    $('#sharedSource').value = settings.source
    $('#sharedChecks').value = settings.checks
    const back = $('#templateBack')
    back.onclick = () => {
      title.textContent = 'Benchmark-Bibliothek'
      preview.hidden = true
      catalog.hidden = false
      origin.focus({ preventScroll: true })
      modal.scrollTop = scroll
    }
    confirm.textContent = importing ? 'Im Editor öffnen' : 'JSON herunterladen'
    confirm.onclick = () => {
      if (importing) {
        setupPair(
          [],
          {
            ...settings,
            model: 'sonnet',
            codex_model: 'gpt-6-sol',
            effort: 'medium',
            codex_effort: 'medium',
            wall_s: settings.ram_kib ? 300 : 120,
            a: 'direct',
            b: 'direct',
          },
          enabled
        )
      } else {
        const slug = settings.name.replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 60)
        downloadJson(portableTask(settings), 'paarlauf-' + slug + '.json')
        back.click()
      }
    }
    modal.scrollTop = 0
    back.focus({ preventScroll: true })
  }
  choose.onclick = () => file.click()
  file.onchange = async () => {
    const selected = file.files[0]
    file.value = ''
    if (!selected) return
    error('#templateError', '')
    try {
      if (selected.size > 256 * 1024) throw Error('Wähle eine JSON-Datei bis 256 KiB.')
      const task = parseTask(await selected.text())
      if (catalog.isConnected && !catalog.hidden && modal.open) show(task, choose, true)
    } catch (e) {
      if (catalog.isConnected) error('#templateError', e.message)
    }
  }
  return (settings) => {
    const button = document.createElement('button')
    button.innerHTML = icon('download')
    button.title = 'Vorlage exportieren'
    button.setAttribute('aria-label', settings.name + ' exportieren')
    button.onclick = () => show(settings, button, false)
    return button
  }
}

let libraryFilters = { query: '', category: '', difficulty: '', selected: [] }
async function openLibrary() {
  if (libraryPage.backToPage()) return
  try {
    const data = await api('live/library', {})
    const { saved, builtins, enabled, metal = [] } = data
    showModal('Benchmark-Bibliothek', $('#libraryForm'))
    $('#classicMetal').onclick = () => openMetal(data)
    const shareButton = templateSharing(enabled)
    const cards = $('#cards'),
      search = $('#search'),
      filter = $('#category'),
      difficulty = $('#difficulty')
    const entries = [
      ...saved.map((settings) => ({ settings, category: 'Eigene Vorlagen' })),
      ...builtins,
      ...metal,
    ]
    for (const category of new Set(entries.map((t) => t.category)))
      filter.add(new Option(category, category))
    for (let i = 1; i <= 5; i++) difficulty.add(new Option('Schwierigkeit ' + i + ' / 5', String(i)))
    search.value = libraryFilters.query
    filter.value = libraryFilters.category
    difficulty.value = libraryFilters.difficulty
    const selected = new Set(libraryFilters.selected)
    const buttons = new Map()
    for (const [key, [title, hint]] of Object.entries(measurementOptions)) {
      if (!entries.some((t) => measurementsFor(t.settings).includes(key))) {
        selected.delete(key)
        continue
      }
      const choice = document.createElement('button')
      choice.dataset.measure = key
      choice.title = hint
      choice.textContent = title
      choice.onclick = () => {
        if (selected.has(key)) selected.delete(key)
        else selected.add(key)
        renderCards()
      }
      buttons.set(key, choice)
      $('#measurements').append(choice)
    }
    $('#clearFilters').onclick = () => {
      search.value = filter.value = difficulty.value = ''
      selected.clear()
      renderCards()
      search.focus()
    }
    function renderCards() {
      const query = search.value.toLowerCase().trim()
      libraryFilters = {
        query: search.value,
        category: filter.value,
        difficulty: difficulty.value,
        selected: [...selected],
      }
      for (const [key, button] of buttons) button.setAttribute('aria-pressed', String(selected.has(key)))
      $('#measureInfo').textContent = selected.size
        ? [...selected].map((key) => measurementOptions[key][1]).join(' ')
        : 'Wähle einen oder mehrere Messwerte. Die Vorlagen müssen alle ausgewählten Kriterien erfüllen.'
      cards.replaceChildren()
      for (const entry of entries) {
        const { settings, category, summary, level, topic, url } = entry
        if (!matchesTemplate(entry, query, filter.value, [...selected], difficulty.value)) continue
        const card = document.createElement('article')
        const info = document.createElement('div')
        info.className = 'cardInfo'
        if (settings.ram_kib) card.classList.add('avCard')
        info.textContent = [
          category,
          level,
          settings.ram_kib ? '60 s' : JSON.parse(settings.checks).length + ' Tests',
        ]
          .filter(Boolean)
          .join(' · ')
        const title = document.createElement('h3')
        title.textContent = settings.name
        const desc = document.createElement('p')
        desc.textContent = summary ?? settings.task
        const foot = document.createElement('div')
        foot.className = 'row'
        const source = document.createElement(url ? 'a' : 'span')
        if (url) {
          source.href = url
          source.target = '_blank'
          source.rel = 'noopener noreferrer'
          source.textContent = topic + ' ↗'
          source.title = 'Quelle von The Morpheus Tutorials'
        } else
          source.textContent = metalTask(settings)
            ? 'Mac mit Apple Silicon'
            : (topic ?? 'Lokal gespeichert')
        const button = document.createElement('button')
        button.textContent = 'Übernehmen'
        button.setAttribute('aria-label', settings.name + ' übernehmen')
        button.onclick = () =>
          metalTask(settings) ? openMetal(data, settings.ram_kib) : setupPair([], settings, enabled)
        foot.append(source, button)
        if (!settings.program && !metalTask(settings)) foot.append(shareButton(settings))
        const tags = document.createElement('div')
        tags.className = 'measureTags'
        for (const key of measurementsFor(settings)) {
          if (['code', 'time', 'tokens', 'usd'].includes(key) && !selected.has(key)) continue
          const tag = document.createElement('span')
          tag.textContent = measurementOptions[key][0]
          if (selected.has(key)) tag.className = 'matched'
          tags.append(tag)
        }
        card.append(info, title, desc)
        if (entry.difficulty) {
          const details = document.createElement('details')
          const header = document.createElement('summary')
          header.textContent = 'Schwierigkeit ' + entry.difficulty + '/5 · ca. ' + entry.runtime_s + ' s'
          details.append(header)
          for (const [label, value] of [
            ['Messkriterien', entry.criteria.join(', ')],
            ['Voraussetzungen', entry.requires.join(', ') || 'keine'],
            [
              'Laufzeit pro Variante',
              'geschätzt ' + entry.runtime_s + ' s, ' + libraryTime(settings.wall_s),
            ],
            ['ID', entry.id],
          ]) {
            const line = document.createElement('div')
            const key = document.createElement('strong')
            key.textContent = label + ' · '
            line.append(key, value)
            details.append(line)
          }
          card.append(details)
        }
        card.append(tags, foot)
        cards.append(card)
      }
      $('#matchCount').textContent = cards.childElementCount + ' von ' + entries.length + ' Vorlagen'
      $('#noMatches').hidden = !!cards.childElementCount
    }
    search.oninput = filter.onchange = difficulty.onchange = renderCards
    renderCards()
    search.focus()
  } catch (e) {
    error('#error', e.message)
  }
}

// Desk research only. Keep these profiles separate from runnable settings,
// in sync with docs/BENCHMARK_RADAR.md and docs/BENCHMARK_CURATION.md.
const libraryPage = (() => {
  function reference(
    name,
    url,
    stage,
    category,
    environment,
    languages,
    summary,
    blocker,
    license,
    exposure
  ) {
    return {
      name,
      url,
      stage,
      category,
      environment,
      languages,
      summary,
      blocker,
      license,
      exposure,
      origin: 'Externe Recherche',
      status: stage === 'Historisch' ? 'Archiviert' : 'Nur Verweis',
    }
  }
  const first = 'Erstprüfung',
    next = 'Weitere Prüfung',
    defer = 'Zurückgestellt'
  const research = [
    reference(
      'SWE-bench Multilingual',
      'https://www.swebench.com/multilingual.html',
      first,
      'Repository',
      'Projekt',
      ['C', 'C++', 'Go', 'Java', 'JavaScript', 'PHP', 'Ruby', 'Rust', 'TypeScript'],
      'Ein Patch muss neue Anforderungen erfüllen und bestehende Tests weiter bestehen.',
      'Der Java-Beispielfall braucht ein vollständiges Projekt mit Maven und Abhängigkeiten.',
      'Prüfcode und Datensatz MIT, Projektlizenzen einzeln prüfen.',
      'Öffentliche Hinweise, Lösungen und Tests.'
    ),
    reference(
      'Terminal-Bench 2.0',
      'https://github.com/harbor-framework/terminal-bench-2',
      first,
      'Terminal',
      'Shell',
      [],
      'Aufgabenspezifische Prüfungen bewerten das Ergebnis mehrerer Terminalschritte.',
      'Die Beispielprüfung installiert Pakete. Zustände zwischen Befehlen müssen erhalten bleiben.',
      'Prüfcode Apache-2.0, Rechte an Images und Daten offen.',
      'Öffentliche Lösungen und Prüfskripte.'
    ),
    reference(
      'MCPMark Verified',
      'https://github.com/eval-sys/mcpmark',
      first,
      'Agenten',
      'MCP',
      [],
      'Werkzeugaufrufe sollen Dateien nach Größe einsortieren. Die Prüfung kontrolliert Orte, Namen und Anzahl.',
      'Ein isolierter, rücksetzbarer MCP-Dienst und geklärte Nutzungsrechte fehlen.',
      'Code Apache-2.0, Testordner ungeklärt.',
      'Öffentliche Prüfungen und Beispielabläufe.'
    ),
    reference(
      'SWE-bench Pro V2',
      'https://github.com/scaleapi/SWE-bench_Pro-os/blob/main/v2/README.md',
      next,
      'Repository',
      'Projekt',
      ['Go', 'Python', 'JavaScript', 'TypeScript'],
      'Nach längeren Änderungen müssen neue Tests und Regressionstests bestehen.',
      'Benötigt vollständige Linux-Projektumgebungen. Manche Prüfungen laden Module nach.',
      'Code MIT, Daten je nach Ausgangsprojekt.',
      'Öffentliche Patches und Tests.'
    ),
    reference(
      'SWE-Perf',
      'https://github.com/SWE-Perf/SWE-Perf',
      next,
      'Speicher & Performance',
      'Projekt',
      ['Python'],
      'Die Laufzeit des Programms wird gemessen. Die korrekte Funktion muss separat belegt werden.',
      'Es fehlen kontrollierte CPUs, Conda-Umgebungen und wiederholte Laufzeitmessungen.',
      'Daten laut Datensatzkarte Apache-2.0, Code ungeklärt.',
      'Referenzpatches können die Optimierung verraten.'
    ),
    reference(
      'MLE-bench',
      'https://github.com/openai/mle-bench',
      defer,
      'Daten',
      'Training',
      ['Python'],
      'Vorhersagen werden anhand der jeweiligen Wettbewerbsmetrik bewertet.',
      'Erfordert Kaggle-Zugang, private Testdaten und ein separates Rechenbudget.',
      'Code MIT, Daten je Wettbewerb prüfen.',
      'Öffentliche Lösungen und Trainingsdaten.'
    ),
    reference(
      'SWE-bench Verified',
      'https://huggingface.co/datasets/SWE-bench/SWE-bench_Verified',
      'Historisch',
      'Repository',
      'Projekt',
      ['Python'],
      'Frühere Ergebnisse zu Python-Korrekturen und Regressionstests einordnen.',
      'Für neue Vergleiche eine unveröffentlichte Aufgabe mit unabhängig geprüften Tests wählen. Alte Ergebnisse getrennt halten.',
      'Prüfcode MIT, Datensatz ungeklärt.',
      'Bekannte Kontamination und Tests, die gültige Lösungen ausschließen.'
    ),
    reference(
      'AppWorld',
      'https://github.com/StonyBrookNLP/appworld',
      next,
      'Agenten',
      'Dienst',
      ['Python'],
      'Datenbankprüfungen erkennen fehlende Ziele und unerwünschte Nebenwirkungen von API-Aufrufen.',
      'Erfordert einen dauerhaften Interpreter und rücksetzbare Datenbanken.',
      'Öffentlicher Code Apache-2.0, geschützte Inhalte nur verschlüsselt weitergeben.',
      'Lösungen und Bewertungslogik müssen verborgen bleiben.'
    ),
    reference(
      'τ-Bench 2.0 · text-v1',
      'https://github.com/sierra-research/tau2-bench',
      next,
      'Agenten',
      'Dialog',
      [],
      'Zustand, Werkzeugaktionen und Gesprächsqualität fließen in die Bewertung ein.',
      'Ein simulierter Anrufer und ein separates Bewertungsmodell fehlen.',
      'Code MIT, Daten ungeklärt.',
      'Öffentliche Aufgaben und Rollen.'
    ),
    reference(
      'MCP-Atlas',
      'https://github.com/scaleapi/mcp-atlas',
      defer,
      'Agenten',
      'MCP',
      [],
      'Ein Bewertungsmodell prüft Aufgabenerfolg und Abdeckung über mehrere MCP-Dienste.',
      'Dienste, Zugänge und Bewertung müssen isoliert und reproduzierbar sein.',
      'Code MIT, Aufgaben CC BY 4.0.',
      'Erwartete Aufrufe und Antworten sind öffentlich.'
    ),
    reference(
      'WebArena',
      'https://github.com/web-arena-x/webarena',
      next,
      'Benutzeroberfläche',
      'Browser',
      [],
      'URL, Seiteninhalt oder Antwort belegen, ob eine Aufgabe im Browser erledigt wurde.',
      'Rücksetzbare Websites, Browser und isolierte Konten fehlen.',
      'Code Apache-2.0, Website-Daten ungeklärt.',
      'Öffentliche Testkonfigurationen enthalten Antworten.'
    ),
    reference(
      'VisualWebArena',
      'https://github.com/web-arena-x/visualwebarena',
      defer,
      'Benutzeroberfläche',
      'Browser',
      [],
      'Seitenprüfung und Bildabgleich bewerten visuell gesteuerte Aktionen.',
      'Erfordert Bildeingaben, zurücksetzbare Websites und teilweise ein Bewertungsmodell.',
      'Code MIT, Bild- und Website-Daten ungeklärt.',
      'Bilder und Aufgaben können Ziele verraten.'
    ),
    reference(
      'OSWorld 2.1',
      'https://github.com/xlang-ai/OSWorld-V2',
      defer,
      'Benutzeroberfläche',
      'Desktop',
      [],
      'Desktop-Aufgaben werden nach Abschluss und erreichten Zwischenzielen getrennt bewertet.',
      'Benötigt einen isolierten Desktop, definierte Systemabbilder und koordinierte Neustarts.',
      'Code und Aufgabenklassen Apache-2.0, vollständige Daten zugangsbeschränkt.',
      'Referenzdateien und Prüfungen müssen vor dem Gast verborgen bleiben.'
    ),
    reference(
      'BrowseComp-Plus',
      'https://github.com/texttron/BrowseComp-Plus',
      next,
      'Recherche',
      'Suchindex',
      [],
      'Ein fester Korpus ermöglicht die getrennte Bewertung von Treffern und Antworten.',
      'Ein eingefrorener Suchindex und eine definierte Werkzeugschnittstelle fehlen.',
      'Code, Anfragen und Korpus MIT, Dokumentrechte einzeln prüfen.',
      'Antworten und Relevanzurteile müssen außerhalb des Suchindex bleiben.'
    ),
    reference(
      'RULER',
      'https://github.com/NVIDIA/RULER',
      next,
      'Kontext',
      'Kontextfenster',
      [],
      'Die Prüfung zählt gefundene Referenztexte in zunehmend langen Kontexten.',
      'Tokenizer, Startwert, Länge und Kürzung müssten festgelegt werden.',
      'Code Apache-2.0, Text- und Datenrechte ungeklärt.',
      'Bekannte Vorlagen und wiederholte Startwerte können helfen.'
    ),
    reference(
      'GAIA',
      'https://huggingface.co/datasets/gaia-benchmark/GAIA',
      defer,
      'Recherche',
      'Websuche',
      [],
      'Normalisierte Zahlen, Texte und Listen prüfen die Antworten auf Rechercheaufgaben.',
      'Die Daten sind zugangsbeschränkt. Die private Testauswertung lässt sich hier nicht nachstellen.',
      'Weitergabe eingeschränkt, weitere Lizenzen ungeklärt.',
      'Validierungsantworten sind für Berechtigte sichtbar.'
    ),
    reference(
      'BrowseComp',
      'https://openai.com/index/browsecomp/',
      defer,
      'Recherche',
      'Websuche',
      [],
      'Ein Modell vergleicht recherchierte Kurzantworten mit einer Referenz.',
      'Webseiten, Suchrangfolge und Modellversionen ändern sich.',
      'Code und Benchmark MIT, Webseitenrechte variieren.',
      'Die Suche kann Referenzantworten offenlegen.'
    ),
  ]
  const statusIcons = { Ausführbar: '✓', Simulation: '≈', 'Nur Verweis': '↗', Archiviert: '◷' }
  function taskRow(entry) {
    const s = entry.settings,
      native = s.renderer === 'ram-native-v1'
    const status = entry.category === 'Agenten' ? 'Simulation' : 'Ausführbar'
    const environment = metalTask(s)
      ? 'Mac-GPU · Metal'
      : s.program
        ? 'Linux · Standard-Ein-/Ausgabe'
        : native
          ? 'Nativ'
          : s.ram_kib
            ? 'JavaScript-Demo'
            : 'Node.js'
    const languages = metalTask(s)
      ? ['Lichtspur']
      : s.program
        ? s.program.languages.map((k) => ({ python: 'Python', c: 'C', cpp: 'C++', js: 'JavaScript' })[k])
        : native
          ? ['C', 'C++', 'Assembler']
          : ['JavaScript']
    const origin = !entry.id ? 'Eigene Vorlagen' : entry.url ? 'Lokale Adaption' : 'Mitgeliefert'
    const tests = JSON.parse(s.checks)
    const points = s.program ? tests.reduce((n, t) => n + t.weight, 0) : 0
    const pass = s.program
      ? 'Einzelvergleich · ' +
        languages.join(', ') +
        ' · ' +
        tests.length +
        (tests.length === 1 ? ' verdeckter Test' : ' verdeckte Tests') +
        ' · ' +
        points +
        (points === 1 ? ' Punkt' : ' Punkte') +
        '. Alle Tests müssen bestehen.' +
        (measurementsFor(s).includes('binary') ? ' Programmgröße nur bei Lösungen in C oder C++.' : '')
      : s.ram_kib
        ? (native ? 'Objektdatei' : metalTask(s) ? 'Formeln' : 'Quelltext') +
          ' bis ' +
          s.ram_kib +
          ' KiB, Bild- und Tonänderung in jeder Sekunde.'
        : 'Alle ' + tests.length + ' Tests müssen das erwartete JSON liefern.'
    // Series replace model, time and workflow defaults. A renamed copy alone
    // cannot add a second task with the same evaluation conditions.
    const review = s.code_review
    const signature = JSON.stringify([
      s.task,
      s.function,
      s.source,
      s.ram_kib ? tests : s.checks,
      s.ram_kib,
      s.renderer,
      review && [review.provider, review.model, review.guidelines.map((rule) => rule.trim())],
    ])
    return { ...entry, name: s.name, status, environment, languages, origin, tests, pass, signature }
  }
  function catalog({ saved, builtins, metal = [] }) {
    return [
      ...saved.map((settings) => taskRow({ settings, category: 'Eigene Vorlagen' })),
      ...builtins.map(taskRow),
      ...metal.map(taskRow),
      ...research,
    ]
  }
  function matches(row, filters) {
    for (const key of ['category', 'origin', 'environment', 'status', 'difficulty']) {
      if (filters[key] && filters[key] !== String(row[key])) return false
    }
    if (filters.language && !row.languages.includes(filters.language)) return false
    const seconds = row.runtime_s
    const duration = !seconds ? 'unknown' : seconds <= 60 ? 'short' : seconds <= 120 ? 'medium' : 'long'
    if (filters.duration && duration !== filters.duration) return false
    const query = (filters.query || '').trim().toLowerCase()
    const metrics = filters.metrics || []
    if (row.settings) return matchesTemplate(row, query, '', metrics)
    return (
      !metrics.length &&
      [row.name, row.category, row.summary, row.stage, row.blocker, row.environment]
        .join(' ')
        .toLowerCase()
        .includes(query)
    )
  }
  function selectable(row, selection) {
    return (
      !!row.settings &&
      !row.settings.program &&
      !metalTask(row.settings) &&
      selection.size < 64 &&
      ![...selection].some((other) => other.signature === row.signature)
    )
  }
  function addVisible(selection, rows) {
    for (const row of rows) if (selectable(row, selection)) selection.add(row)
  }

  function el(tag, css = '', text = '') {
    const node = document.createElement(tag)
    node.className = css
    node.textContent = text
    return node
  }
  function button(label, action, css = '') {
    const node = el('button', css, label)
    node.type = 'button'
    node.onclick = action
    return node
  }
  function statusTag(row) {
    return el(
      'span',
      'libStatus ' + (row.settings ? 'libLocal' : 'libExternal'),
      statusIcons[row.status] + ' ' + row.status
    )
  }
  function duration(row) {
    return row.runtime_s ? 'ca. ' + row.runtime_s + ' s' : 'Dauer unbekannt'
  }
  function revision(row) {
    return row.hash ? 'SHA-256 ' + row.hash.slice(0, 12) : 'Revision unbekannt'
  }
  async function identify(row) {
    if (!row.settings || metalTask(row.settings) || !globalThis.crypto?.subtle) return
    const bytes = new TextEncoder().encode(
      JSON.stringify(row.settings.program ? row.settings : portableTask(row.settings))
    )
    const digest = await crypto.subtle.digest('SHA-256', bytes)
    row.hash = Array.from(new Uint8Array(digest), (n) => n.toString(16).padStart(2, '0')).join('')
  }
  const filters = {
    category: 'Fähigkeit',
    status: 'Verfügbarkeit',
    environment: 'Umgebung',
    language: 'Sprache',
    difficulty: 'Schwierigkeit',
    duration: 'Dauer',
    origin: 'Herkunft',
  }
  function options(rows, key) {
    if (key === 'difficulty') return [1, 2, 3, 4, 5].map((i) => [String(i), i + ' / 5'])
    if (key === 'duration')
      return [
        ['short', 'Bis 60 s'],
        ['medium', '61–120 s'],
        ['long', 'Über 120 s'],
        ['unknown', 'Unbekannt'],
      ]
    const values = rows.flatMap((row) => (key === 'language' ? row.languages : row[key]))
    return [...new Set(values)].sort((a, b) => a.localeCompare(b, 'de')).map((v) => [v, v])
  }
  function detail(parent, label, value) {
    parent.append(el('dt', '', label), el('dd', '', value))
  }
  function code(parent, label, text, open = false) {
    const details = el('details'),
      block = el('pre', '', text)
    block.tabIndex = 0
    details.open = open
    details.append(el('summary', '', label), block)
    parent.append(details)
  }
  function preview(drawer, row, edit, importing = false) {
    const s = row.settings
    const top = el('div', 'libLine libDrawerTop')
    const close = button('Schließen', () => drawer.close())
    top.append(importing ? el('strong', '', 'Import prüfen') : statusTag(row), close)
    const heading = el('h2', '', row.name)
    heading.id = 'libPreviewTitle'
    drawer.setAttribute('aria-labelledby', heading.id)
    drawer.replaceChildren(top, heading, el('p', '', row.pass || row.summary))
    const facts = el('dl')
    drawer.append(facts)
    detail(facts, 'Fähigkeit', row.category)
    detail(facts, 'Umgebung', [row.environment, ...row.languages].join(' · '))
    if (s) {
      detail(
        facts,
        'Voraussetzungen',
        row.requires?.join(', ') || 'Docker mit isoliertem Runner, Modellzugang'
      )
      detail(facts, 'Agentenzeit', duration(row) + ', ' + libraryTime(s.wall_s) + ' pro Variante')
      detail(facts, 'Messkriterien', row.criteria?.join(', ') || row.pass)
      detail(
        facts,
        'Prüfung',
        s.program
          ? 'Private Referenzprüfung in Docker vor jeder Freigabe. Einzelvergleich ohne Serien oder Export.'
          : s.ram_kib
            ? '60 Sekunden Bild und Ton. Jede Sekunde braucht einen Bildwechsel und eine Signalspanne von mindestens 256. Die Gestaltung bewertest du selbst.'
            : 'Isolierte JavaScript-Funktion. Jede Abweichung vom erwarteten JSON zählt als Fehler.'
      )
      if (row.status === 'Simulation')
        detail(
          facts,
          'Grenze',
          'Eine Funktion simuliert die Logik. Es wird kein Werkzeug aufgerufen und kein externer Zustand geprüft.'
        )
      if (s.code_review)
        detail(
          facts,
          'Zusatzbewertung',
          s.code_review.provider + ' · ' + s.code_review.model + ' · getrennt von der technischen Prüfung'
        )
      detail(
        facts,
        'Herkunft',
        importing ? 'Lokale Datei' : row.origin + (row.topic ? ' · ' + row.topic : '')
      )
      if (row.id) detail(facts, 'Aufgaben-ID', row.id)
      detail(facts, 'Vorlagenrevision', row.hash ? 'SHA-256 ' + row.hash : 'Unbekannt')
      detail(facts, 'Lizenz', 'Keine Lizenzangabe in der Vorlage. Rechte vor Weitergabe prüfen.')
      detail(
        facts,
        'Vorwissen',
        row.id
          ? 'Öffentliche Übungsfälle können einem Modell bekannt sein.'
          : 'Unbekannt. Prüfe, wer diese Fälle schon kennt.'
      )
      if (!s.ram_kib && !s.program)
        code(drawer, 'Beispieleingabe und Sollwert', JSON.stringify(row.tests[0], null, 2), true)
      code(drawer, 'Aufgabe', s.task, importing)
      code(drawer, s.program ? 'Sichtbares Beispiel' : 'Startcode · ' + s.function + '()', s.source)
      code(drawer, 'Alle Prüfungen', s.checks)
      if (s.code_review) code(drawer, 'Bewertungsregeln', s.code_review.guidelines.join('\n'))
    } else {
      detail(facts, 'Prüfstand', row.stage + ' · 16.12.2026 · externe Quelle')
      detail(facts, 'Integrationshürde', row.blocker)
      detail(facts, 'Lizenz', row.license)
      detail(facts, 'Vorwissen', row.exposure)
      detail(
        facts,
        'Lokaler Status',
        'Keine lokale Ausführung oder Wertung. Laufzeit und Aufgabenrevision sind hier nicht festgelegt.'
      )
    }
    if (row.url && row.url.startsWith('https://')) {
      const source = el('a', '', s ? 'Quelle der Adaption ↗' : 'Originalquelle öffnen ↗')
      source.href = row.url
      source.target = '_blank'
      source.rel = 'noopener noreferrer'
      drawer.append(source)
    }
    if (s) {
      const actions = el('div', 'libLine libDrawerFoot')
      if (!importing && !s.program) {
        drawer.append(
          el(
            'p',
            'libHint',
            'Die JSON-Datei enthält Aufgabe, Startcode und alle Prüfungen. Vor dem Teilen auf private Inhalte prüfen.'
          )
        )
        actions.append(
          button('JSON herunterladen', () => {
            const slug = s.name.replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 60)
            downloadJson(portableTask(s), 'paarlauf-' + slug + '.json')
          })
        )
      }
      actions.append(
        button(
          'Im Editor öffnen',
          () => {
            drawer.close()
            edit(s)
          },
          'primary'
        )
      )
      drawer.append(actions)
    }
    drawer.showModal()
    drawer.scrollTop = 0
    close.focus({ preventScroll: true })
  }

  let update,
    editorOpen = false
  function backToPage() {
    if (!editorOpen) return false
    $('#modal').close()
    return true
  }
  async function render(host) {
    const root = el('div', 'libPage')
    host.replaceChildren(root)
    const head = el('div', 'libLine libTitle')
    const intro = el('div')
    intro.append(
      el('h1', '', 'Bibliothek'),
      el('p', 'libHint', 'Finde passende Aufgaben und stelle eine Serie zusammen.')
    )
    const file = el('input')
    file.type = 'file'
    file.hidden = true
    file.accept = '.json,application/json'
    const reload = button('Neu laden', () => update(), 'libLink')
    const metalButton = button('Lichtspur · Mac-GPU', () => openMetal(library))
    const upload = button('Vorlage importieren', () => file.click())
    head.append(
      intro,
      reload,
      file,
      metalButton,
      upload,
      button('Community', () => window.PLShell.go('community'))
    )
    const alert = el('p', 'libAlert')
    alert.setAttribute('role', 'alert')
    const help = el('div', 'libLine libHelp')
    const liveNote = el('span')
    help.append(
      liveNote,
      button('Einrichtung öffnen', () => window.PLShell.go('setup'), 'libLink')
    )
    const panel = el('div', 'libPanel')
    const toolbar = el('div', 'libSearch')
    const search = el('input')
    search.type = 'search'
    search.placeholder = 'Aufgabe, Messwert oder Quelle suchen …'
    search.setAttribute('aria-label', 'Aufgabe suchen')
    toolbar.append(search)
    const advanced = el('details', 'libMore')
    advanced.append(el('summary', '', 'Weitere Filter und Messwerte'))
    const columns = el('div', 'libFields')
    const chips = el('div', 'libLine libChips')
    const fields = {}
    for (const [key, label] of Object.entries(filters)) {
      const field = el('label', '', label)
      const select = el('select')
      fields[key] = select
      field.append(select)
      select.onchange = draw
      if (key === 'category' || key === 'status') toolbar.append(field)
      else columns.append(field)
    }
    const group = el('div', 'libLine libMeasures')
    group.setAttribute('role', 'group')
    group.setAttribute('aria-label', 'Messwerte')
    const metrics = new Set(),
      choices = new Map()
    for (const [key, [label, hint]] of Object.entries(measurementOptions)) {
      const choice = button(label, () => {
        if (metrics.has(key)) metrics.delete(key)
        else metrics.add(key)
        draw()
      })
      choice.title = hint
      choices.set(key, choice)
      group.append(choice)
    }
    const guidance = el('p', 'libHint')
    advanced.append(columns, el('h2', '', 'Messwerte'), group, guidance)
    const clear = button(
      'Alle Filter löschen',
      () => {
        search.value = ''
        for (const field of Object.values(fields)) field.value = ''
        metrics.clear()
        draw()
        search.focus()
      },
      'libLink'
    )
    panel.append(toolbar, advanced, chips)
    const summary = el('div', 'libLine libResults')
    const count = el('strong', '', 'Vorlagen werden geladen …')
    count.setAttribute('role', 'status')
    const add = button('Alle sichtbaren auswählen', () => {
      addVisible(tray, visible)
      sync()
    })
    summary.append(count, add)
    const list = el('div', 'libList')
    const tray = new Set()
    const basket = el('div', 'libTray')
    const selected = el('div', 'libLine libSelected')
    const bottom = el('div', 'libLine')
    const status = el('strong')
    status.setAttribute('role', 'status')
    const empty = button(
      'Auswahl leeren',
      () => {
        tray.clear()
        sync()
        search.focus()
      },
      'libLink'
    )
    const submit = button(
      'Serie vorbereiten →',
      () => window.PLShell.series([...tray].map((r) => r.settings)),
      'primary'
    )
    bottom.append(status, empty, submit)
    basket.append(selected, bottom)
    const drawer = el('dialog', 'libDrawer')
    root.append(head, alert, help, panel, summary, list, basket, drawer)
    host.addEventListener('pl-leave', () => {
      if (drawer.open) drawer.close()
    })
    let rows = [],
      visible = [],
      enabled = false,
      library,
      lastData
    const boxes = new Map()
    search.oninput = draw
    add.disabled = true
    basket.hidden = help.hidden = true
    function edit(settings) {
      setupPair([], settings, enabled)
      if (window.PLShell) return
      editorOpen = true
      $('#modal').addEventListener(
        'close',
        () => {
          editorOpen = false
          update()
        },
        { once: true }
      )
    }
    file.onchange = async () => {
      const f = file.files[0]
      file.value = ''
      if (!f) return
      alert.textContent = ''
      try {
        if (f.size > 256 * 1024) throw Error('Wähle eine JSON-Datei bis 256 KiB.')
        const s = parseTask(await f.text())
        const row = taskRow({ category: 'Import', settings: s })
        await identify(row)
        if (!root.getClientRects().length) return
        preview(
          drawer,
          row,
          (settings) =>
            edit({
              ...settings,
              model: 'sonnet',
              codex_model: 'gpt-6-sol',
              effort: 'medium',
              codex_effort: 'medium',
              wall_s: s.ram_kib ? 300 : 120,
              a: 'direct',
              b: 'direct',
            }),
          true
        )
      } catch (e) {
        alert.textContent = e.message
      }
    }
    function sync() {
      for (const [row, box] of boxes) {
        box.checked = tray.has(row)
        box.disabled = !box.checked && !selectable(row, tray)
        box.closest('article').classList.toggle('libPicked', box.checked)
        box.title = row.settings.program
          ? 'Mit „Anpassen“ als Einzelvergleich öffnen.'
          : box.disabled
            ? tray.size === 64
              ? 'Höchstens 64 Aufgaben pro Serie.'
              : 'Eine gleichwertige Aufgabe ist bereits ausgewählt.'
            : ''
      }
      add.disabled = !visible.some((row) => selectable(row, tray))
      const room = 64 - tray.size
      add.textContent =
        room && visible.filter((row) => selectable(row, tray)).length > room
          ? 'Erste ' + room + ' auswählen'
          : 'Alle sichtbaren auswählen'
      basket.hidden = !tray.size
      status.textContent = tray.size + ' / 64 ausgewählt' + (tray.size === 64 ? ' · Grenze erreicht' : '')
      selected.replaceChildren()
      for (const row of tray) {
        const remove = button(row.name + ' ×', () => {
          const index = [...tray].indexOf(row)
          tray.delete(row)
          sync()
          ;(selected.children[index] || selected.lastElementChild || search).focus({ preventScroll: true })
        })
        remove.setAttribute('aria-label', row.name + ' aus Auswahl entfernen')
        selected.append(remove)
      }
    }
    function card(row) {
      const article = el('article', 'libRow')
      const metal = metalTask(row.settings)
      if (row.settings && !metal) {
        const check = el('input')
        check.type = 'checkbox'
        check.setAttribute('aria-label', row.name + ' auswählen')
        check.onchange = () => {
          if (check.checked && selectable(row, tray)) tray.add(row)
          else tray.delete(row)
          sync()
        }
        boxes.set(row, check)
        const target = el('label', 'libCheck')
        target.append(check)
        article.append(target)
      }
      const info = el('div', 'libInfo')
      const open = () => (metal ? openMetal(library, row.settings.ram_kib) : preview(drawer, row, edit))
      const title = el('h2')
      title.append(button(row.name, open, 'libName'))
      const line = el('div', 'libLine')
      line.append(title, statusTag(row))
      info.append(line)
      if (row.settings && row.summary) info.append(el('p', '', row.summary))
      info.append(el('p', row.settings ? 'libHint' : '', row.pass || row.summary))
      const actions = el('div', 'libLine libActions')
      if (metal) {
        info.append(
          el('p', 'libHint', 'Mac mit Apple Silicon · Metal · ' + libraryTime(row.settings.wall_s))
        )
        actions.append(button('Solo oder Vergleich', open))
      } else if (row.settings) {
        const terms = [
          row.category,
          row.environment,
          duration(row),
          row.difficulty && row.difficulty + '/5',
          row.settings.code_review && 'Bewertung aktiv',
        ].filter(Boolean)
        info.append(
          el('p', 'libHint', terms.join(' · ')),
          el(
            'p',
            'libHint',
            'Docker und Modellzugang · ' + libraryTime(row.settings.wall_s) + ' · ' + revision(row)
          )
        )
        if (row.status === 'Simulation')
          info.append(el('p', 'libHint', 'JavaScript prüft die Logik ohne Werkzeugaufrufe.'))
        actions.append(
          button('Details', open, 'libLink'),
          button('Anpassen', () => edit(row.settings))
        )
      } else {
        info.append(
          el('p', 'libHint', row.category + ' · ' + row.environment + ' · ' + row.stage),
          el('p', 'libHint', row.blocker)
        )
        actions.append(button('Quelle prüfen', open))
      }
      article.append(info, actions)
      return article
    }

    function draw() {
      const state = { query: search.value, metrics: [...metrics] }
      for (const [key, field] of Object.entries(fields)) state[key] = field.value
      visible = rows.filter((row) => matches(row, state))
      chips.replaceChildren()
      function chip(text, reset) {
        const remove = button(text + ' ×', () => {
          reset()
          draw()
          search.focus({ preventScroll: true })
        })
        remove.setAttribute('aria-label', 'Filter entfernen · ' + text)
        chips.append(remove)
      }
      if (state.query.trim())
        chip(state.query.trim(), () => {
          search.value = ''
        })
      for (const [key, field] of Object.entries(fields)) {
        if (field.value)
          chip(filters[key] + ' · ' + field.selectedOptions[0].text, () => {
            field.value = ''
          })
      }
      for (const [key, choice] of choices) choice.setAttribute('aria-pressed', String(metrics.has(key)))
      for (const key of metrics) chip(measurementOptions[key][0], () => metrics.delete(key))
      if (chips.childElementCount) chips.append(clear)
      guidance.textContent = metrics.size
        ? [...metrics].map((key) => measurementOptions[key][1]).join(' ')
        : 'Nur Vorlagen mit allen gewählten Messwerten bleiben sichtbar. Die Dauer ist eine Schätzung pro Variante.'
      const available = visible.filter((row) => row.settings).length
      count.textContent = available + ' Aufgaben · ' + (visible.length - available) + ' externe Quellen'
      boxes.clear()
      list.replaceChildren(...visible.map(card))
      if (!visible.length) {
        list.append(
          el(
            'p',
            'libEmpty',
            'Keine Treffer. Entferne einen Filter. Externe Quellen haben keine lokalen Messwerte und eigene Kopien keine Schwierigkeit.'
          )
        )
      }
      sync()
    }

    update = async () => {
      if (reload.disabled) return
      reload.disabled = true
      alert.textContent = ''
      try {
        const data = await api('live/library', {})
        const snapshot = JSON.stringify(data)
        if (snapshot === lastData) return
        const catalogRows = catalog(data)
        await Promise.all(catalogRows.map(identify))
        if (!root.isConnected) return
        lastData = snapshot
        library = data
        enabled = data.enabled
        liveNote.textContent = enabled
          ? 'Lichtspur läuft mit Metal auf der Mac-GPU. Für die anderen Aufgaben brauchst du Docker.'
          : 'Entwürfe sind möglich. Für Live-Läufe Paarlauf mit „python3 -m paarlauf ui --library“ starten.'
        help.hidden = false
        rows = catalogRows
        const old = [...tray]
        tray.clear()
        for (const row of old) {
          const exact = rows.find(
            (candidate) =>
              candidate.id === row.id && JSON.stringify(candidate.settings) === JSON.stringify(row.settings)
          )
          if (exact) tray.add(exact)
        }
        if (tray.size < old.length)
          alert.textContent =
            'Geänderte oder fehlende Vorlagen wurden aus der Auswahl entfernt. Bitte erneut prüfen.'
        for (const [key, field] of Object.entries(fields)) {
          const value = field.value
          field.replaceChildren(
            new Option('Alle', ''),
            ...options(rows, key).map(([v, label]) => new Option(label, v))
          )
          field.value = value
          if (!field.value) field.value = ''
        }
        draw()
      } catch (e) {
        if (!rows.length) count.textContent = 'Bibliothek nicht verfügbar'
        alert.textContent = e.message
      } finally {
        reload.disabled = false
      }
    }
    return update()
  }
  return { catalog, matches, selectable, addVisible, render, refresh: () => update?.(), backToPage }
})()
if (typeof module !== 'undefined')
  module.exports = { measurementsFor, matchesTemplate, portableTask, parseTask, libraryPage }
else {
  window.PLLibraryPage = libraryPage
  $('#library').onclick = () => {
    libraryFilters = { query: '', category: '', difficulty: '', selected: [] }
    openLibrary()
  }
}
