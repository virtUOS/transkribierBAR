import { useMemo } from 'react'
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

  const handleDownload = () => {
    const baseName = file?.original_filename?.replace(/\.[^.]+$/, '') || 'transcription'
    downloadText(content, `${baseName}.${format}`)
  }

  const downloadBtn = (
    <button data-help="format-download" onClick={handleDownload} className="px-4 py-1.5 bg-green-700 text-white text-sm rounded hover:bg-green-600">
      {t('editor.download')} {format.toUpperCase()}
    </button>
  )

  return (
    <div>
      <div className="flex justify-end mb-2">
        {downloadBtn}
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
      <div className="flex justify-end mt-2">
        {downloadBtn}
      </div>
    </div>
  )
}
