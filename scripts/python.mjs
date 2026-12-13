import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'

const localPython = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
const python = process.env.DIAGRAMALIVE_PYTHON || (existsSync(localPython) ? localPython : 'python3')
const result = spawnSync(python, process.argv.slice(2), { stdio: 'inherit' })
if (result.error) console.error(result.error.message)
process.exitCode = result.status ?? 1
