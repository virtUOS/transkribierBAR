import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'

interface SpeakerValues {
  detectSpeakers: boolean
  minSpeakers: number
  maxSpeakers: number
}

interface SpeakerFieldsProps extends SpeakerValues {
  onChange: (patch: Partial<SpeakerValues>) => void
  disabled?: boolean
}

interface CountFieldProps {
  id: string
  label: string
  value: number
  disabled: boolean
  onCommit: (value: number) => void
}

// Keeps what is typed until the field is left, then stores a whole number from 1 to 20.
// Correcting every keystroke turned a cleared 1 and a typed 3 into 13, and moved the
// other field along with each digit (#344).
function CountField({ id, label, value, disabled, onCommit }: CountFieldProps) {
  const [draft, setDraft] = useState<string | null>(null)

  const commit = () => {
    if (draft !== null && draft.trim() !== '' && Number.isFinite(Number(draft))) {
      onCommit(Math.max(1, Math.min(20, Math.round(Number(draft)))))
    }
    setDraft(null)
  }

  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-xs text-gray-400 mb-1">{label}</label>
      <input
        id={id}
        type="number"
        min={1}
        max={20}
        value={draft ?? value}
        disabled={disabled}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        className="bg-gray-700 text-white text-sm rounded px-3 py-1.5 w-16"
      />
    </div>
  )
}

export function SpeakerFields({
  detectSpeakers,
  minSpeakers,
  maxSpeakers,
  onChange,
  disabled = false,
}: SpeakerFieldsProps) {
  const { t } = useTranslation()
  const id = useId()
  return (
    <>
      <label className="flex items-center gap-2 py-1.5">
        <input
          type="checkbox"
          checked={detectSpeakers}
          disabled={disabled}
          onChange={(e) => onChange({ detectSpeakers: e.target.checked })}
          className="rounded shrink-0"
        />
        <span className="text-sm text-gray-300">{t('settings.detectSpeakers')}</span>
      </label>
      {detectSpeakers && (
        <>
          <CountField
            id={`${id}-min`}
            label={t('settings.minSpeakers')}
            value={minSpeakers}
            disabled={disabled}
            onCommit={(val) => onChange({ minSpeakers: val, maxSpeakers: Math.max(val, maxSpeakers) })}
          />
          <CountField
            id={`${id}-max`}
            label={t('settings.maxSpeakers')}
            value={maxSpeakers}
            disabled={disabled}
            onCommit={(val) => onChange({ maxSpeakers: val, minSpeakers: Math.min(val, minSpeakers) })}
          />
        </>
      )}
    </>
  )
}
