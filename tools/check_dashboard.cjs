'use strict'

// Optional browser acceptance test. Start only a fresh private server and fail closed on dispatch.
const { chromium } = require('playwright')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const assert = require('node:assert/strict')
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'pl-dashboard-'))
const child = spawn(
  'python3',
  ['-m', 'paarlauf', 'ui', '--port', '0', '--no-open', '--workspace', temp, '--library'],
  { stdio: ['ignore', 'pipe', 'inherit'] }
)
const allowed = new Set([
  '/api/live/library',
  '/api/live/series-history',
  '/api/live/series-preview',
  '/api/live/preview',
  '/api/nights/status',
  '/api/nights/list',
  '/api/setup/defaults',
  '/api/open',
  '/api/create',
  '/api/simulate',
  '/api/live/save',
])
async function check(browser, url) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
  const failures = []
  page.setDefaultTimeout(8000)
  const origin = new URL(url).origin
  page.on('pageerror', (e) => failures.push(e.message))
  page.on('response', (r) => {
    if (r.status() >= 400) failures.push(r.status() + ' ' + new URL(r.url()).pathname)
  })
  await page.route('**/*', (route) => {
    const request = route.request(),
      u = new URL(request.url())
    if (u.origin === origin) {
      if (u.pathname === '/api/live/models') return route.fulfill({ json: { models: ['demo-model'] } })
      if (request.method() === 'GET' || allowed.has(u.pathname)) return route.continue()
    }
    failures.push('Unexpected request ' + u.pathname)
    return route.abort()
  })
  const click = (s) => page.locator(s).first().click()
  const visible = (s) => page.locator(s).first().waitFor({ state: 'visible' })
  async function checkPairLabels(rounds, pairs) {
    assert.equal(await page.innerText('#metadata span:nth-child(2)'), rounds)
    assert.equal(await page.innerText('#plSummary .plCards .badge'), pairs)
  }
  async function layout(name) {
    for (const width of [320, 390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 960 })
      const measured = await page.evaluate(() => document.documentElement.scrollWidth)
      assert.ok(measured <= width + 1, name + ' overflows at ' + width)
    }
  }
  await page.goto(url)
  await visible('#plMatrix')
  assert.equal(page.url(), origin + '/')
  await page.getByText('Klassische Ansicht', { exact: true }).click()
  await visible('header #open')
  await page.getByText('Neue Oberfläche', { exact: true }).click()
  await visible('#plMatrix')
  assert.equal(page.url(), origin + '/')
  await click('#plSidebar')
  assert.equal(await page.locator('.plRail').isVisible(), false)
  assert.equal(await page.getAttribute('#plSidebar', 'aria-expanded'), 'false')
  await page.setViewportSize({ width: 390, height: 960 })
  await visible('.plRail')
  await page.setViewportSize({ width: 1440, height: 960 })
  await click('#plSidebar')
  await visible('.plRail')
  await click('#plDemo')
  // Exercise fresh forms only. The existing library checks below bypass setup modes.
  await click('.plTop [data-to=new]')
  await layout('new comparison')
  const mode = async (scope, id) => click(scope + ' .setupModes [data-mode=' + id + ']')
  const advance = (scope) => click(scope + ' .setupForward:visible')
  await click('#simulate')
  await mode('#modal', 'guided')
  await page.selectOption('#modal [name=case]', 'maximum')
  await advance('#modal')
  await page.fill('#modal [name=pairs]', '6')
  await mode('#modal', 'manual')
  assert.equal(await page.inputValue('#modal [name=case]'), 'maximum')
  assert.equal(await page.inputValue('#modal [name=pairs]'), '6')
  await click('#close')
  await click('#new')
  await mode('#modal', 'manual')
  await page.fill('#modal [name=task_id]', 'Beispiel')
  await page.setInputFiles('#modal [name=prompt]', 'examples/plan.v1.json')
  await mode('#modal', 'guided')
  await advance('#modal')
  assert.equal(await page.inputValue('#modal [name=task_id]'), 'Beispiel')
  assert.ok(await page.locator('#modal [name=base]').isVisible())
  await mode('#modal', 'manual')
  assert.match(await page.inputValue('#modal [name=prompt]'), /plan.v1.json$/)
  await click('#close')
  // A mocked authoring model may propose a task but never approve it.
  const programDraft = {
    name: 'Zahl im Terminal',
    task: 'Verdopple eine Zahl.',
    example: { input: '2\n', expected: '4' },
    program: {
      languages: ['c', 'python'],
      limits: { cpus: 1, memory_mib: 256, seconds: 2 },
      reference: { language: 'python', source: 'print(2 * int(input())) # private' },
    },
    checks: [
      { label: 'Negativ', input: '-7\n', expected: '-14', weight: 3 },
      { label: 'Null', input: '0', expected: '0', weight: 1 },
    ],
    guidelines: ['Kurze Funktionen'],
  }
  const drafts = []
  await page.route('**/api/setup/draft', (route) => {
    drafts.push(route.request().postDataJSON())
    const kind = drafts.at(-1).kind
    const draft =
      kind === 'program'
        ? programDraft
        : kind === 'study'
          ? {
              task_id: 'Doppelt',
              task_class: 'feature',
              a: 'Direkt',
              b: 'Review',
              prompt: 'Zahl verdoppeln',
              fixtures: '2',
              rubric: 'Vergleiche das Ergebnis.',
              hidden_checks: '4',
            }
          : kind === 'repository'
            ? {
                task_id: 'double',
                files: ['calc.py'],
                visible: '',
                task: 'Zahl verdoppeln',
                checks: [{ command: 'python3 calc.py 5', expected: '10' }],
              }
            : {
                name: 'Zahl verdoppeln',
                function: 'twice',
                starter: 'function twice(input) {}',
                task: 'Verdopple <b>input</b>.',
                checks: [
                  { input: 2, expected: 4 },
                  { input: -1, expected: -2 },
                ],
                guidelines: ['Keine Seiteneffekte'],
              }
    return route.fulfill({ json: { draft, usage: { tokens: 23 } } })
  })
  await click('#plOwnTask')
  await mode('.plPage-pair', 'ai')
  const writer = '.plPage-pair .aiWriter '
  await page.fill(writer + 'textarea', 'Verdopple eine Zahl')
  await page.selectOption(writer + 'select[name=provider]', 'ollama')
  await visible(writer + 'select[name=draftModel]:enabled')
  await layout('AI writer')
  assert.ok(await page.isDisabled(writer + '.aiGenerate'))
  await click(writer + 'input[type=checkbox]')
  await page.fill(writer + 'textarea', 'Verdopple eine ganze Zahl')
  assert.ok(!(await page.isChecked(writer + 'input[type=checkbox]')))
  await click(writer + 'input[type=checkbox]')
  await click(writer + '.aiGenerate')
  await visible(writer + '.aiApply')
  assert.deepEqual(drafts, [
    {
      kind: 'function',
      description: 'Verdopple eine ganze Zahl',
      provider: 'ollama',
      model: 'demo-model',
      confirm: true,
    },
  ])
  assert.equal(await page.locator(writer + '.aiPreview b').count(), 0)
  assert.equal(await page.inputValue('#pair [name=name]'), '')
  await click(writer + '.aiApply')
  assert.equal(await page.inputValue('#pair [name=name]'), 'Zahl verdoppeln')
  assert.equal(await page.inputValue('#pair [name=task]'), 'Verdopple <b>input</b>.')
  assert.equal(await page.inputValue('#pair [name=guidelines]'), 'Keine Seiteneffekte')
  assert.ok(!(await page.isChecked('#pair [name=gradeCode]')))
  await click('#next')
  await visible('#confirmPage')
  assert.ok(!(await page.isChecked('#confirmPage input[name=confirm]')))
  await click('#back')
  page.once('dialog', (dialog) => dialog.accept())
  await click('.plTop [data-to=new]')
  await click('#plOwnTask')
  await mode('.plPage-pair', 'guided')
  await layout('guided task')
  await page.fill('#pair [name=name]', 'Eigene Funktion')
  await page.fill('#pair [name=task]', 'Gib die Zahl zurück.')
  await page.fill('#pair [name=starter]', 'function solve(x) { return x }')
  await advance('#pair')
  await visible('#settings')
  await advance('#pair')
  const values = page.locator('#pair .setupCase input')
  await values.first().fill('5')
  await click('#next')
  assert.ok(await values.first().isVisible())
  await mode('.plPage-pair', 'manual')
  assert.equal(await values.first().inputValue(), '5')
  await mode('.plPage-pair', 'guided')
  await values.last().fill('5')
  await click('#pair .setupCase button')
  assert.deepEqual(JSON.parse(await page.inputValue('#pair [name=checks]')), [{ input: 5, expected: 5 }])
  await mode('.plPage-pair', 'manual')
  await visible('#taskPage')
  await visible('#comparePage')
  await layout('manual task')
  assert.equal(await page.inputValue('#pair [name=name]'), 'Eigene Funktion')
  await click('#saveCopy')
  await visible('#saved')
  await click('#next')
  await visible('#confirmPage')
  await click('#confirmPage input[name=confirm]')
  await click('#back')
  await mode('.plPage-pair', 'guided')
  assert.deepEqual(JSON.parse(await page.inputValue('#pair [name=checks]')), [{ input: 5, expected: 5 }])
  await click('#next')
  await visible('#confirmPage')
  assert.ok(!(await page.isChecked('#confirmPage input[name=confirm]')))
  await click('#back')
  assert.ok(!(await page.isChecked('#confirmPage input[name=confirm]')))
  page.on('dialog', (dialog) => dialog.accept())
  await click('.plTop [data-to=new]')
  await page.route('**/api/live', (route) =>
    route.fulfill({ json: { repos: ['fixture'], job: null, enabled: true } })
  )
  await page.route('**/api/live/files', (route) =>
    route.fulfill({ json: { files: ['examples/eligible.js'] } })
  )
  await click('#live')
  await mode('.plPage-pair', 'manual')
  await click('#sample')
  await mode('.plPage-pair', 'guided')
  await advance('#pair')
  await visible('#settings')
  await click('#pair .setupBack')
  assert.equal(await page.inputValue('#pair [name=function]'), 'solve')
  await click('.plTop [data-to=new]')
  await click('.plPage-new [data-to=replay]')
  await mode('.arPanel', 'guided')
  await layout('repository task')
  await advance('.arPanel')
  await visible('.arPanel input[placeholder^="40"]')
  await page.fill('.arPanel input[placeholder^="40"]', 'a'.repeat(40))
  await advance('.arPanel')
  await visible('.arPanel .setupCase')
  const checks = page.locator('.arPanel textarea[rows="7"]')
  const examples = await checks.inputValue()
  await checks.fill('[')
  await advance('.arPanel')
  assert.ok(await checks.isVisible())
  await checks.fill(examples)
  const repoCase = page.locator('.arPanel .setupCase')
  await repoCase.getByLabel('Testbefehl').fill('python3 example.py')
  await repoCase.getByLabel('Erwartete Ausgabe').fill('ok')
  await click('.arPanel .setupCase button')
  await advance('.arPanel')
  await visible('.arAgents')
  await mode('.arPanel', 'manual')
  await visible('.arLimits')
  assert.match(await page.inputValue('.arPanel textarea[rows="7"]'), /python3 example.py/)
  assert.equal(await page.inputValue('.arPanel input[placeholder^="40"]'), 'a'.repeat(40))
  const generate = async (scope, description) => {
    await mode(scope, 'ai')
    const box = scope + ' .aiWriter '
    await page.fill(box + 'textarea', description)
    await click(box + 'input[type=checkbox]')
    await click(box + '.aiGenerate')
    await click(box + '.aiApply')
  }
  await generate('.arPanel', 'Verdopple eine Zahl in calc.py')
  assert.equal(await page.inputValue('.arPanel input[placeholder^="40"]'), 'a'.repeat(40))
  assert.equal(JSON.parse(await checks.inputValue())[0].command, 'python3 calc.py 5')
  assert.equal(drafts.at(-1).kind, 'repository')
  await page.unroute('**/api/live')
  await page.unroute('**/api/live/files')
  await click('.plRail [data-to=results]')
  await checkPairLabels('10 gepaarte Runden', '10 Paare')
  await layout('results')
  if (process.env.PAARLAUF_SCREENSHOT) {
    await page.mouse.move(0, 0)
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: process.env.PAARLAUF_SCREENSHOT, animations: 'disabled' })
  }
  await click('#plDifferent')
  assert.equal(await page.locator('.plMatrix button').count(), 4)
  await page.focus('.plMatrix [data-round="2"][data-side="0"]')
  await page.keyboard.press('Enter')
  await visible('#plEvidence h1')
  assert.match(await page.innerText('#plEvidence'), /Exakt 100/)
  await layout('evidence')
  await page.getByText('Code-Diff öffnen', { exact: true }).click()
  await page
    .locator('#modal')
    .getByText(/discount\(total\)/)
    .first()
    .waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  await visible('#diffViews [data-layout=inline][aria-pressed=true]')
  assert.equal(await page.locator('#fileTree').isVisible(), false)
  await layout('diff')
  await visible('#diffViews [data-layout=split][aria-pressed=true]')
  await visible('#fileTree')
  await click('#treeToggle')
  assert.equal(await page.locator('#fileTree').isVisible(), false)
  await click('#treeToggle')
  await click('#diffViews [data-layout=inline]')
  assert.equal(await page.locator('#codeScroll .aligned').count(), 0)
  await click('#diffViews [data-layout=split]')
  await visible('#codeScroll .aligned')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.waitForFunction(() => matchMedia('(max-width:760px)').matches)
  assert.equal(await page.getAttribute('#diffViews [data-layout=split]', 'aria-pressed'), 'true')
  await page.setViewportSize({ width: 1440, height: 960 })
  await page.keyboard.press('Escape')
  await page.goBack()
  await visible('.plMatrix [data-round="2"]:focus')
  assert.ok(await page.isChecked('#plDifferent'))
  await click('#save')
  await page.setViewportSize({ width: 320, height: 550 })
  await page.locator('#modal').evaluate((d) => {
    d.scrollTop = d.scrollHeight
  })
  assert.ok(
    await page.locator('#modal').evaluate((d) => {
      const button = d.querySelector('#close').getBoundingClientRect()
      return (
        button.top >= d.getBoundingClientRect().top && button.bottom <= d.getBoundingClientRect().bottom
      )
    }),
    'The close control should remain reachable at the end of a long preview'
  )
  await page.setViewportSize({ width: 1440, height: 960 })
  const download = page.waitForEvent('download')
  await click('#plDownload')
  const report = JSON.parse(fs.readFileSync(await (await download).path()))
  assert.equal(report.origin, 'synthetic')
  assert.doesNotMatch(
    JSON.stringify(report),
    /solution.js|discount\(|demoEvidence|Authorization|observations/
  )
  await click('#plHistory')
  await layout('history')
  await click('#leaderboard')
  await visible('#lbHistory')
  await layout('leaderboard')
  await click('#close')
  await click('#arena')
  await visible('.arena')
  await layout('arena')
  await click('#close')
  await click('#open')
  await page.setInputFiles('#content input[type=file]', [
    'examples/plan.v1.json',
    'examples/attempts.v1.json',
  ])
  await click('#content form button')
  await visible('#plMatrix')
  await checkPairLabels('1 gepaarte Runde', '1 Paar')
  await page.goBack()
  await visible('#plFilters')
  await click('#open')
  await page.setInputFiles('#content input[type=file]', 'examples/completed.json')
  await click('#content form button')
  await visible('#view aside')
  assert.match(await page.innerText('#view'), /Historische Messung/)
  await page.goBack()
  await visible('#plFilters')
  await page.fill('#plFilters input', 'Rabatt')
  await click('#plList button')
  await visible('#plMatrix')
  await click('.plRail [data-to=runs]')
  await visible('.runPage')
  await layout('runs')
  await page.locator('.runPage').getByText('Benchmark-Nächte', { exact: true }).click()
  await visible('.nightPanel')
  await layout('nights')
  await click('.plRail [data-to=setup]')
  await visible('.plPage-setup h1')
  await layout('setup')
  await click('.plPage-setup [data-to=hardware]')
  await visible('#hwProfile')
  await layout('hardware')
  await click('.plTop [data-to=new]')
  await click('.plSources [data-to=library]')
  const search = page.locator('.libSearch input')
  await visible('.libRow')
  await layout('library')
  await page.locator('.libPage').getByText('Community', { exact: true }).first().click()
  await visible('.communityPanel')
  await layout('community')
  await click('.plRail [data-to=library]')
  await search.fill('MorphDemo')
  await click('.libRow input[type=checkbox]')
  await search.fill('Terminal-Bench')
  assert.equal(await page.locator('.libRow input[type=checkbox]').count(), 0)
  await page.getByText('Serie vorbereiten →').first().click()
  await visible('#sSetup')
  assert.match(await page.innerText('.seriesSteps [aria-current=step]'), /Varianten/)
  assert.match(await page.innerText('#sDifferences'), /Effort/)
  await page.fill('#sSetup input[name=repeats]', '5')
  assert.match(await page.innerText('#sCount'), /10 Slots/)
  await layout('draft')
  await click('#sAdd')
  const last = '#sVariants .seriesVariant:last-child '
  await page.selectOption(last + '[aria-label="Anbieter"]', 'codex')
  await page.fill(last + '[aria-label="Modell-ID"]', 'demo-model')
  const rows = await page
    .locator('#sVariants [aria-label="Effort"]:visible')
    .evaluateAll((els) => els.map((e) => e.getBoundingClientRect().top))
  assert.equal(rows.length, 2)
  assert.equal(rows[0], rows[1], 'Effort controls should line up even with a custom model ID')
  assert.match(await page.innerText('#sDifferences'), /Mehrere Unterschiede/)
  await click(last + 'button')
  await click('#sNext')
  await visible('#seriesConsent')
  await layout('preview')
  assert.match(await page.innerText('.seriesSteps [aria-current=step]'), /Freigabe/)
  assert.ok(!(await page.isChecked('#seriesDiagnostics input')))
  assert.ok(await page.isDisabled('#sStart'))
  await click('#seriesConsent')
  assert.ok(await page.isEnabled('#sStart'))
  await page.goBack()
  await visible('#sSetup')
  assert.equal(await page.inputValue('[name=repeats]'), '5')
  await click('#sNext')
  await visible('#seriesConsent')
  assert.ok(!(await page.isChecked('#seriesConsent')))
  await page.clock.setFixedTime(new Date(Date.now() + 610000))
  await click('#seriesConsent')
  await click('#sStart')
  assert.match(await page.innerText('#plDraftError'), /abgelaufen/)
  assert.ok(await page.isDisabled('#sStart'))
  await click('.plRail [data-to=library]')
  assert.equal(await search.inputValue(), 'Terminal-Bench')
  await search.fill('MorphDemo')
  await page.getByText('Anpassen', { exact: true }).first().click()
  await visible('#pair')
  await layout('single template')
  assert.equal(await page.locator('.plPage-pair .setupModes').count(), 0)
  await click('#next')
  await layout('compare settings')
  await click('#next')
  await visible('#confirmPage')
  await layout('confirm template')
  await click('#confirmPage input[name=confirm]')
  await page.goBack()
  await visible('#comparePage')
  await click('#next')
  await visible('#confirmPage')
  assert.ok(!(await page.isChecked('#confirmPage input[name=confirm]')))
  assert.equal(page.url(), origin + '/')
  // Complete both offline creation paths in the disposable workspace.
  await click('.plTop [data-to=new]')
  await click('#simulate')
  await mode('#modal', 'guided')
  await advance('#modal')
  await page.fill('#modal [name=pairs]', '2')
  await click('#modal button.primary:visible')
  await visible('#plMatrix')
  await checkPairLabels('2 gepaarte Runden', '2 Paare')
  await click('.plTop [data-to=new]')
  await click('#new')
  await generate('#modal', 'Zahlen verdoppeln')
  assert.equal(drafts.at(-1).kind, 'study')
  await page.fill('#modal [data-file=prompt] textarea', 'Verdopple alle Zahlen')
  assert.equal(
    await page.locator('#modal [name=prompt]').evaluate((e) => e.files[0].text()),
    'Verdopple alle Zahlen'
  )
  await mode('#modal', 'guided')
  for (const key of ['base', 'model', 'config', 'cli', 'environment', 'tools', 'accounting']) {
    await page.fill('#modal [name=' + key + ']', 'fixture')
  }
  await advance('#modal')
  assert.equal(await page.inputValue('#modal [name=a]'), 'Direkt')
  assert.equal(await page.inputValue('#modal [name=b]'), 'Review')
  await advance('#modal')
  await page.setInputFiles('#modal [name=fixtures]', 'examples/plan.v1.json')
  assert.equal(await page.locator('#modal .aiFile').count(), 3)
  await click('#modal button.primary:visible')
  await page.locator('#modal').waitFor({ state: 'hidden' })
  await visible('#plMatrix')
  // No code or models may run in this test. Simulate both reference verdicts.
  const proofs = []
  await page.route('**/api/live/program-preview', (route) => {
    const payload = route.request().postDataJSON()
    proofs.push(payload)
    const { program, source, contenders } = payload.task
    const variants = contenders.map((v, i) => ({ ...v, id: 'AB'[i], config: 'server-default' }))
    return route.fulfill({
      json:
        proofs.length === 1
          ? { error: 'mismatch', case: 1 }
          : {
              id: 'fixture',
              checks: 2,
              source,
              variants,
              budget: { wall_s: 60 },
              order: ['A', 'B'],
              program: {
                languages: program.languages,
                limits: program.limits,
                platform: 'linux/arm64',
                points: 4,
                instructions: 'Read stdin.',
              },
            },
    })
  })
  await click('.plTop [data-to=new]')
  await click('#plProgram')
  await visible('.plPage-pair .setupModes')
  await layout('designer')
  assert.equal(await page.innerText('.plRail .brand'), 'Paarlauf')
  await mode('.plPage-pair', 'guided')
  await click('#programSample')
  await advance('#pair')
  await visible('#programEnvironment')
  await page.selectOption('#pair [name=cpus]', '2')
  await advance('#pair')
  await visible('#programCases')
  await click('#programAdd')
  assert.equal(await page.locator('.programCase').count(), 3)
  await click('.programCase:last-child button')
  await advance('#pair')
  await visible('#programModels')
  await advance('#pair')
  await visible('#programConsent')
  await mode('.plPage-pair', 'manual')
  assert.equal(await page.inputValue('#pair [name=cpus]'), '2')
  await generate('.plPage-pair', 'Zahl verdoppeln mit einem Linux-Programm')
  assert.equal(drafts.at(-1).kind, 'program')
  assert.equal(await page.inputValue('[name=reference]'), programDraft.program.reference.source)
  assert.equal(await page.inputValue('[name=cpus]'), '1')
  assert.equal(await page.locator('#programCases .programCase').count(), 2)
  assert.equal(await page.locator('[name=language]:checked').count(), 2)
  assert.ok(!(await page.isChecked('[name=prove]')))
  await layout('program editor')
  for (const [side, provider] of [
    ['A', 'ollama'],
    ['B', 'lmstudio'],
  ]) {
    await page.selectOption('[name=provider' + side + ']', provider)
    await page.selectOption('[name=choice' + side + ']', 'demo-model')
  }
  await click('#saveCopy')
  await visible('#saved')
  await click('.plRail [data-to=library]')
  await search.fill(programDraft.name)
  await visible('.libRow .libName')
  assert.ok(await page.isDisabled('.libRow input[type=checkbox]'))
  await page.getByText('Anpassen', { exact: true }).first().click()
  await visible('#programCases')
  assert.equal(await page.inputValue('[name=reference]'), programDraft.program.reference.source)
  await click('#next')
  await visible('#pairError')
  assert.equal(proofs.length, 0)
  await click('[name=prove]')
  await page.fill('[name=seconds]', '3')
  assert.ok(!(await page.isChecked('[name=prove]')))
  await click('[name=prove]')
  await click('#next')
  await visible('#pairError')
  assert.match(await page.innerText('#pairError'), /Test 1/)
  assert.ok(!(await page.isChecked('[name=prove]')))
  await click('[name=prove]')
  await click('#next')
  await visible('#confirmPage')
  assert.equal(proofs.length, 2)
  assert.equal(proofs[1].confirm, true)
  assert.deepEqual(
    proofs[1].task.contenders.map((c) => c.cli),
    ['ollama', 'lmstudio']
  )
  assert.deepEqual(JSON.parse(proofs[1].task.checks), programDraft.checks)
  assert.match(await page.innerText('#confirmPage'), /4 Punkte/)
  assert.doesNotMatch(await page.innerText('#confirmPage'), /private|Negativ|-14/)
  assert.ok(!(await page.isChecked('#confirmPage [name=confirm]')))
  await click('#back')
  assert.ok(!(await page.isChecked('[name=prove]')))
  assert.deepEqual(failures, [])
}
;(async () => {
  let browser
  try {
    const url = await Promise.race([
      once(child.stdout, 'data').then(([data]) => data.toString().trim()),
      once(child, 'exit').then(() => {
        throw Error('Dashboard exited before startup')
      }),
    ])
    browser = await chromium.launch({ channel: process.env.PAARLAUF_BROWSER_CHANNEL })
    await check(browser, url)
    console.log('Dashboard checks passed')
  } finally {
    child.kill()
    await browser?.close()
    fs.rmSync(temp, { recursive: true, force: true })
  }
})().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
