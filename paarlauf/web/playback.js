'use strict'

// Only decode the fixed-size capture. The player never executes submitted code.
const videoBytes = 128 * 72 * 3 * 900,
  audioSamples = 720000
const metalGuide =
  '<h3>Lichtspur · Apple Metal</h3>' +
  '<p>Das Modell beschreibt Bild und Ton mit Formeln. Das Größenlimit zählt alle UTF-8-Bytes des Quelltexts einschließlich Leerzeichen und Kommentaren. Paarlauf prüft die Formeln und übersetzt sie in einen Metal-Shader.</p>' +
  '<p>Die Mac-GPU berechnet dreimal je 60 Sekunden Bild und Ton. 4 × 4 Abtastpunkte pro Pixel ergeben 900 Bilder mit 128 × 72 Pixeln bei 15 Bildern/s. Die Tonspur hat 12.000 Abtastwerte pro Sekunde.</p>' +
  '<p>Die Renderzeit reicht vom Start des Durchlaufs bis zur fertigen Aufnahme. Die GPU-Zeit summiert die Ausführungszeiten der Metal-Befehle. Beide Werte sind Mediane aus drei Durchläufen. Der Shader-Build wird separat gemessen.</p>' +
  '<p>Paarlauf prüft die letzte Aufnahme. In jeder Sekunde muss sich das Bild ändern und die Spannweite des 16-Bit-Tonsignals mindestens 256 betragen. Wie gut Bild und Ton zusammenpassen, beurteilst du beim Abspielen.</p>'
function ramPanel(pair) {
  const panel = $('#ramPanel')
  const rows = pair.map((v) => current.attempts?.find((r) => r.slot_id === v.id + '1'))
  const native = current.report.suite === 'ram-native-v1'
  const metal = metalDemo(current.report)
  const clips = [],
    measurements = [],
    resources = []
  const ms = (ns) => (ns == null ? '–' : num(ns / 1e6, 2) + ' ms')
  const result = (b) => (b == null ? 'ungeprüft' : b ? 'ja' : 'nein')
  panel.innerHTML =
    '<div class="row"><h2>' +
    (metal ? 'Lichtspur · Apple Metal' : 'Bild und Musik') +
    ' · 60 s</h2><span class="spacer"></span><button id="watch" class="primary" hidden></button></div>' +
    '<p class="small">' +
    (metal
      ? 'Mac-GPU · 16 Abtastpunkte pro Pixel · Renderzeit als Median aus drei Durchläufen'
      : native
        ? 'Eine CPU · 900 Bilder mit Ton · Median aus drei Läufen inkl. Programmstart und Ausgabe'
        : 'JavaScript im RAM') +
    ' · 128 × 72 Pixel · 15 Bilder/s · 12 kHz Mono. Die Prüfung misst technische Signale. Dramaturgie und Synchronität bewertest du selbst.</p>'
  for (const [i, row] of rows.entries()) {
    const data = row?.evaluation?.ram
    if (!data) continue
    if (native || metal) {
      if (metal)
        resources.push([
          pair[i].id,
          data.device ?? '–',
          ms(data.gpu_ns),
          data.buffer_bytes == null ? '–' : num(data.buffer_bytes) + ' B',
        ])
      else if (data.binary_bytes != null)
        resources.push([
          pair[i].id,
          num(data.binary_bytes) + ' B',
          ms(data.cpu_us * 1000),
          data.peak_rss_kib ? num(data.peak_rss_kib) + ' KiB' : '–',
        ])
      measurements.push([
        pair[i].id,
        metal ? 'Metal' : (techNames[data.language] ?? '–'),
        num(data.bytes) + ' / ' + num(data.limit) + ' B',
        ms(data.build_ns),
        ms(data.render_ns),
        data.render_ns ? ms(data.min_ns) + ' – ' + ms(data.max_ns) : '–',
        data.render_ns ? num(900 / (data.render_ns / 1e9)) + ' Bilder/s' : '–',
        result(data.movement),
        result(data.sound),
      ])
    } else {
      const line = document.createElement('p')
      line.textContent =
        pair[i].id +
        ' · ' +
        num(data.bytes) +
        ' / ' +
        num(data.limit) +
        ' Bytes · Bildänderung ' +
        result(data.movement) +
        ' · Tonsignal ' +
        result(data.sound) +
        ' · Prüfzeit ' +
        seconds(data.seconds)
      panel.append(line)
    }
    if (data.capture) {
      const clip = { slot: row.slot_id, id: pair[i].id, name: label(pair[i]) }
      if (current.source === 'live') clips.push(clip)
      else {
        const side = window.PLEvidence?.selectAttempt(current, 1, pair[i].id)
        if (side?.capture) clips.push({ ...clip, evidence: { ...side.request, name: 'capture.bin' } })
      }
    }
  }
  if (measurements.length)
    panel.insertAdjacentHTML(
      'beforeend',
      table(
        metal ? 'Renderleistung' : 'Native Leistung',
        [
          'Variante',
          metal ? 'Renderer' : 'Sprache',
          metal ? 'Quelltext / Limit' : 'Objektdatei',
          metal ? 'Shader-Build' : 'Bauzeit',
          'Renderzeit',
          'Min. – Max.',
          'Durchsatz',
          'Bewegung',
          'Ton',
        ],
        measurements
      )
    )
  if (resources.length)
    panel.insertAdjacentHTML(
      'beforeend',
      table(
        'Ressourcenverbrauch',
        metal
          ? ['Variante', 'GPU', 'GPU-Zeit · Median', 'Metal-Puffer']
          : ['Variante', 'Binary inkl. Aufnahmeprogramm', 'CPU-Zeit · Median', 'Speicherspitze · RSS'],
        resources
      ) +
        (metal
          ? '<p class="small">Die Renderzeit enthält auch die Übergabe an die GPU und das Warten auf die fertige Aufnahme. Die GPU-Zeit misst nur die Ausführung auf der GPU. Die Puffergröße erfasst ausschließlich den für Bild und Ton reservierten Metal-Speicher.</p>'
          : '<p class="small">Das Größenlimit gilt für die Objektdatei. CPU-Zeit und maximaler residenter Speicher beziehen sich auf das fertige Programm in drei Durchläufen.</p>')
    )
  if (clips.length) {
    const button = $('#watch')
    button.hidden = false
    button.textContent = clips.length === 2 ? 'Aufnahmen vergleichen' : 'Aufnahme ansehen'
    button.onclick = () => watchClips(current.report.study_id, clips)
  }
}
async function watchClips(id, clips) {
  showModal(
    'Bild und Musik',
    '<div id="player"><div id="screens"></div>' +
      '<p id="loadInfo">Lokale Aufnahmen werden geprüft …</p>' +
      '<div class="row" id="controls" hidden><button id="toggle" class="primary">Abspielen</button>' +
      '<input aria-label="Zeit" type="range" min="0" max="60" step="0.05" value="0" id="seek">' +
      '<output id="elapsed">0 / 60 s</output><select id="track" aria-label="Tonspur"><option value="">Stumm</option></select></div>' +
      '<p class="small">Generierte Aufnahmen können Lichtblitze oder laute Töne enthalten. Die Wiedergabe beginnt stumm.</p></div>'
  )
  const player = $('#player'),
    seek = $('#seek'),
    track = $('#track'),
    toggle = $('#toggle'),
    elapsed = $('#elapsed')
  const cancel = new AbortController()
  let context,
    playing = false,
    offset = 0,
    start = 0,
    raf,
    last = -1
  const stop = () => {
    cancelAnimationFrame(raf)
    for (const clip of clips) {
      clip.node?.stop()
      clip.node = null
    }
    playing = false
    toggle.textContent = 'Abspielen'
  }
  $('#modal').addEventListener(
    'close',
    () => {
      cancel.abort()
      stop()
      context?.close()
    },
    { once: true }
  )
  function paint(time) {
    const frame = Math.min(899, Math.floor(time * 15))
    seek.value = time
    elapsed.textContent = Math.floor(time) + ' / 60 s'
    if (frame === last) return
    last = frame
    for (const { rgb, ctx, image } of clips) {
      const pixels = image.data
      let pos = frame * 128 * 72 * 3
      for (let j = 0; j < pixels.length; j += 4) {
        pixels[j] = rgb[pos++]
        pixels[j + 1] = rgb[pos++]
        pixels[j + 2] = rgb[pos++]
        pixels[j + 3] = 255
      }
      ctx.putImageData(image, 0, 0)
    }
  }
  function tick() {
    offset = Math.min(60, Math.max(0, context.currentTime - start))
    paint(offset)
    if (offset >= 60) stop()
    else raf = requestAnimationFrame(tick)
  }
  function play() {
    if (offset >= 60) offset = 0
    start = context.currentTime + 0.03 - offset
    for (const clip of clips) {
      clip.node = context.createBufferSource()
      clip.node.buffer = clip.buffer
      clip.node.connect(clip.gain)
      clip.node.start(start + offset, offset)
    }
    playing = true
    toggle.textContent = 'Pause'
    tick()
  }
  try {
    await Promise.all(
      clips.map(async (clip) => {
        const response = await fetch(clip.evidence ? '/api/live/evidence' : '/api/live/capture', {
          method: 'POST',
          signal: cancel.signal,
          headers: {
            Authorization: 'Bearer ' + sessionStorage.getItem(privateKey),
            'Content-Type': 'application/json',
          },
          body: JSON.stringify(clip.evidence ?? { id, slot: clip.slot }),
        })
        if (!response.ok) throw Error()
        const raw = await response.arrayBuffer()
        if (raw.byteLength !== videoBytes + audioSamples * 2) throw Error()
        clip.rgb = new Uint8Array(raw, 0, videoBytes)
        clip.pcm = new Int16Array(raw, videoBytes)
      })
    )
    if (!player.isConnected || cancel.signal.aborted) return
    for (const clip of clips) {
      const box = document.createElement('div'),
        canvas = document.createElement('canvas')
      box.textContent = clip.id + ' · ' + clip.name
      canvas.width = 128
      canvas.height = 72
      box.append(canvas)
      $('#screens').append(box)
      clip.ctx = canvas.getContext('2d')
      clip.image = clip.ctx.createImageData(128, 72)
      track.add(new Option('Ton ' + clip.id, clip.id))
    }
    paint(0)
    $('#loadInfo').hidden = true
    $('#controls').hidden = false
  } catch {
    if (player.isConnected && !cancel.signal.aborted)
      $('#loadInfo').textContent = clips.some((clip) => clip.evidence)
        ? 'Kein eindeutiges Artefakt für diesen Versuch. Aufnahme fehlt oder Prüfsumme stimmt nicht.'
        : 'Aufnahme fehlt oder Prüfsumme stimmt nicht.'
    return
  }
  track.onchange = () => {
    for (const clip of clips) if (clip.gain) clip.gain.gain.value = track.value === clip.id ? 0.18 : 0
  }
  toggle.onclick = async () => {
    if (playing) return stop()
    if (!context) {
      context = new AudioContext()
      for (const clip of clips) {
        clip.buffer = context.createBuffer(1, audioSamples, 12000)
        const dest = clip.buffer.getChannelData(0)
        for (let i = 0; i < dest.length; i++) dest[i] = clip.pcm[i] / 32768
        clip.gain = context.createGain()
        clip.gain.connect(context.destination)
      }
      track.onchange()
    }
    toggle.disabled = true
    await context.resume()
    if (!cancel.signal.aborted) play()
    toggle.disabled = false
  }
  seek.oninput = () => {
    const resume = playing
    stop()
    offset = +seek.value
    paint(offset)
    if (resume && offset < 60) play()
  }
}
