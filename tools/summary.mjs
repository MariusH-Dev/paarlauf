// Read a single v1 report or an export from "list" with Node 18+.
import { readFileSync } from 'node:fs'

function summary(report) {
  if (
    report.schema_version !== 1 ||
    typeof report.complete !== 'boolean' ||
    !Array.isArray(report.variants) ||
    report.variants.length < 2
  )
    throw Error('Expected a v1 report')
  const rows = report.variants.map((v) => ({
    variant: v.id === report.baseline_id ? v.id + ' (baseline)' : v.id,
    coverage: v.started + '/' + v.planned,
    open: v.unresolved,
    accepted: v.accepted + '/' + v.planned,
    attempts: v.attempts,
    timeouts: v.by_status.timeout,
    defects: v.defects_samples ? v.defects_total + ' in ' + v.defects_samples : '?',
    recall: v.recall_median ?? '?',
    workUSD: v.work_usd ?? '?',
    judgeUSD: v.judge_usd ?? '?',
    seconds: v.work_s ?? '?',
  }))
  const lines = [
    [
      report.task_class,
      report.task_id,
      report.base,
      report.report_id,
      report.complete ? 'complete' : 'INCOMPLETE',
    ].join(' · '),
    Object.keys(rows[0]).join('\t'),
    ...rows.map((row) => Object.values(row).join('\t')),
  ]
  if (lines.some((line) => /[\p{Cc}\p{Cf}]/u.test(line.replaceAll('\t', ''))))
    throw Error('Unexpected control characters')
  return lines.join('\n')
}

try {
  const data = JSON.parse(readFileSync(process.argv[2] ?? 0, 'utf8'))
  console.log((Array.isArray(data) ? data : [data]).map(summary).join('\n\n'))
} catch {
  console.error('Cannot display v1 report')
  process.exitCode = 2
}
