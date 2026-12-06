import { join } from 'node:path'
import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron'
import { Backend, type BackendInfo } from './backend'
import { loadSecrets, saveSecrets, type Secrets } from './secrets'

const backend = new Backend()
let backendReady: Promise<BackendInfo>
let win: BrowserWindow | null = null
let quitting = false

async function pushSecrets(info: BackendInfo, secrets: Secrets): Promise<void> {
  await fetch(`${info.url}/settings/secrets`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-app-token': info.token },
    body: JSON.stringify(secrets),
  })
}

function startBackend(): Promise<BackendInfo> {
  const ready = backend.start().then(async (info) => {
    await pushSecrets(info, loadSecrets())
    return info
  })
  ready.catch(() => undefined)
  return ready
}

// If the engine dies (crash, killed by antivirus, out of memory…) start a new one so the app
// recovers; the renderer re-reads the URL/token when a request fails.
const MAX_RESTARTS = 3
backend.onUnexpectedExit = (code) => {
  if (quitting || backend.restarts >= MAX_RESTARTS) return
  backend.restarts++
  console.error(`[backend] exited unexpectedly (code ${code}); restarting`)
  backendReady = startBackend()
}

function createWindow(): void {
  const isMac = process.platform === 'darwin'
  win = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 720,
    minHeight: 520,
    show: false,
    frame: isMac, // custom titlebar on Windows/Linux
    titleBarStyle: isMac ? 'hiddenInset' : undefined,
    backgroundColor: '#faf8f3',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  })
  win.once('ready-to-show', () => win?.show())
  win.on('maximize', () => win?.webContents.send('window:maximized', true))
  win.on('unmaximize', () => win?.webContents.send('window:maximized', false))
  // Dropped files must never navigate the window away from the app.
  win.webContents.on('will-navigate', (e) => e.preventDefault())
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) shell.openExternal(url)
    return { action: 'deny' }
  })

  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) win.loadURL(process.env.ELECTRON_RENDERER_URL)
  else win.loadFile(join(__dirname, '../renderer/index.html'))
}

function registerIpc(): void {
  ipcMain.handle('backend:info', () => backendReady)
  ipcMain.handle('backend:status', () => backend.status())
  ipcMain.on('window:minimize', () => win?.minimize())
  ipcMain.on('window:toggleMaximize', () => (win?.isMaximized() ? win.unmaximize() : win?.maximize()))
  ipcMain.on('window:close', () => win?.close())
  ipcMain.handle('window:isMaximized', () => win?.isMaximized() ?? false)
  ipcMain.handle('secrets:save', async (_e, update: Secrets) => {
    const clean: Secrets = {}
    if (typeof update.gemini_api_key === 'string') clean.gemini_api_key = update.gemini_api_key.trim()
    if (typeof update.openai_api_key === 'string') clean.openai_api_key = update.openai_api_key.trim()
    saveSecrets(clean)
    await pushSecrets(await backendReady, clean)
  })
}

const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (win?.isMinimized()) win.restore()
    win?.focus()
  })

  app.whenReady().then(() => {
    backendReady = startBackend()
    backendReady.catch((e: Error) => {
      dialog.showErrorBox('StudApl Reader', `The local engine failed to start.\n\n${e.message}`)
    })
    registerIpc()
    createWindow()
    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow()
    })
  })

  app.on('window-all-closed', () => app.quit())

  // Stop the Python backend before the process exits.
  app.on('before-quit', (e) => {
    if (quitting) return
    e.preventDefault()
    quitting = true
    backend.stop().finally(() => app.quit())
  })
}
