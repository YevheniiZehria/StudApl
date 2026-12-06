import { resolve } from 'node:path'
import { run, venvBin } from './venv.mjs'

run(venvBin('ruff'), ['check', '.'])
run(venvBin('ruff'), ['format', '--check', '.'])
run(venvBin('pyright'), [])
run(venvBin('pytest'), ['-q'])
const app = resolve(import.meta.dirname, '..', 'desktop-app')
const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm'
run(npm, ['run', 'typecheck'], app)
run(npm, ['run', 'lint'], app)
