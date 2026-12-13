import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'

const windows = process.platform === 'win32'
const localPython = windows ? '.venv/Scripts/python.exe' : '.venv/bin/python'
const python = process.env.DIAGRAMALIVE_PYTHON || (existsSync(localPython) ? localPython : 'python3')
const children = [
  spawn(python, ['-m', 'backend.server'], { stdio: 'inherit' }),
  spawn(process.execPath, ['node_modules/vite/bin/vite.js', ...process.argv.slice(2)], { stdio: 'inherit' }),
]
let stopping = false
function stop(code = 0) {
  if (stopping) return
  stopping = true
  for (const child of children) child.kill()
  process.exitCode = code
}
for (const child of children) {
  child.on('error', error => { console.error(error.message); stop(1) })
  child.on('exit', code => stop(code ?? 0))
}
process.on('SIGINT', () => stop())
process.on('SIGTERM', () => stop())
