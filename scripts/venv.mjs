import { spawnSync } from 'node:child_process'
import { join, resolve } from 'node:path'

export const backendDir = resolve(import.meta.dirname, '..', 'backend')
const bin = process.platform === 'win32' ? 'Scripts' : 'bin'
export const venvBin = (name) => join(backendDir, '.venv', bin, name)

export function run(cmd, args, cwd = backendDir) {
  console.log(`> ${cmd} ${args.join(' ')}`)
  // .cmd shims (npm on Windows) can only be started through a shell
  const r = spawnSync(cmd, args, { cwd, stdio: 'inherit', shell: cmd.endsWith('.cmd') })
  if (r.status !== 0) process.exit(r.status ?? 1)
}
