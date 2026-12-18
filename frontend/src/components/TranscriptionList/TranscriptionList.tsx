import { useEffect, useRef, useState, useCallback, useId } from 'react'
import { useTranslation } from 'react-i18next'
import { useStore } from '../../store'
import { api } from '../../api/client'
import { formatDate, parseServerDate } from '../../utils/format'
import type { TranscriptionListItem } from '../../api/types'
import { useModalDialog } from '../../hooks/useModalDialog'

const DAY_MS = 24 * 60 * 60 * 1000

function EditButton(props: React.ButtonHTMLAttributes<HTMLButtonElement> & { title: string }) {
  return (
    <button {...props} className="text-gray-500 hover:text-gray-300 p-0.5 flex-shrink-0">
      <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
      </svg>
    </button>
  )
}

function DeleteButton(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button {...props} className="text-gray-500 hover:text-red-400 p-0.5 flex-shrink-0">
      <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
      </svg>
    </button>
  )
}

/**
 * The edit dialog for a list row: title and filename are edited together, so
 * neither disappears while saving the other (the old inline edit hid one field
 * whenever the other was being changed).
 */
function EditNameDialog({ item, onClose }: { item: TranscriptionListItem; onClose: () => void }) {
  const { t } = useTranslation()
  const [title, setTitle] = useState(item.title ?? '')
  const [filename, setFilename] = useState(item.original_filename.replace(/\.[^.]+$/, ''))
  const ext = item.original_filename.includes('.')
    ? '.' + item.original_filename.split('.').pop()
    : ''
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const setHistory = useStore((s) => s.setTranscriptionHistory)
  const setFile = useStore((s) => s.setFile)
  const setTranscriptionTitle = useStore((s) => s.setTranscriptionTitle)
  const transcriptionId = useStore((s) => s.transcriptionId)
  const file = useStore((s) => s.file)

  const headingId = useId()
  const titleId = useId()
  const fileId = useId()
  const titleRef = useRef<HTMLInputElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  // Escape must not dismiss the dialog while the save request is in flight.
  useModalDialog(saving ? undefined : onClose, titleRef)

  async function save() {
    if (saving) return
    setSaving(true)
    setError(null)
    let failed = false
    try {
      const trimmedTitle = title.trim()
      const trimmedFile = filename.trim()
      const oldTitle = item.title
      const oldFilename = item.original_filename

      // Title (an empty title means "no title", so it is never sent).
      if (trimmedTitle && trimmedTitle !== (oldTitle ?? '')) {
        setHistory(useStore.getState().transcriptionHistory.map((h) =>
          h.id === item.id ? { ...h, title: trimmedTitle } : h,
        ))
        if (transcriptionId === item.id) setTranscriptionTitle(trimmedTitle)
        try {
          await api.renameTitle(item.id, trimmedTitle)
        } catch (err) {
          setHistory(useStore.getState().transcriptionHistory.map((h) =>
            h.id === item.id ? { ...h, title: oldTitle } : h,
          ))
          if (transcriptionId === item.id) setTranscriptionTitle(oldTitle)
          failed = true
          setError(err instanceof Error ? err.message : t('transcription.renameFailed'))
        }
      }

      // Filename (the extension stays as it is).
      const newFilename = trimmedFile + ext
      if (trimmedFile && newFilename !== oldFilename) {
        setHistory(useStore.getState().transcriptionHistory.map((h) =>
          h.id === item.id ? { ...h, original_filename: newFilename } : h,
        ))
        if (file && file.id === item.file_id) {
          setFile({ ...file, original_filename: newFilename })
        }
        try {
          await api.renameFile(item.file_id, trimmedFile)
        } catch (err) {
          setHistory(useStore.getState().transcriptionHistory.map((h) =>
            h.id === item.id ? { ...h, original_filename: oldFilename } : h,
          ))
          if (file && file.id === item.file_id) {
            setFile({ ...file, original_filename: oldFilename })
          }
          failed = true
          setError(err instanceof Error ? err.message : t('transcription.renameFailed'))
        }
      }

      if (!failed) onClose()
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={headingId}
        className="bg-gray-900 border border-gray-700 rounded-lg p-6 max-w-sm w-full space-y-4 mx-4"
      >
        <h2 id={headingId} className="text-lg font-semibold text-white">{t('transcription.rename')}</h2>

        <div>
          <label htmlFor={titleId} className="block text-xs text-gray-400 mb-1">{t('transcription.titleLabel')}</label>
          <input
            id={titleId}
            data-help="archive-edit-title"
            ref={titleRef}
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full bg-gray-800 text-white text-sm rounded px-3 py-1.5 outline-none focus:ring-1 focus:ring-blue-500 border border-gray-700"
          />
        </div>

        <div>
          <label htmlFor={fileId} className="block text-xs text-gray-400 mb-1">{t('transcription.fileNameLabel')}</label>
          <div className="flex items-center gap-1 bg-gray-800 rounded px-3 py-1.5 border border-gray-700">
            <input
              id={fileId}
              data-help="archive-edit-filename"
              ref={fileRef}
              type="text"
              value={filename}
              onChange={(e) => setFilename(e.target.value)}
              className="bg-transparent text-white text-sm flex-1 min-w-0 outline-none"
            />
            {ext && <span className="text-xs text-gray-500">{ext}</span>}
          </div>
        </div>

        {error && <p data-help="archive-edit-error" className="text-sm text-red-400">{error}</p>}

        <div className="flex gap-2 justify-end">
          <button
            type="button"
            data-help="archive-edit-cancel"
            onClick={onClose}
            className="text-sm text-gray-400 hover:text-white px-3 py-1.5"
          >
            {t('common.cancel')}
          </button>
          <button
            type="button"
            data-help="archive-edit-save"
            onClick={save}
            disabled={saving || filename.trim() === ''}
            className="text-sm bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white rounded px-4 py-1.5"
          >
            {saving ? '…' : t('transcription.save')}
          </button>
        </div>
      </div>
    </div>
  )
}

export function TranscriptionList() {
  const { t, i18n } = useTranslation()
  const history = useStore((s) => s.transcriptionHistory)
  const setHistory = useStore((s) => s.setTranscriptionHistory)
  const setTranscriptionId = useStore((s) => s.setTranscriptionId)
  const setTranscriptionTitle = useStore((s) => s.setTranscriptionTitle)
  const setTranscriptionStatus = useStore((s) => s.setTranscriptionStatus)
  const setResult = useStore((s) => s.setTranscriptionResult)
  const setSpeakerMappings = useStore((s) => s.setSpeakerMappings)
  const setFile = useStore((s) => s.setFile)
  const setRefinedUtterances = useStore((s) => s.setRefinedUtterances)
  const setRefinementMetadata = useStore((s) => s.setRefinementMetadata)
  const setRefinementStale = useStore((s) => s.setRefinementStale)
  const clearRefinement = useStore((s) => s.clearRefinement)
  const setTranslatedUtterances = useStore((s) => s.setTranslatedUtterances)
  const setTranslationLanguage = useStore((s) => s.setTranslationLanguage)
  const setTranslationMetadata = useStore((s) => s.setTranslationMetadata)
  const clearTranslation = useStore((s) => s.clearTranslation)
  const setCurrentView = useStore((s) => s.setCurrentView)
  const reset = useStore((s) => s.reset)
  const clearTranscriptionState = useStore((s) => s.clearTranscriptionState)
  const transcriptionId = useStore((s) => s.transcriptionId)

  const [editingItem, setEditingItem] = useState<TranscriptionListItem | null>(null)
  const [now] = useState(() => Date.now())
  const clickTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    api.listTranscriptions().then(setHistory).catch(console.error)
  }, [setHistory])

  const doSelect = useCallback(async (item: TranscriptionListItem) => {
    clearTranscriptionState()
    setTranscriptionId(item.id)
    setTranscriptionTitle(item.title || null)
    setTranscriptionStatus(item.status)
    const ext = item.original_filename.split('.').pop()?.toLowerCase() || ''
    setFile({ id: item.file_id, original_filename: item.original_filename, media_type: ext, file_size: item.file_size, has_video: item.has_video })
    setCurrentView('detail')
    // Another transcription may have been opened while a request was in flight.
    const isCurrent = () => useStore.getState().transcriptionId === item.id
    if (item.status === 'completed') {
      try {
        const result = await api.getTranscription(item.id)
        if (!isCurrent()) return
        setResult(result)
        setSpeakerMappings(result.speaker_mappings || {})
        try {
          const refinement = await api.getRefinement(item.id)
          if (!isCurrent()) return
          setRefinedUtterances(refinement.utterances)
          setRefinementMetadata(refinement.metadata)
          setRefinementStale(refinement.stale)
        } catch {
          if (!isCurrent()) return
          clearRefinement()
        }
        try {
          const translation = await api.getTranslation(item.id)
          if (!isCurrent()) return
          setTranslatedUtterances(translation.utterances)
          setTranslationLanguage(translation.language)
          setTranslationMetadata({
            source: translation.source,
            stale: translation.stale,
            sourceAvailable: translation.source_available,
          })
        } catch {
          if (!isCurrent()) return
          clearTranslation()
        }
      } catch {
        if (!isCurrent()) return
        reset()
        const currentHistory = useStore.getState().transcriptionHistory
        setHistory(currentHistory.filter((h) => h.id !== item.id))
      }
    }
  }, [clearTranscriptionState, setTranscriptionId, setTranscriptionTitle, setTranscriptionStatus, setFile, setCurrentView, setResult, setSpeakerMappings, setRefinedUtterances, setRefinementMetadata, setRefinementStale, clearRefinement, setTranslatedUtterances, setTranslationLanguage, setTranslationMetadata, clearTranslation, reset, setHistory])

  const handleClick = useCallback((item: TranscriptionListItem) => {
    if (clickTimerRef.current) clearTimeout(clickTimerRef.current)
    clickTimerRef.current = setTimeout(() => {
      clickTimerRef.current = null
      doSelect(item)
    }, 250)
  }, [doSelect])

  const handleEditOpen = useCallback((e: React.MouseEvent, item: TranscriptionListItem) => {
    e.stopPropagation()
    if (clickTimerRef.current) {
      clearTimeout(clickTimerRef.current)
      clickTimerRef.current = null
    }
    setEditingItem(item)
  }, [])

  // Deleting mirrors DetailActions.handleDelete: the row is dropped only after
  // the server confirms, so a failed delete leaves it in the list.
  const handleDelete = useCallback(async (e: React.MouseEvent, item: TranscriptionListItem) => {
    e.stopPropagation()
    if (clickTimerRef.current) {
      clearTimeout(clickTimerRef.current)
      clickTimerRef.current = null
    }
    if (!confirm(t('transcription.confirmDelete'))) return
    // Deleting while the item is open drops its state and returns to the overview,
    // but only after the server confirms — mirroring DetailActions.handleDelete.
    const wasOpen = transcriptionId === item.id
    try {
      await api.deleteTranscription(item.id)
      setHistory(history.filter((h) => h.id !== item.id))
      if (wasOpen) {
        reset()
        setCurrentView('archive')
      }
    } catch (err) {
      console.error('Delete failed:', err)
    }
  }, [history, transcriptionId, reset, setCurrentView, setHistory, t])

  const supportsRecording = typeof MediaRecorder !== 'undefined'

  return (
    <div data-help="archive" className="mx-6 my-4">
      <div className="flex items-center gap-3 mb-4">
        <button
          data-help="new-upload"
          onClick={() => { reset(); setCurrentView('upload') }}
          className="px-4 py-2 text-sm font-medium bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors"
        >
          + {t('nav.newUpload')}
        </button>
        {supportsRecording && (
          <button
            data-help="new-recording"
            onClick={() => { reset(); setCurrentView('record') }}
            className="px-4 py-2 text-sm font-medium bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition-colors"
          >
            + {t('nav.newRecording')}
          </button>
        )}
      </div>

      {history.length > 0 && (
        <>
      <h2 className="text-sm font-medium text-gray-400 mb-2">{t('transcription.history')}</h2>
      <div className="space-y-1">
        {history.map((item) => (
          <div
            key={item.id}
            onClick={() => handleClick(item)}
            className="w-full flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-3 px-3 py-2 bg-gray-800 rounded hover:bg-gray-700 text-sm text-left cursor-pointer"
          >
            <span className="min-w-0 sm:flex-1">
              <span data-help="archive-title" className="flex items-center gap-1">
                <span className="text-gray-300 truncate">{item.title ?? item.original_filename}</span>
                <EditButton data-help="archive-edit" onClick={(e) => handleEditOpen(e, item)} title={t('transcription.rename')} />
              </span>
              {item.title && (
                <span data-help="archive-filename" className="flex items-center gap-1">
                  <span className="text-xs text-gray-500 truncate">{item.original_filename}</span>
                </span>
              )}
            </span>
            <div data-help="archive-meta" className="flex items-center gap-2 flex-wrap">
              <span className="text-gray-500 text-xs">{item.model}</span>
              <span className={`text-xs px-2 py-0.5 rounded ${
                item.status === 'completed' ? 'bg-green-900 text-green-300' :
                item.status === 'failed' ? 'bg-red-900 text-red-300' :
                'bg-yellow-900 text-yellow-300'
              }`}>
                {t(`transcription.status.${item.status}`, item.status)}
              </span>
              <span
                data-help="archive-created"
                title={t('transcription.created')}
                className="text-gray-500 text-xs flex items-center gap-1"
              >
                <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                {formatDate(item.created_at, i18n.language)}
              </span>
              <span
                data-help="archive-expires"
                title={t('transcription.expiresOn', { date: formatDate(item.expires_at, i18n.language) })}
                className={`text-xs flex items-center gap-1 ${
                  parseServerDate(item.expires_at).getTime() - now < DAY_MS
                    ? 'text-red-400' : 'text-gray-500'
                }`}
              >
                <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                {t('transcription.expiresOn', { date: formatDate(item.expires_at, i18n.language) })}
              </span>
              {item.archived && (
                <span className="text-xs text-blue-400" title={t('transcription.archived')}>
                  <svg className="w-3.5 h-3.5 inline" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
                  </svg>
                </span>
              )}
            </div>
            <DeleteButton
              data-help="archive-delete"
              onClick={(e) => handleDelete(e, item)}
              title={t('transcription.delete')}
            />
          </div>
        ))}
      </div>

      {editingItem && (
        <EditNameDialog item={editingItem} onClose={() => setEditingItem(null)} />
      )}
        </>
      )}

      {history.length === 0 && (
        <div className="mt-6 px-4 py-3 bg-gray-800/50 border border-gray-700 rounded-lg flex items-center justify-between gap-4">
          <span className="text-sm text-gray-400">
            {t('help.emptyStateHint')}
          </span>
          <button
            type="button"
            onClick={() => useStore.getState().setHelpOpen(true, 'getting-started')}
            className="text-sm text-blue-400 hover:text-blue-300 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-blue-500 rounded"
          >
            {t('help.emptyStateLink')} →
          </button>
        </div>
      )}
    </div>
  )
}
