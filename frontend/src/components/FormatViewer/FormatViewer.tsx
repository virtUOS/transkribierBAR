import { useMemo, useState } from 'react'
import { useStore } from '../../store'
import { useTranslation } from 'react-i18next'
import { downloadText } from '../../utils/format'
import { generateJson, generateSrt, generateTxt, generateVtt, getSpeakerLabel } from '../../utils/transcriptFormats'

interface Props {
  format: string
}

export function FormatViewer({ format }: Props) {
  const { t } = useTranslation()
  const result = useStore((s) => s.transcriptionResult)
  const speakerMappings = useStore((s) => s.speakerMappings)
  const file = useStore((s) => s.file)
  const refinedUtterances = useStore((s) => s.refinedUtterances)
  const translatedUtterances = useStore((s) => s.translatedUtterances)
  const activeView = useStore((s) => s.activeView)

  const content = useMemo(() => {
    const originalUtterances = result?.utterances || []
    const utterances = activeView === 'translated' && translatedUtterances
      ? translatedUtterances
      : activeView === 'refined' && refinedUtterances
        ? refinedUtterances
        : originalUtterances

    switch (format) {
      case 'srt': return generateSrt(utterances, speakerMappings)
      case 'vtt': return generateVtt(utterances, speakerMappings)
      case 'txt': return generateTxt(utterances, speakerMappings)
      case 'json': {
        if (activeView === 'refined' && refinedUtterances) {
          return JSON.stringify({
            utterances: originalUtterances.map(u => ({ ...u, speaker: getSpeakerLabel(u, speakerMappings) || u.speaker })),
            refined_utterances: refinedUtterances.map(u => ({ ...u, speaker: getSpeakerLabel(u, speakerMappings) || u.speaker })),
          }, null, 2)
        }
        return generateJson(utterances, speakerMappings)
      }
      default: return ''
    }
  }, [result, refinedUtterances, translatedUtterances, activeView, speakerMappings, format])

  const [copied, setCopied] = useState(false)

  const handleDownload = () => {
    const baseName = file?.original_filename?.replace(/\.[^.]+$/, '') || 'transcription'
    downloadText(content, `${baseName}.${format}`)
  }

  const handleCopy = async () => {
    await navigator.clipboard.writeText(content)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const copyIcon = (
    <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" /></svg>
  )
  const checkIcon = (
    <svg aria-hidden="true" className="w-4 h-4 text-green-400" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" /></svg>
  )
  const downloadIcon = (
    <svg aria-hidden="true" className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" /></svg>
  )
  const btnCopy = "px-4 py-1.5 text-sm rounded flex items-center gap-2 text-gray-300 bg-gray-700 hover:bg-gray-600"
  const btnDownload = "px-4 py-1.5 text-sm rounded flex items-center gap-2 text-white bg-green-700 hover:bg-green-600"

  return (
    <div>
      <div data-help="format-actions" className="flex justify-end gap-2 mb-2">
        <button data-help="format-copy" onClick={handleCopy} className={btnCopy}>
          {copied ? checkIcon : copyIcon}
          {copied ? t('editor.copied') : t('editor.copy')}
        </button>
        <button data-help="format-download" onClick={handleDownload} className={btnDownload}>
          {downloadIcon} {t('editor.download')} {format.toUpperCase()}
        </button>
      </div>
      <div data-help="format-preview" className="overflow-auto max-h-96 bg-gray-900 rounded border border-gray-700">
        <textarea
          value={content}
          readOnly
          spellCheck={false}
          className="w-full min-h-[200px] p-4 bg-transparent text-gray-300 text-xs font-mono resize-y focus:outline-none"
          style={{ tabSize: 2 }}
        />
      </div>
    </div>
  )
}
