import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import '../../i18n'
import { SpeakerFields } from './SpeakerFields'

// Holds the values the way SettingsPanel and PresetsPage do, so the fields show what
// the parent stores after each change.
function Harness({ min, max }: { min: number; max: number }) {
  const [values, setValues] = useState({ detectSpeakers: true, minSpeakers: min, maxSpeakers: max })
  return <SpeakerFields {...values} onChange={(patch) => setValues((v) => ({ ...v, ...patch }))} />
}

const minField = () => screen.getByRole('spinbutton', { name: 'Min speakers' })
const maxField = () => screen.getByRole('spinbutton', { name: 'Max speakers' })

// fireEvent.change sets the whole text of the field, as each keystroke leaves it.
function type(field: HTMLElement, ...texts: string[]) {
  fireEvent.focus(field)
  for (const text of texts) fireEvent.change(field, { target: { value: text } })
}

describe('SpeakerFields', () => {
  it('names each count field by its label', () => {
    render(<Harness min={1} max={2} />)

    expect(minField()).toHaveValue(1)
    expect(maxField()).toHaveValue(2)
  })

  // https://github.com/virtUOS/transkribierBAR/issues/344: deleting the 1 brought it
  // back, so typing 3 gave 13.
  it('lets a field be cleared and retyped', () => {
    render(<Harness min={1} max={5} />)

    type(minField(), '')
    expect(minField()).toHaveDisplayValue('')

    type(minField(), '3')
    fireEvent.blur(minField())
    expect(minField()).toHaveValue(3)
    expect(maxField()).toHaveValue(5)
  })

  it('leaves the other field alone while a number is being typed', () => {
    render(<Harness min={3} max={5} />)

    type(maxField(), '1')
    expect(minField()).toHaveValue(3)

    type(maxField(), '10')
    fireEvent.blur(maxField())
    expect(minField()).toHaveValue(3)
    expect(maxField()).toHaveValue(10)
  })

  it('raises the maximum to a higher minimum once the minimum is left', () => {
    render(<Harness min={1} max={2} />)

    type(minField(), '13')
    expect(maxField()).toHaveValue(2)

    fireEvent.blur(minField())
    expect(maxField()).toHaveValue(13)
  })

  it('lowers the minimum to a lower maximum once the maximum is left', () => {
    render(<Harness min={5} max={8} />)

    type(maxField(), '2')
    expect(minField()).toHaveValue(5)

    fireEvent.blur(maxField())
    expect(minField()).toHaveValue(2)
  })

  it('puts back the previous value of a field left empty', () => {
    render(<Harness min={4} max={6} />)

    type(minField(), '')
    fireEvent.blur(minField())

    expect(minField()).toHaveValue(4)
  })

  it.each([
    ['25', 20],
    ['0', 1],
    ['2.5', 3],
  ])('turns %s into %i once the field is left', (typed, stored) => {
    render(<Harness min={1} max={20} />)

    type(minField(), typed)
    fireEvent.blur(minField())

    expect(minField()).toHaveValue(stored)
  })

  it('reports both counts as numbers when a field is left', () => {
    const onChange = vi.fn()
    render(<SpeakerFields detectSpeakers minSpeakers={1} maxSpeakers={2} onChange={onChange} />)

    type(minField(), '3')
    fireEvent.blur(minField())

    expect(onChange).toHaveBeenLastCalledWith({ minSpeakers: 3, maxSpeakers: 3 })
  })
})
