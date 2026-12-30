"""Trusted bootstrap passed verbatim to Node inside one disposable Docker worker."""

PROGRAM = r"""
const fs = require('fs'), path = require('path'), child = require('child_process')
process.chdir('/build')
for (const [file, text] of Object.entries(input.files)) {
  if (!file.split('/').every(part => /^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$/.test(part)))
    throw Error('path')
  fs.mkdirSync(path.dirname(file), {recursive:true})
  fs.writeFileSync(file, text, {flag:'wx'})
}
// stdin is consumed. Nothing from this process is installed or copied back.
const result = child.spawnSync('/bin/sh', ['-c', input.command], {
  env:{PATH:'/usr/local/bin:/usr/bin:/bin', HOME:'/tmp', LANG:'C.UTF-8'},
  maxBuffer:131072, killSignal:'SIGKILL'
})
if (result.error || result.status === null) throw Error('command failed')
function clip(buffer) {
  let n = Math.min(buffer.length, 3200)
  while (Buffer.byteLength(JSON.stringify(buffer.subarray(0,n).toString())) > 3500)
    n = Math.floor(n * 0.8)
  return buffer.subarray(0,n).toString()
}
const stdout = clip(result.stdout)
return {exit:result.status, stdout, stderr:clip(result.stderr),
        truncated:!Buffer.from(stdout).equals(result.stdout)}
"""
