import { Button } from '../Button'

interface TranscribeActionBarProps {
  onClick: () => void
  disabled: boolean
  disabledReason?: string
  label: string
  submitting?: boolean
  variant?: 'primary' | 'pending'
  onDiscard?: () => void
  discardLabel?: string
}

export function TranscribeActionBar({
  onClick,
  disabled,
  disabledReason,
  label,
  submitting = false,
  variant = 'primary',
  onDiscard,
  discardLabel,
}: TranscribeActionBarProps) {
  const tone = variant === 'pending' ? 'amber' : 'blue'

  return (
    <div data-help="transcribe-bar" className="px-6 py-3 flex items-center gap-3">
      <Button
        data-help="transcribe-start"
        onClick={onClick}
        disabled={disabled || submitting}
        disabledReason={disabled && disabledReason ? disabledReason : undefined}
        variant="primary"
        tone={tone}
        className="flex-1 px-6 py-3 flex items-center justify-center gap-2"
      >
        {submitting && (
          <span className="inline-block h-4 w-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
        )}
        {label}
      </Button>
      {onDiscard && (
        <Button
          data-help="transcribe-discard"
          onClick={onDiscard}
          disabled={submitting}
          variant="danger"
          className="px-6 py-3 flex items-center justify-center gap-2"
        >
          {discardLabel}
        </Button>
      )}
    </div>
  )
}
