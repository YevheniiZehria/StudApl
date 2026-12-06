import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { backendDir, run, venvBin } from './venv.mjs'

if (!existsSync(join(backendDir, '.venv'))) {
  run(process.platform === 'win32' ? 'python' : 'python3', ['-m', 'venv', '.venv'])
}
run(venvBin('python'), ['-m', 'pip', 'install', '-r', 'requirements.txt', '-r', 'requirements-dev.txt'])
