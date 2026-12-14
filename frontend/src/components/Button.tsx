import { forwardRef } from 'react'

type Variant = 'primary' | 'secondary' | 'danger' | 'icon' | 'text'
type Tone = 'blue' | 'red' | 'green' | 'purple' | 'amber' | 'neutral'

export type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  /** Fill color for filled variants (primary/secondary/danger). Ignored by `icon` and `text`. */
  tone?: Tone
  disabledReason?: string
  iconStart?: React.ReactNode
  'data-help'?: string
}

const tones: Record<Tone, string> = {
  blue: 'bg-blue-600 hover:bg-blue-500 text-white',
  red: 'bg-red-600 hover:bg-red-500 text-white',
  green: 'bg-green-700 hover:bg-green-600 text-white',
  purple: 'bg-purple-600 hover:bg-purple-500 text-white',
  amber: 'bg-amber-600 hover:bg-amber-500 text-white',
  neutral: 'bg-gray-600 hover:bg-gray-500 text-white',
}

const base = 'text-sm font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-blue-500'

const variantStyles: Record<Variant, string> = {
  // primary, secondary and danger all render as filled buttons; only the fill color differs.
  primary: `${base} px-6 py-2 rounded-lg`,
  secondary: `${base} px-6 py-2 rounded-lg`,
  danger: `${base} px-6 py-2 rounded-lg`,
  icon: `${base} text-gray-400 hover:text-white`,
  // `text` renders as plain clickable text: the caller supplies the color (plus any
  // underline/padding). It carries the shared base text size and focus styling.
  text: 'text-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-blue-500',
}

// The fill tone for the non-primary variants. `primary` uses the caller's tone; icon and text are not filled.
const fixedTone: Partial<Record<Variant, Tone>> = {
  secondary: 'neutral',
  danger: 'red',
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { children, className = '', variant = 'secondary', tone = 'blue', disabledReason, iconStart, type = 'button', ...rest },
  ref,
) {
  const toneForVariant: Tone | null = variant === 'primary' ? tone : (fixedTone[variant] ?? null)
  const classes = [
    variantStyles[variant],
    toneForVariant ? tones[toneForVariant] : '',
    className,
  ].filter(Boolean).join(' ')
  const titleProp = rest.title ?? (rest.disabled && disabledReason ? disabledReason : undefined)

  return (
    <button
      ref={ref}
      {...rest}
      type={type}
      title={titleProp}
      className={classes}
    >
      <span className={`flex items-center ${variant === 'icon' ? 'justify-start' : 'justify-center'} gap-2`}>
        {iconStart}
        {children}
      </span>
    </button>
  )
})
