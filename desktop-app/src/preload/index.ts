import { contextBridge, ipcRenderer } from 'electron'

const api = {
  platform: process.platform,
  backendInfo: (): Promise<{ url: string; token: string }> => ipcRenderer.invoke('backend:info'),
  backendStatus: (): Promise<{
    url: string | null
    running: boolean
    exitCode: number | null
    restarts: number
    tail: string[]
  }> => ipcRenderer.invoke('backend:status'),
  saveSecrets: (s: { gemini_api_key?: string; openai_api_key?: string }): Promise<void> =>
    ipcRenderer.invoke('secrets:save', s),
  window: {
    minimize: () => ipcRenderer.send('window:minimize'),
    toggleMaximize: () => ipcRenderer.send('window:toggleMaximize'),
    close: () => ipcRenderer.send('window:close'),
    isMaximized: (): Promise<boolean> => ipcRenderer.invoke('window:isMaximized'),
    onMaximized: (cb: (v: boolean) => void) => {
      const h = (_: unknown, v: boolean) => cb(v)
      ipcRenderer.on('window:maximized', h)
      return () => {
        ipcRenderer.removeListener('window:maximized', h)
      }
    },
  },
}

export type DesktopApi = typeof api

contextBridge.exposeInMainWorld('desktop', api)
