'use strict'

// Only decode the fixed-size capture. The player never executes submitted code.
const videoBytes = 128 * 72 * 3 * 900,
  audioSamples = 720000
function ramPanel(pair) {
  const panel = $('#ramPanel')
  const rows = pair.map((v) => current.attempts?.find((r) => r.slot_id === v.id + '1'))
  const native = current.report.suite === 'ram-native-v1'
  const clips = [],
    measurements = [],
    resources = []
  const ms = (ns) => (ns == null ? '–' : num(ns / 1e6, 2) + ' ms')
  const result = (b) => (b == null ? 'ungeprüft' : b ? 'ja' : 'nein')
  panel.innerHTML =
    '<div class="row"><h2>Bild und Musik · 60 s</h2><span class="spacer"></span><button id="watch" class="primary" hidden>Aufnahmen vergleichen</button></div>' +
    '<p class="small">' +
    (native
      ? 'Eine CPU · 900 Bilder mit Ton · Median aus drei Läufen inkl. Programmstart und Ausgabe'
      : 'JavaScript im RAM') +
    ' · 128 × 72 Pixel · 15 Bilder/s · 12 kHz Mono. Die Prüfung misst technische Signale. Dramaturgie und Synchronität bewertest du selbst.</p>'
  for (const [i, row] of rows.entries()) {
    const data = row?.evaluation?.ram
    if (!data) continue
    if (native) {
      if (data.binary_bytes != null)
        resources.push([
          pair[i].id,
          num(data.binary_bytes) + ' B',
          ms(data.cpu_us * 1000),
          data.peak_rss_kib ? num(data.peak_rss_kib) + ' KiB' : '–',
        ])
      measurements.push([
        pair[i].id,
        techNames[data.language] ?? '–',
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
    if (data.capture && current.source === 'live')
      clips.push({ slot: row.slot_id, id: pair[i].id, name: label(pair[i]) })
  }
  if (measurements.length)
    panel.insertAdjacentHTML(
      'beforeend',
      table(
        'Native Leistung',
        [
          'Variante',
          'Sprache',
          'Objektdatei',
          'Bauzeit',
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
        ['Variante', 'Binary inkl. Aufnahmeprogramm', 'CPU-Zeit · Median', 'Speicherspitze · RSS'],
        resources
      ) +
        '<p class="small">Das Größenlimit gilt für die Objektdatei. CPU-Zeit und maximaler residenter Speicher beziehen sich auf das fertige Programm in drei Durchläufen.</p>'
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
