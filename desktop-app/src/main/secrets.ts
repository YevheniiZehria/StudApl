import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { app, safeStorage } from 'electron'

export type Secrets = { gemini_api_key?: string; openai_api_key?: string }

const file = () => join(app.getPath('userData'), 'secrets.bin')

/** API keys are stored encrypted with the OS keychain (DPAPI on Windows). */
export function loadSecrets(): Secrets {
  if (!existsSync(file())) return {}
  try {
    const buf = readFileSync(file())
    const json = safeStorage.isEncryptionAvailable() ? safeStorage.decryptString(buf) : buf.toString('utf8')
    return JSON.parse(json)
  } catch {
    return {}
  }
}

export function saveSecrets(update: Secrets): Secrets {
  const merged = { ...loadSecrets(), ...update }
  const json = JSON.stringify(merged)
  writeFileSync(
    file(),
    safeStorage.isEncryptionAvailable() ? safeStorage.encryptString(json) : Buffer.from(json, 'utf8'),
  )
  return merged
}
