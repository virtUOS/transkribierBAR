import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { Button } from './Button'

describe('Button', () => {
  it('defaults to the (filled) secondary variant and renders its children', () => {
    render(<Button>Go</Button>)
    const button = screen.getByRole('button', { name: 'Go' })
    // Secondary is a filled button: neutral fill with white text.
    expect(button).toHaveClass('bg-gray-600')
    expect(button).toHaveClass('text-white')
    // Secondary is not the default primary tone.
    expect(button).not.toHaveClass('bg-blue-600')
  })

  it('fills primary buttons with the blue tone by default', () => {
    render(<Button variant="primary">Save</Button>)
    expect(screen.getByRole('button', { name: 'Save' })).toHaveClass('bg-blue-600')
  })

  it('supports other fill tones for primary buttons', () => {
    render(<Button variant="primary" tone="amber">Wait</Button>)
    expect(screen.getByRole('button', { name: 'Wait' })).toHaveClass('bg-amber-600')
  })

  it('renders danger as a filled red button', () => {
    render(<Button variant="danger">Delete</Button>)
    const button = screen.getByRole('button', { name: 'Delete' })
    expect(button).toHaveClass('bg-red-600')
    expect(button).toHaveClass('text-white')
  })

  it('lets callers override the styling with className', () => {
    render(<Button variant="primary" className="px-1">Tiny</Button>)
    expect(screen.getByRole('button', { name: 'Tiny' })).toHaveClass('px-1')
  })

  it('defaults to type="button"', () => {
    render(<Button>Typed</Button>)
    expect(screen.getByRole('button', { name: 'Typed' })).toHaveAttribute('type', 'button')
  })

  it('shows the disabledReason as the title only while disabled', () => {
    const { rerender } = render(<Button disabled disabledReason="Not allowed">Locked</Button>)
    expect(screen.getByRole('button', { name: 'Locked' })).toHaveAttribute('title', 'Not allowed')
    rerender(<Button disabledReason="Not allowed">Locked</Button>)
    // Without a disabled flag, the title stays unset.
    expect(screen.getByRole('button', { name: 'Locked' })).not.toHaveAttribute('title')
  })

  it('calls onClick when pressed', () => {
    const onClick = vi.fn()
    render(<Button onClick={onClick}>Press</Button>)
    fireEvent.click(screen.getByRole('button', { name: 'Press' }))
    expect(onClick).toHaveBeenCalledOnce()
  })
})
