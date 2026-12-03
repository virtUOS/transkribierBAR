import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../../api/client'
import type { SeafileConnection, SeafileConnectionRequest } from '../../api/types'
import { useStore } from '../../store'
import { isSeafileErrorCode, seafileErrorMessage } from '../../utils/seafileError'

type Format = SeafileConnectionRequest['formats'][number]
const FORMATS: Format[] = ['txt', 'srt', 'vtt', 'json']
const DEFAULT_FOLDER = '/transkribierBAR'
// The backend's defaults for a new connection.
const DEFAULT_FORMATS: Format[] = ['txt', 'srt']

const inputClass = 'w-full bg-gray-900 border border-gray-600 rounded px-3 py-1.5 text-sm text-white'
const checkClass = 'flex items-center gap-2 text-sm text-gray-200'

export function SeafileSection() {
  const { t } = useTranslation()
  const config = useStore((s) => s.config)
  const enabled = !!config?.seafile_enabled
  const name = config?.seafile_name ?? 'Seafile'

  const [connection, setConnection] = useState<SeafileConnection | null>(null)
  const [token, setToken] = useState('')
  const [folder, setFolder] = useState(DEFAULT_FOLDER)
  const [formats, setFormats] = useState<Format[]>(DEFAULT_FORMATS)
  const [includeAudio, setIncludeAudio] = useState(true)
  const [autoSave, setAutoSave] = useState(true)
  const [busy, setBusy] = useState(false)
  // Raw code, translated at render time so it follows a language switch.
  const [errorCode, setErrorCode] = useState<string | null>(null)
  // Loading the connection failed without a Seafile reason: nothing was being saved.
  const [loadFailed, setLoadFailed] = useState(false)

  function adopt(c: SeafileConnection) {
    setConnection(c)
    if (c.connected) {
      setFolder(c.folder ?? DEFAULT_FOLDER)
      setFormats(FORMATS.filter((f) => c.formats.includes(f)))
      setIncludeAudio(c.include_audio)
      setAutoSave(c.auto_save)
    }
  }

  useEffect(() => {
    if (!enabled) return
    let current = true
    api.getSeafileConnection().then(
      (c) => { if (current) adopt(c) },
      // Not a silent empty form, which would read as "not connected".
      (e) => {
        if (!current) return
        if (e instanceof ApiError && isSeafileErrorCode(e.code)) setErrorCode(e.code)
        else setLoadFailed(true)
      },
    )
    return () => { current = false }
  }, [enabled])

  if (!enabled) return null

  const connected = !!connection?.connected
  const needsToken = !connected || !!connection?.error_code
  const canSubmit = !busy && formats.length > 0 && folder.trim() !== '' && (!needsToken || token.trim() !== '' || connected)

  function toggleFormat(f: Format) {
    setFormats((prev) => {
      if (prev.includes(f)) return prev.length > 1 ? prev.filter((x) => x !== f) : prev
      return FORMATS.filter((x) => x === f || prev.includes(x))
    })
  }

  async function submit() {
    setBusy(true)
    setErrorCode(null)
    setLoadFailed(false)
    const req: SeafileConnectionRequest = {
      folder: folder.trim(), formats, include_audio: includeAudio, auto_save: autoSave,
    }
    if (token.trim()) req.token = token.trim()
    try {
      adopt(await api.saveSeafileConnection(req))
      setToken('')
    } catch (e) {
      setErrorCode(e instanceof ApiError ? (e.code ?? 'seafile_failed') : 'seafile_failed')
    } finally {
      setBusy(false)
    }
  }

  async function disconnect() {
    if (!window.confirm(t('settings.seafile.disconnectConfirm', { name }))) return
    setBusy(true)
    setErrorCode(null)
    setLoadFailed(false)
    try {
      await api.deleteSeafileConnection()
      setConnection(null)
      setToken('')
      setFolder(DEFAULT_FOLDER)
      setFormats(DEFAULT_FORMATS)
      setIncludeAudio(true)
      setAutoSave(true)
    } catch (e) {
      setErrorCode(e instanceof ApiError ? (e.code ?? 'seafile_failed') : 'seafile_failed')
    } finally {
      setBusy(false)
    }
  }

  const shownError = errorCode ?? connection?.error_code ?? null
  const alert = shownError
    ? seafileErrorMessage(shownError, t, name)
    : loadFailed ? t('settings.seafile.loadFailed', { name }) : null

  return (
    <div data-help="seafile-settings" className="space-y-4">
      <h2 className="text-lg font-semibold text-white">{t('settings.seafile.title', { name })}</h2>

      {alert && <p role="alert" className="text-sm text-red-400">{alert}</p>}

      {connected ? (
        <div className="bg-gray-800 border border-gray-700 rounded-lg p-4 text-sm space-y-1">
          <p className="text-white font-medium">{connection?.repo_name}</p>
          {connection?.folder_url && (
            <a
              href={connection.folder_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-400 hover:text-blue-300 underline"
            >
              {t('settings.seafile.openFolder', { folder: connection.folder })}
            </a>
          )}
        </div>
      ) : (
        <p className="text-sm text-gray-400">{t('settings.seafile.explanation', { name })}</p>
      )}

      <form
        className="space-y-4"
        onSubmit={(e) => { e.preventDefault(); if (canSubmit) void submit() }}
      >
        {needsToken && (
          <div className="space-y-1">
            <label htmlFor="seafile-token" className="block text-sm text-gray-300">
              {t('settings.seafile.tokenLabel')}
            </label>
            <input
              id="seafile-token"
              type="password"
              autoComplete="new-password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className={inputClass}
            />
          </div>
        )}

        <div className="space-y-1">
          <label htmlFor="seafile-folder" className="block text-sm text-gray-300">
            {t('settings.seafile.folderLabel')}
          </label>
          <input
            id="seafile-folder"
            type="text"
            value={folder}
            onChange={(e) => setFolder(e.target.value)}
            className={inputClass}
          />
        </div>

        <fieldset className="border border-gray-700 rounded-lg p-3 space-y-2">
          <legend className="px-1 text-sm text-gray-300">{t('settings.seafile.formatsLegend')}</legend>
          <div className="flex flex-wrap gap-4">
            {FORMATS.map((f) => (
              <label key={f} className={checkClass}>
                <input type="checkbox" checked={formats.includes(f)} onChange={() => toggleFormat(f)} />
                {f.toUpperCase()}
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset className="border border-gray-700 rounded-lg p-3 space-y-2">
          <legend className="px-1 text-sm text-gray-300">{t('settings.seafile.optionsLegend')}</legend>
          <label className={checkClass}>
            <input type="checkbox" checked={includeAudio} onChange={(e) => setIncludeAudio(e.target.checked)} />
            {t('settings.seafile.includeAudio')}
          </label>
          <label className={checkClass}>
            <input type="checkbox" checked={autoSave} onChange={(e) => setAutoSave(e.target.checked)} />
            {t('settings.seafile.autoSave')}
          </label>
        </fieldset>

        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={!canSubmit}
            className="text-sm bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white rounded px-4 py-1.5"
          >
            {connected ? t('settings.seafile.saveChanges') : t('settings.seafile.connect')}
          </button>
          {connected && (
            <button
              type="button"
              disabled={busy}
              onClick={disconnect}
              className="text-sm text-red-400 hover:text-red-300 disabled:opacity-50 border border-gray-600 rounded px-4 py-1.5"
            >
              {t('settings.seafile.disconnect')}
            </button>
          )}
        </div>
      </form>
    </div>
  )
}
