import { useTranslation } from 'react-i18next'
import type { RecorderState } from './useMediaRecorder'
import { Button } from '../Button'

interface RecorderControlsProps {
  state: RecorderState
  duration: number
  onStart: () => void
  onPause: () => void
  onResume: () => void
  onStop: () => void
  onDiscard: () => void
  startDisabled?: boolean
  startDisabledReason?: string
}

function formatDuration(ms: number): string {
  const totalSeconds = Math.floor(ms / 1000)
  const h = Math.floor(totalSeconds / 3600)
  const m = Math.floor((totalSeconds % 3600) / 60)
  const s = totalSeconds % 60
  return [h, m, s].map((v) => String(v).padStart(2, '0')).join(':')
}

export function RecorderControls({
  state,
  duration,
  onStart,
  onPause,
  onResume,
  onStop,
  onDiscard,
  startDisabled = false,
  startDisabledReason,
}: RecorderControlsProps) {
  const { t } = useTranslation()

  return (
    <div className="flex flex-col items-center gap-4">
      {/* Timer */}
      {state !== 'idle' && (
        <div className="text-3xl font-mono text-white tabular-nums">
          {formatDuration(duration)}
          {state === 'recording' && (
            <span className="inline-block w-3 h-3 rounded-full bg-red-500 ml-3 animate-pulse" />
          )}
        </div>
      )}

      {/* Buttons */}
      <div className="flex gap-3">
        {state === 'idle' && (
          <Button
            data-help="record-start"
            onClick={onStart}
            disabled={startDisabled}
            disabledReason={startDisabled ? startDisabledReason : undefined}
            variant="primary"
            tone="red"
            className="px-6 py-3 flex items-center gap-2"
          >
            <span className="w-3 h-3 rounded-full bg-white" />
            {t('recorder.startRecording')}
          </Button>
        )}

        {state === 'recording' && (
          <>
            <Button onClick={onPause} variant="primary" tone="neutral" className="px-4 py-2 rounded-lg">
              {t('recorder.pause')}
            </Button>
            <Button onClick={onStop} variant="primary" tone="blue" className="px-4 py-2 rounded-lg">
              {t('recorder.stop')}
            </Button>
            <Button onClick={onDiscard} variant="danger" className="px-4 py-2">
              {t('recorder.discard')}
            </Button>
          </>
        )}

        {state === 'paused' && (
          <>
            <Button onClick={onResume} variant="primary" tone="green" className="px-4 py-2 rounded-lg">
              {t('recorder.resume')}
            </Button>
            <Button onClick={onStop} variant="primary" tone="blue" className="px-4 py-2 rounded-lg">
              {t('recorder.stop')}
            </Button>
            <Button onClick={onDiscard} variant="danger" className="px-4 py-2">
              {t('recorder.discard')}
            </Button>
          </>
        )}

        {state === 'stopped' && (
          <div className="flex items-center gap-2 text-sm text-gray-300">
            <span className="inline-block h-4 w-4 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
            <span>{t('recorder.uploading')}</span>
          </div>
        )}
      </div>
    </div>
  )
}
