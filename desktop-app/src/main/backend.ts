import { type ChildProcess, spawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { createWriteStream, existsSync } from 'node:fs'
import net from 'node:net'
import { join, resolve } from 'node:path'
import { app } from 'electron'

export interface BackendInfo {
  url: string
  token: string
}

export interface BackendStatus {
  url: string | null
  running: boolean
  exitCode: number | null
  restarts: number
  /** Last lines the engine printed (stdout + stderr), for error messages. */
  tail: string[]
}

const TAIL_LINES = 40
const LINE_BREAK = /\r?\n/

function freePort(): Promise<number> {
  return new Promise((res, rej) => {
    const srv = net.createServer()
    srv.unref()
    srv.on('error', rej)
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address() as net.AddressInfo
      srv.close(() => res(port))
    })
  })
}

function command(): { cmd: string; args: string[]; cwd: string } {
  const win = process.platform === 'win32'
  if (app.isPackaged) {
    const dir = join(process.resourcesPath, 'backend')
    return { cmd: join(dir, win ? 'backend.exe' : 'backend'), args: [], cwd: dir }
  }
  const dir = resolve(app.getAppPath(), '..', 'backend')
  const venvPy = join(dir, '.venv', win ? 'Scripts/python.exe' : 'bin/python')
  return { cmd: existsSync(venvPy) ? venvPy : 'python', args: ['run.py'], cwd: dir }
}

export class Backend {
  private proc: ChildProcess | null = null
  private info: BackendInfo | null = null
  private stopping = false
  private exitCode: number | null = null
  private tail: string[] = []
  restarts = 0
  /** Called when the engine exits without being asked to (crash, killed). */
  onUnexpectedExit: ((code: number | null) => void) | null = null

  status(): BackendStatus {
    return {
      url: this.info?.url ?? null,
      running: !!this.proc && this.proc.exitCode === null,
      exitCode: this.exitCode,
      restarts: this.restarts,
      tail: [...this.tail],
    }
  }

  private remember(chunk: Buffer): void {
    for (const line of chunk.toString().split(LINE_BREAK)) {
      if (line.trim()) this.tail.push(line)
    }
    if (this.tail.length > TAIL_LINES) this.tail.splice(0, this.tail.length - TAIL_LINES)
  }

  async start(): Promise<BackendInfo> {
    const port = await freePort()
    const token = randomBytes(24).toString('hex')
    const { cmd, args, cwd } = command()
    // Append on restarts so the crash output of the previous run is kept.
    const log = createWriteStream(join(app.getPath('userData'), 'backend.log'), {
      flags: this.restarts ? 'a' : 'w',
    })
    this.exitCode = null
    this.info = null

    this.proc = spawn(
      cmd,
      [
        ...args,
        '--port',
        String(port),
        '--data-dir',
        app.getPath('userData'),
        '--token',
        token,
        '--watch-stdin',
      ],
      { cwd, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true },
    )
    this.proc.stdout?.pipe(log)
    this.proc.stderr?.pipe(log)
    this.proc.stdout?.on('data', (d: Buffer) => this.remember(d))
    this.proc.stderr?.on('data', (d: Buffer) => this.remember(d))
    const proc = this.proc
    proc.on('exit', (code) => {
      this.exitCode = code
      if (!this.stopping && this.proc === proc && this.info) this.onUnexpectedExit?.(code)
    })
    if (!app.isPackaged) {
      this.proc.stdout?.on('data', (d) => process.stdout.write(`[backend] ${d}`))
      this.proc.stderr?.on('data', (d) => process.stdout.write(`[backend] ${d}`))
    }

    const url = `http://127.0.0.1:${port}`
    const exited = new Promise<never>((_, rej) => {
      this.proc?.once('error', (e) => rej(new Error(`Cannot start backend (${cmd}): ${e.message}`)))
      this.proc?.once('exit', (code) => {
        if (!this.stopping) rej(new Error(`Backend exited with code ${code}. See backend.log.`))
      })
    })
    exited.catch(() => undefined) // only meaningful while starting
    await Promise.race([this.waitHealthy(url, 30_000), exited])
    this.info = { url, token }
    return this.info
  }

  private async waitHealthy(url: string, timeoutMs: number): Promise<void> {
    const deadline = Date.now() + timeoutMs
    while (Date.now() < deadline) {
      try {
        const r = await fetch(`${url}/health`, { signal: AbortSignal.timeout(1000) })
        if (r.ok) return
      } catch {
        /* not up yet */
      }
      await new Promise((r) => setTimeout(r, 150))
    }
    throw new Error('Backend did not become ready in time. See backend.log.')
  }

  async stop(): Promise<void> {
    const proc = this.proc
    if (!proc || proc.exitCode !== null) return
    this.stopping = true
    const exited = new Promise<void>((r) => proc.once('exit', () => r()))
    if (this.info) {
      await fetch(`${this.info.url}/shutdown`, {
        method: 'POST',
        headers: { 'x-app-token': this.info.token },
        signal: AbortSignal.timeout(1500),
      }).catch(() => undefined)
    }
    const graceful = await Promise.race([exited.then(() => true), sleep(3000).then(() => false)])
    if (!graceful && proc.pid) {
      if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(proc.pid), '/T', '/F'])
      else proc.kill('SIGKILL')
    }
    this.proc = null
  }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
