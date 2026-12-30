const test = require('node:test')
const assert = require('node:assert/strict')
const {
  taskBoard,
  singleBoard,
  previousSeries,
  compareBoards,
  seriesTotals,
} = require('../paarlauf/web/leaderboard.js')

function fixture(prefix = '') {
  const contenders = ['low', 'high'].map((effort) => ({
    cli: 'codex',
    model: 'test',
    workflow: 'direct',
    effort,
  }))
  const series = {
    id: 'a',
    signature: 'reference',
    state: 'done',
    tasks: ['Increment', 'Decrement'],
    repeats: 2,
    contenders,
    queue: [],
  }
  const index = new Map()
  for (const [task, name] of series.tasks.entries())
    for (const round of [1, 2]) {
      const id = prefix + task + '-' + round
      series.queue.push({ id, task, round, state: 'done', order: ['B', 'A'] })
      const slots = ['B', 'A'].map((variant_id) => ({ variant_id, id: variant_id + '1' }))
      const variants = contenders.map((v, i) => ({
        id: i ? 'B' : 'A',
        cli: 'codex 1',
        model: v.model,
        workflow: v.workflow,
        config: 'effort-' + v.effort,
        accepted: task || i || round === 1 ? 1 : 0,
        planned: 1,
        started: 1,
        by_status: { completed: 1, failed: 0, timeout: 0, cancelled: 0 },
        work_s: i ? 9 : round * 2,
        work_usd: null,
        judge_usd: 0,
        defects_samples: 1,
        defects_total: 0,
      }))
      const report = {
        study_id: id,
        task_id: name,
        origin: 'local',
        complete: true,
        suite: 'agent-function-v1',
        base: 'revision',
        variants,
      }
      const conditions = {
        seed: round,
        prompt: name,
        rubric: 'rules',
        hidden_checks: 'hidden',
        environment: 'docker-image',
        accounting: 'tokens',
      }
      const plan = { ...report, slots, conditions, budget: { tokens: 100 } }
      const attempts = variants.map((v) => ({
        slot_id: v.id + '1',
        status: 'completed',
        elapsed_s: v.work_s,
        tokens: 10,
        quality: { status: 'done', score: 85 },
        evaluation: { provider: 'codex' },
      }))
      index.set(id, { source: 'live', report, plan, attempts })
    }
  return { series, index }
}

test('tasks stay separate and repeated slots expose full coverage, spread and unknown prices', () => {
  const { series, index } = fixture()
  const board = taskBoard(series, 0, index),
    [a, b] = board.rows
  assert.ok(board.comparable)
  assert.deepEqual([a.accepted, b.accepted], [1, 2])
  assert.equal(taskBoard(series, 1, index).rows[0].accepted, 2)
  assert.deepEqual([a.median, a.min, a.max], [3, 2, 4])
  assert.equal(a.tokens, 20)
  assert.equal(a.usd, null)
  assert.equal(a.judgeUsd, 0)
  assert.equal(a.grade, 85)
  assert.equal(a.completed, 2)
  assert.equal(a.planned, 2)
})

test('incomplete or failed slots preserve planned denominator and suppress decision and regression', () => {
  const { series, index } = fixture(),
    original = taskBoard(series, 0, index)
  index.delete('0-2')
  const board = taskBoard(series, 0, index)
  assert.equal(board.rows[0].planned, 2)
  assert.equal(board.rows[0].completed, 1)
  assert.equal(board.rows[0].tokens, null)
  assert.equal(board.rows[0].grade, null)
  assert.equal(board.comparable, false)
  assert.equal(compareBoards(board, original), null)
  const other = fixture()
  other.index.get('0-1').report.variants[0].by_status = { completed: 0, timeout: 1 }
  assert.equal(taskBoard(other.series, 0, other.index).comparable, false)
})

test('incompatible conditions, model conflicts or reused evidence cannot be ranked', () => {
  for (const change of [
    (s, r) => (r.plan.conditions.environment = 'different'),
    (s, r) => (r.plan.budget.tokens = 500),
    (s, r) => (r.report.variants[1].cli = 'codex 2'),
    (s, r) => (r.attempts[1].evaluation = { model_conflict: true }),
    (s, r) => (r.attempts[0].evaluation.provider = 'claude-code'),
    (s, r) => (r.attempts = []),
    (s, r) => (s.queue[1].id = s.queue[0].id),
    (s, r) => (r.report.variants[1].model = 'other'),
    (s, r) => (r.source = 'store'),
  ]) {
    const { series, index } = fixture()
    change(series, index.get('0-2'))
    assert.equal(taskBoard(series, 0, index).comparable, false)
  }
})

test('previous identical series and regression deltas require fresh compatible evidence', () => {
  const { series, index } = fixture(),
    old = fixture('prior-'),
    previous = { ...old.series, id: 'older' }
  const history = [series, { ...series, id: 'other', signature: 'x' }, previous]
  assert.equal(previousSeries(history, series), previous)
  assert.equal(previousSeries(history, previous), undefined)
  const prior = taskBoard(previous, 0, old.index)
  assert.equal(compareBoards(prior, prior), null)
  index.get('0-1').report.variants[1].accepted = 0
  const delta = compareBoards(taskBoard(series, 0, index), prior)
  assert.equal(delta[1].points, -50)
  assert.equal(delta[0].points, 0)
  for (const item of index.values()) item.plan.conditions.environment = 'different'
  assert.equal(compareBoards(taskBoard(series, 0, index), prior), null)
})

test('review model drift hides scores but preserves objective checks and native measurements', () => {
  const { series, index } = fixture()
  for (const [id, study] of index) {
    for (const a of study.attempts) {
      a.quality.delivered_model = id === '0-2' ? 'other' : 'first'
      a.evaluation.ram = {
        binary_bytes: 10,
        render_ns: 30,
        peak_rss_kib: 100,
        cpu_us: id === '0-2' ? 200 : 100,
      }
    }
  }
  const board = taskBoard(series, 0, index)
  assert.ok(board.comparable)
  assert.equal(board.rows[0].grade, null)
  assert.equal(board.rows[0].cpuUs, 150)
  assert.equal(board.rows[1].binaryBytes, 10)
  assert.equal(taskBoard(series, 1, index).rows[0].grade, 85)
})

test('two completed attempts for one slot cannot cover the untested second slot', () => {
  const { index } = fixture()
  const item = index.get('0-1')
  const a = item.report.variants[0]
  a.planned = 2
  a.by_status.completed = 2
  item.plan.slots.push({ id: 'A2', variant_id: 'A' })
  item.attempts.push({ ...item.attempts[0] })
  const board = singleBoard(item)
  assert.equal(board.rows[0].completed, 1)
  assert.equal(board.comparable, false)
})

test('single aggregate reports preserve unknown spread and fail closed for recommendations', () => {
  const report = require('../docs/report.example.json')
  const board = singleBoard({ source: 'store', report })
  assert.equal(board.comparable, false)
  assert.equal(board.rows[1].usd, 2.2)
  assert.equal(board.rows[1].median, null)
  assert.equal(board.rows[1].tokens, null)
})

test('series totals keep variant order and count rejected, disrupted and pending slots separately', () => {
  const { series, index } = fixture()
  const boards = () => series.tasks.map((_, i) => taskBoard(series, i, index))
  for (const item of index.values()) item.report.variants[1].work_usd = 0.25
  const [a, b] = seriesTotals(boards())
  assert.deepEqual(
    [a.id, a.accepted, a.planned, a.rejected, a.problems, a.workSeconds, a.usd],
    ['A', 3, 4, 1, 0, 12, null]
  )
  assert.deepEqual(
    [b.id, b.accepted, b.planned, b.rejected, b.problems, b.workSeconds, b.usd],
    ['B', 4, 4, 0, 0, 36, 1]
  )
  index.delete('1-1')
  const item = index.get('1-2')
  item.report.variants[1].by_status = { timeout: 1 }
  item.report.variants[1].accepted = 0
  item.attempts[1].status = 'timeout'
  const row = seriesTotals(boards())[1]
  assert.deepEqual(
    [row.accepted, row.planned, row.completed, row.rejected, row.problems, row.workSeconds, row.usd],
    [2, 4, 2, 0, 1, null, null]
  )
  item.plan.conditions.prompt = 'different'
  item.attempts[0].evaluation.model_conflict = true
  assert.equal(seriesTotals(boards()), null)
})

test('a timed-out provider without a served model still contributes to coverage, but drift is incompatible', () => {
  const { series, index } = fixture()
  const first = index.get('0-1'),
    next = index.get('0-2')
  first.attempts[1].evaluation.models = ['m1']
  next.attempts[1].evaluation.models = ['m2']
  assert.ok(taskBoard(series, 0, index).incompatible)
  next.attempts[1].status = 'timeout'
  delete next.attempts[1].evaluation.models
  next.report.variants[1].by_status = { timeout: 1 }
  next.report.variants[1].accepted = 0
  series.queue.find((j) => j.id === '0-2').state = 'failed'
  const board = taskBoard(series, 0, index)
  assert.equal(board.incompatible, false)
  assert.equal(board.comparable, false)
  assert.equal(board.rows[1].problems, 1)
  assert.equal(board.rows[1].accepted, 1)
  next.plan.conditions.prompt = 'different'
  next.report.complete = false
  assert.ok(taskBoard(series, 0, index).incompatible)
})

test('Wilson boundaries, paired time differences and robust outlier flags', () => {
  const { wilson, describe } = require('../paarlauf/web/leaderboard.js')
  assert.equal(wilson(0, 0), null)
  assert.ok(Math.abs(wilson(0, 10)[1] - 0.2775) < 0.001)
  assert.equal(wilson(10, 10)[1], 1)
  assert.deepEqual(describe([1, 1, 1, 1, 1, 80]).outliers, [5])
  assert.equal(describe([7]).interval, null)
  assert.deepEqual(describe([7, 7]).interval, [7, 7])
  assert.ok(Math.abs(describe([1, 2, 3]).interval[0] + 0.484) < 0.002)
})

function pairedStudy() {
  const item = fixture().index.get('0-1')
  item.plan.slots = []
  item.attempts = []
  for (const [i, v] of item.report.variants.entries()) {
    Object.assign(v, {
      planned: 10,
      started: 10,
      accepted: i ? 0 : 10,
      attempts: 10,
      by_status: { completed: 10 },
    })
    for (let n = 1; n <= 10; n++) {
      const id = v.id + n
      item.plan.slots.push({ variant_id: v.id, id, repetition: n })
      item.attempts.unshift({
        slot_id: id,
        status: 'completed',
        accepted: !i,
        elapsed_s: n + 3 - i,
        tokens: 20,
        cost_usd: 1 + i,
        defects: i,
        attempt_no: 1,
      })
    }
  }
  return item
}
test('pair by repetition regardless of order, with recommendations only for complete real evidence', () => {
  const item = pairedStudy()
  const [pair] = singleBoard(item).pairs
  assert.equal(pair.n, 10)
  assert.deepEqual(pair.metrics.elapsed_s.delta.interval, [-1, -1])
  assert.equal(pair.metrics.elapsed_s.favors, 'B')
  assert.equal(pair.metrics.cost_usd.favors, 'A')
  assert.equal(pair.metrics.defects.favors, 'A')
  assert.equal(pair.acceptance.favors, 'A')
  assert.equal(pair.efficiency[1].tokens, null)
  assert.equal(pair.efficiency[0].tokens, 20)
  item.report.origin = 'synthetic'
  assert.equal(singleBoard(item).pairs[0].metrics.elapsed_s.favors, null)
  item.report.origin = 'local'
  item.attempts.pop()
  const [partial] = singleBoard(item).pairs
  assert.equal(partial.n, 9)
  assert.equal(partial.acceptance.favors, null)
  assert.equal(partial.metrics.elapsed_s.favors, null)
})
test('retries charge both attempts, missing measurements exclude only the affected metric pair', () => {
  const item = pairedStudy()
  const a = item.attempts.find((a) => a.slot_id === 'A1')
  a.attempt_no = 2
  item.attempts.push({
    ...a,
    attempt_no: 1,
    elapsed_s: 10,
    status: 'timeout',
    accepted: null,
    cost_usd: null,
  })
  const [pair] = singleBoard(item).pairs
  assert.equal(pair.metrics.cost_usd.n, 9)
  assert.equal(pair.metrics.cost_usd.favors, null)
  assert.equal(pair.metrics.elapsed_s.n, 10)
  assert.equal(pair.metrics.elapsed_s.delta.mean, -2)
  assert.equal(pair.efficiency[0].cost_usd, null)
  assert.equal(pair.efficiency[0].tokens, 22)
  item.attempts[0].evaluation = { model_conflict: true }
  assert.deepEqual(singleBoard(item).pairs, [])
})

test('reliability counts disrupted rounds even after recovery and separates technical rejection', () => {
  const item = pairedStudy()
  const a = item.attempts.find((r) => r.slot_id === 'A1')
  a.attempt_no = 2
  item.attempts.push({ ...a, status: 'timeout', attempt_no: 1, accepted: null })
  const [pair] = singleBoard(item).pairs
  assert.deepEqual(
    pair.reliability.map((r) => r.passed),
    [9, 10]
  )
  assert.equal(pair.reliability[1].interval[1], 1)
  assert.deepEqual(pair.acceptance.outcomes, { both: 0, left: 10, right: 0, neither: 0 })
  assert.deepEqual(pair.acceptance.undisrupted, { both: 0, left: 9, right: 0, neither: 0 })
  assert.equal(pair.metrics.elapsed_s.favors, null)
  item.attempts.find((r) => r.slot_id === 'B3').accepted = true
  item.attempts.find((r) => r.slot_id === 'A5').accepted = false
  item.attempts.find((r) => r.slot_id === 'B5').accepted = true
  item.attempts.find((r) => r.slot_id === 'A6').accepted = false
  assert.deepEqual(singleBoard(item).pairs[0].acceptance.outcomes, {
    both: 1,
    left: 7,
    right: 1,
    neither: 1,
  })
})

test('changing request diagnostics makes timings incomparable', () => {
  const { series, index } = fixture()
  index.get('0-1').plan.conditions.environment += ' claude-analyzer-v1'
  const board = taskBoard(series, 0, index)
  assert.equal(board.comparable, false)
  assert.equal(board.analyzerDrift, true)
  assert.equal(board.incompatible, true)
})

test('describe observed separation without counting lost rounds or declaring winners', () => {
  const { separation } = require('../paarlauf/web/leaderboard.js')
  const outcomes = { both: 0, left: 0, right: 0, neither: 0 }
  assert.equal(separation(outcomes), '')
  assert.match(separation({ ...outcomes, both: 4 }), /alle bestanden/)
  assert.match(separation({ ...outcomes, neither: 4 }), /alle gescheitert/)
  assert.match(separation({ ...outcomes, both: 1, neither: 2 }), /gleiches Urteil/)
  assert.match(separation({ ...outcomes, left: 2, right: 3, both: 1 }), /5 von 6/)
})
