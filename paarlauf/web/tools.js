'use strict'

;(() => {
  const request = (method, path, body) => {
    if (!path.startsWith('/api/') || !['GET', 'POST'].includes(method)) throw Error('Ungültige Anfrage.')
    return api(path.slice(5), method === 'GET' ? undefined : (body ?? {}))
  }
  window.PLRequest = request
  $('#tools').onclick = () => {
    showModal('Werkzeuge', '<div id="toolTabs" class="row"></div><div id="toolPanels"></div>')
    const tabs = $('#toolTabs'),
      panels = $('#toolPanels')
    for (const feature of [
      window.PLSetup,
      window.PLHardware,
      window.PLAgentReplay,
      window.PLNights,
      window.PLCommunity,
    ].filter(Boolean)) {
      const button = document.createElement('button'),
        panel = document.createElement('section')
      button.textContent = feature.title
      panel.setAttribute('aria-label', feature.title)
      tabs.append(button)
      panels.append(panel)
      let initialized = false
      button.onclick = async () => {
        for (const tab of tabs.children) tab.setAttribute('aria-pressed', String(tab === button))
        for (const item of panels.children) item.hidden = item !== panel
        if (initialized) return
        initialized = true
        try {
          await feature.render(panel, request)
        } catch (e) {
          panel.textContent = e.message
          initialized = false
        }
      }
    }
    tabs.firstElementChild.click()
  }
})()
