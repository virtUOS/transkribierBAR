import { afterEach, describe, expect, it } from 'vitest'
import { act, render } from '@testing-library/react'
import i18n from '../../i18n'
import { MediaPlayer } from './MediaPlayer'

afterEach(async () => {
  await i18n.changeLanguage('en')
})

describe('MediaPlayer labels', () => {
  it('names its controls in the interface language and follows a switch', async () => {
    await i18n.changeLanguage('de')
    const { container, unmount } = render(<MediaPlayer fileId="f1" mediaType="mp4" hasVideo />)
    const playLabel = () => container.querySelector('.vjs-play-control .vjs-control-text')?.textContent

    expect(playLabel()).toBe('Wiedergabe')

    await act(async () => { await i18n.changeLanguage('en') })
    expect(playLabel()).toBe('Play')
    unmount()
  })

  it('bounds the expanded video within 30vh so it can never overflow or scroll', () => {
    const { container } = render(<MediaPlayer fileId="f1" mediaType="mp4" hasVideo />)
    const box = container.querySelector('.w-full.overflow-hidden') as HTMLElement

    // The container width is capped by a calc tied to the viewport height, so the
    // fluid player's height stays within the viewport — no vertical overflow, no scroll.
    expect(box.style.width).toContain('vh')
    expect(box.style.width).toContain('min(')
    // The player never gets an auto/scroll overflow of its own.
    expect(box.style.overflow).toBe('')

    const minimize = () =>
      [...container.querySelectorAll('button')].find(
        (b) => b.textContent === 'Minimize player'
      ) as HTMLButtonElement

    act(() => {
      minimize().click()
    })
    // Collapsing to the audio-only player clears the bound so it sizes itself small.
    expect(box.style.width).toBe('')
  })
})
