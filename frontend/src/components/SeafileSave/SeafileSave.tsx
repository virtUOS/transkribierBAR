import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../../api/client'
import type { SeafileConnection, SeafileExport } from '../../api/types'
import { useStore } from '../../store'
import { resultToMarkdown } from '../../utils/analysisFormat'
import { formatDateTime } from '../../utils/format'
import { leaveMessages } from '../../utils/leaveMessages'
import { isSeafileErrorCode, seafileErrorMessage } from '../../utils/seafileError'
import { buildSeafileFiles } from '../../utils/seafileFiles'
import type { TranscriptFormat } from '../../utils/transcriptFormats'
import { Button } from '../Button'

const POLL_MS = 2000
// How many times to ask for the automatic copy that has not started yet: 3 minutes.
const AUTO_SAVE_POLLS = (3 * 60 * 1000) / POLL_MS
const FORMATS: TranscriptFormat[] = ['txt', 'srt', 'vtt', 'json']

export function SeafileSave({ transcriptionId }: { transcriptionId: string }) {
  const { t, i18n } = useTranslation()
  const name = useStore((s) => s.config?.seafile_name) ?? 'Seafile'
  const unsavedEdits = useStore((s) => s.unsavedEdits)
  // The title the status WebSocket delivers after completion, for this transcription only.
  const title = useStore((s) => (s.transcriptionId === transcriptionId ? s.transcriptionTitle : null))
  const [connection, setConnection] = useState<SeafileConnection | null>(null)
  const [exp, setExp] = useState<SeafileExport | null>(null)
  // A save of this transcription has been seen, so there is no automatic copy left to wait for.
  const [sawSave, setSawSave] = useState(false)
  const [requestError, setRequestError] = useState<string | null>(null)
  // A failed first load: the Seafile reason if it has one, else code null (nothing was being saved).
  const [loadError, setLoadError] = useState<{ code: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const currentId = useRef(transcriptionId)
  const lastTitle = useRef({ id: transcriptionId, title })

  const adopt = useCallback((e: SeafileExport) => {
    setExp(e)
    if (e.status !== 'none') setSawSave(true)
  }, [])

  const refresh = useCallback(() => {
    api.getSeafileExport(transcriptionId)
      .then((e) => { if (currentId.current === transcriptionId) adopt(e) })
      .catch(() => {})
  }, [transcriptionId, adopt])

  useEffect(() => {
    currentId.current = transcriptionId
    // eslint-disable-next-line react-hooks/set-state-in-effect -- start over for the newly opened transcription
    setConnection(null)
    setExp(null)
    setSawSave(false)
    setRequestError(null)
    setLoadError(null)
    setBusy(false)
    Promise.all([api.getSeafileConnection(), api.getSeafileExport(transcriptionId)])
      .then(([c, e]) => {
        if (currentId.current !== transcriptionId) return
        setConnection(c)
        adopt(e)
      })
      .catch((err) => {
        if (currentId.current !== transcriptionId) return
        setLoadError({ code: err instanceof ApiError && isSeafileErrorCode(err.code) ? err.code : null })
      })
    return () => { currentId.current = '' }
  }, [transcriptionId, adopt])

  const saving = exp?.status === 'saving'
  useEffect(() => {
    if (!saving) return
    const timer = setInterval(refresh, POLL_MS)
    return () => clearInterval(timer)
  }, [saving, refresh])

  // The automatic copy starts only once the title is generated, usually after this line
  // has loaded and found nothing saved: ask again until a save shows up, for a while.
  const awaitingAutoSave = !!connection?.connected && !connection.error_code && connection.auto_save
    && exp?.status === 'none' && !sawSave
  useEffect(() => {
    if (!awaitingAutoSave) return
    let polls = 0
    const timer = setInterval(() => {
      if (++polls >= AUTO_SAVE_POLLS) clearInterval(timer)
      refresh()
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [awaitingAutoSave, refresh])

  // The title starts the automatic copy: ask at once instead of at the next poll.
  useEffect(() => {
    const previous = lastTitle.current
    lastTitle.current = { id: transcriptionId, title }
    if (previous.id === transcriptionId && previous.title !== title && title && awaitingAutoSave) refresh()
  }, [transcriptionId, title, awaitingAutoSave, refresh])

  const openSettings = () => {
    const state = useStore.getState()
    if (!state.confirmLeave(leaveMessages(t))) return
    state.setCurrentView('settings')
  }

  const handleSave = useCallback(async () => {
    if (!connection) return
    const state = useStore.getState()
    if (!state.transcriptionResult) return
    const id = transcriptionId
    setBusy(true)
    setRequestError(null)
    try {
      const items = await api.listAnalyses(id)
      const analyses = await Promise.all(items.map(async (item) => ({
        template: item.template,
        markdown: resultToMarkdown(await api.getAnalysis(id, item.id), t),
      })))
      const files = buildSeafileFiles({
        baseName: state.file?.original_filename?.replace(/\.[^.]+$/, '') || 'transcription',
        formats: connection.formats.filter((f): f is TranscriptFormat => (FORMATS as string[]).includes(f)),
        original: state.transcriptionResult.utterances,
        refined: state.refinedUtterances,
        translated: state.translatedUtterances && state.translationLanguage
          ? { utterances: state.translatedUtterances, language: state.translationLanguage }
          : null,
        mappings: state.speakerMappings,
        analyses,
      })
      const result = await api.saveToSeafile(id, files)
      if (currentId.current === id) adopt(result)
    } catch (err) {
      if (currentId.current !== id) return
      if (err instanceof ApiError && err.code === 'seafile_save_in_progress') {
        adopt({ status: 'saving', saved_at: null, error_code: null, folder_url: null })
      } else {
        setRequestError(err instanceof ApiError ? (err.code ?? 'seafile_failed') : 'seafile_failed')
      }
    } finally {
      if (currentId.current === id) setBusy(false)
    }
  }, [connection, transcriptionId, t, adopt])

  if (!connection) {
    if (!loadError) return null
    return (
      <span className="text-xs text-red-400">
        {loadError.code ? seafileErrorMessage(loadError.code, t, name) : t('seafile.save.loadFailed', { name })}
      </span>
    )
  }

  const linkClass = 'text-blue-400 hover:underline'

  if (!connection.connected || connection.error_code) {
    return (
      <>
        {connection.error_code && (
          <span className="text-xs text-red-400">{seafileErrorMessage(connection.error_code, t, name)}</span>
        )}
        <Button onClick={openSettings} variant="secondary" className="px-1 py-0 hover:text-blue-400">{t('seafile.save.connect', { name })}</Button>
      </>
    )
  }

  const failedCode = requestError ?? (exp?.status === 'failed' ? (exp.error_code ?? 'seafile_failed') : null)
  return (
    <>
      <Button
        data-help="seafile-save"
        onClick={handleSave}
        disabled={saving || busy || unsavedEdits}
        disabledReason={unsavedEdits ? t('seafile.save.saveEditsFirst') : undefined}
        variant="secondary"
        iconStart={
          <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
          </svg>
        }
        className="px-1 py-0 hover:text-blue-400"
      >
        {t('seafile.save.button', { name })}
      </Button>
      {(saving || busy) && <span className="text-xs text-gray-500">{t('seafile.save.saving', { name })}</span>}
      {!saving && !busy && failedCode && (
        <span className="text-xs text-red-400">{seafileErrorMessage(failedCode, t, name)}</span>
      )}
      {!saving && !busy && !failedCode && exp?.status === 'saved' && (
        <span className="text-xs text-gray-500">
          {t('seafile.save.saved', { name, date: exp.saved_at ? formatDateTime(exp.saved_at, i18n.language) : '' })}
          {exp.folder_url && (
            <>
              {' · '}
              <a href={exp.folder_url} target="_blank" rel="noopener noreferrer" className={linkClass}>
                {t('seafile.save.openFolder')}
              </a>
            </>
          )}
        </span>
      )}
    </>
  )
}
