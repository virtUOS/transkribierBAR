import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useStore } from '../../store'
import { api } from '../../api/client'
import i18n from '../../i18n'
import { TranscriptionList } from './TranscriptionList'
import type { TranscriptionListItem } from '../../api/types'

vi.mock('../../api/client', () => ({
  api: {
    listTranscriptions: vi.fn(),
    getTranscription: vi.fn(),
    getRefinement: vi.fn(),
    getTranslation: vi.fn(),
    deleteTranscription: vi.fn(),
    renameFile: vi.fn(),
    renameTitle: vi.fn(),
  },
}))

const DAY_MS = 24 * 60 * 60 * 1000

function item(id: string, status: string = 'completed', expiresAt = '2026-04-01T00:00:00Z', title: string | null = null): TranscriptionListItem {
  return {
    id,
    file_id: `f-${id}`,
    original_filename: `${id}.mp3`,
    status,
    language: 'en',
    model: 'm',
    created_at: '2026-01-01T00:00:00Z',
    file_size: 1,
    expires_at: expiresAt,
    archived: false,
    title,
    has_video: false,
  }
}

async function openItem(name: string, items: TranscriptionListItem[]) {
  vi.mocked(api.listTranscriptions).mockResolvedValue(items)
  render(<TranscriptionList />)
  fireEvent.click(await screen.findByText(name))
  await waitFor(() => expect(useStore.getState().currentView).toBe('detail'))
}

describe('TranscriptionList opening a transcription', () => {
  beforeEach(() => {
    cleanup()
    vi.clearAllMocks()
    useStore.getState().reset()
  })

  it('opening a processing transcription after a translated one leaves no translated rows', async () => {
    useStore.setState({
      translatedUtterances: [{ start: 0, end: 1, text: 'old' }] as never,
      translationLanguage: 'de',
      activeView: 'translated',
    })
    await openItem('p1.mp3', [item('p1', 'processing')])
    const s = useStore.getState()
    expect(s.translatedUtterances).toBeNull()
    expect(s.activeView).toBe('original')
  })

  it('opening another transcription after leaving with unsaved edits clears the stale unsaved flag', async () => {
    useStore.setState({ unsavedEdits: true, currentView: 'archive' })
    await openItem('p2.mp3', [item('p2', 'processing')])
    expect(useStore.getState().leaveReason()).toBeNull()
  })

  it('ignores a transcription that finishes loading after another one was opened', async () => {
    const resultFor = (id: string) => ({
      id, status: 'completed', utterances: [], text: id, language: 'en',
      speaker_mappings: { [id]: id }, summary: null, protocol: null,
    })
    let resolveA!: (r: ReturnType<typeof resultFor>) => void
    vi.mocked(api.getTranscription).mockImplementation((id: string) =>
      id === 'a'
        ? new Promise((resolve) => { resolveA = resolve as typeof resolveA })
        : Promise.resolve(resultFor(id) as never),
    )
    vi.mocked(api.getRefinement).mockRejectedValue(new Error('none'))
    vi.mocked(api.getTranslation).mockRejectedValue(new Error('none'))
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed'), item('b', 'completed')])
    render(<TranscriptionList />)

    fireEvent.click(await screen.findByText('a.mp3'))
    await waitFor(() => expect(api.getTranscription).toHaveBeenCalledWith('a'))
    fireEvent.click(await screen.findByText('b.mp3'))
    await waitFor(() => expect(useStore.getState().transcriptionResult?.id).toBe('b'))

    resolveA(resultFor('a'))
    await new Promise((r) => setTimeout(r, 20))

    const s = useStore.getState()
    expect(s.transcriptionId).toBe('b')
    expect(s.transcriptionResult?.id).toBe('b')
    expect(s.speakerMappings).toEqual({ b: 'b' })
    expect(api.getRefinement).not.toHaveBeenCalledWith('a')
    expect(api.getTranslation).not.toHaveBeenCalledWith('a')
  })
})

describe('TranscriptionList status badge', () => {
  beforeEach(() => {
    cleanup()
    vi.clearAllMocks()
    useStore.getState().reset()
  })

  afterEach(async () => {
    await i18n.changeLanguage('en')
  })

  it('shows German status labels', async () => {
    await i18n.changeLanguage('de')
    vi.mocked(api.listTranscriptions).mockResolvedValue([
      item('a', 'completed'),
      item('b', 'failed'),
      item('c', 'pending'),
      item('d', 'processing'),
      item('e', 'weird'),
    ])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')
    expect(screen.getByText('Abgeschlossen')).toBeInTheDocument()
    expect(screen.getByText('Fehlgeschlagen')).toBeInTheDocument()
    expect(screen.getByText('Wartend')).toBeInTheDocument()
    expect(screen.getByText('In Bearbeitung')).toBeInTheDocument()
    expect(screen.getByText('weird')).toBeInTheDocument()
  })

  it('formats the creation date in the UI language', async () => {
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')
    expect(screen.queryByText(/\d{2}\.\d{2}\.\d{4}/)).not.toBeInTheDocument()
    expect(screen.getByText(new Date('2026-01-01T00:00:00Z').toLocaleDateString('en'))).toBeInTheDocument()
  })

  it('shows English status labels', async () => {
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')
    expect(screen.getByText('Completed')).toBeInTheDocument()
  })
})

describe('TranscriptionList retention indicator', () => {
  beforeEach(() => {
    cleanup()
    vi.clearAllMocks()
    useStore.getState().reset()
  })

  afterEach(async () => {
    await i18n.changeLanguage('en')
  })

  it('shows the creation date and the expiration date', async () => {
    const future = new Date(Date.now() + 5 * DAY_MS).toISOString()
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed', future)])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')
    // Creation date is shown, formatted in the UI language.
    expect(screen.getByText(new Date('2026-01-01T00:00:00Z').toLocaleDateString('en'))).toBeInTheDocument()
    // The retention date is a distinct, labeled value in the same row.
    const expires = document.querySelector('[data-help="archive-expires"]') as HTMLElement
    expect(expires.textContent).toContain(new Date(future).toLocaleDateString('en'))
  })

  it('colors the retention indicator red when less than a day is left', async () => {
    const soon = new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString()
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed', soon)])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')
    const expires = document.querySelector('[data-help="archive-expires"]') as HTMLElement
    expect(expires.className).toContain('text-red-400')
  })

  it('keeps the retention indicator neutral when it has not expired', async () => {
    const future = new Date(Date.now() + 5 * DAY_MS).toISOString()
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed', future)])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')
    const expires = document.querySelector('[data-help="archive-expires"]') as HTMLElement
    expect(expires.className).toContain('text-gray-500')
    expect(expires.className).not.toContain('text-red-400')
  })
})

describe('TranscriptionList per-entry delete', () => {
  beforeEach(() => {
    cleanup()
    vi.clearAllMocks()
    useStore.getState().reset()
    return i18n.changeLanguage('en')
  })

  it('asks before deleting and removes the row on confirm', async () => {
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(api.deleteTranscription).mockResolvedValue({ status: 'deleted' } as never)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Delete transcription').click()
    expect(confirmSpy).toHaveBeenCalledTimes(1)
    await waitFor(() => expect(api.deleteTranscription).toHaveBeenCalledWith('a'))
    expect(useStore.getState().transcriptionHistory).not.toContainEqual(expect.objectContaining({ id: 'a' }))
  })

  it('does not delete when the confirmation is declined', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Delete transcription').click()
    expect(api.deleteTranscription).not.toHaveBeenCalled()
    expect(useStore.getState().transcriptionHistory).toContainEqual(expect.objectContaining({ id: 'a' }))
  })

  it('does not remove the row when the delete fails', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(api.deleteTranscription).mockRejectedValue(new Error('network'))
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Delete transcription').click()
    await waitFor(() => expect(api.deleteTranscription).toHaveBeenCalledWith('a'))
    // The row is removed only after the server confirms, so a failed delete leaves it.
    expect(useStore.getState().transcriptionHistory).toContainEqual(expect.objectContaining({ id: 'a' }))
  })
})

describe('TranscriptionList rename dialog', () => {
  beforeEach(() => {
    cleanup()
    vi.clearAllMocks()
    useStore.getState().reset()
    return i18n.changeLanguage('en')
  })

  function field(sel: string): HTMLInputElement {
    return document.querySelector(sel) as HTMLInputElement
  }

  it('opens a dialog with the title and filename pre-filled', async () => {
    vi.mocked(api.renameTitle).mockResolvedValue({ status: 'ok' } as never)
    vi.mocked(api.renameFile).mockResolvedValue({ id: 'f-a', original_filename: 'a.mp3', media_type: 'mp3', file_size: 1, has_video: false } as never)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed', undefined, 'Old title')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Rename').click()
    expect(screen.getByText('Rename')).toBeInTheDocument()
    expect(field('[data-help="archive-edit-title"]').value).toBe('Old title')
    expect(field('[data-help="archive-edit-filename"]').value).toBe('a')
  })

  it('saves both the title and the filename together', async () => {
    vi.mocked(api.renameTitle).mockResolvedValue({ status: 'ok' } as never)
    vi.mocked(api.renameFile).mockResolvedValue({ id: 'f-a', original_filename: 'new.mp3', media_type: 'mp3', file_size: 1, has_video: false } as never)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed', undefined, 'Old title')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Rename').click()
    fireEvent.change(field('[data-help="archive-edit-title"]'), { target: { value: 'New title' } })
    fireEvent.change(field('[data-help="archive-edit-filename"]'), { target: { value: 'new' } })
    fireEvent.click(document.querySelector('[data-help="archive-edit-save"]') as HTMLButtonElement)

    await waitFor(() => {
      expect(api.renameTitle).toHaveBeenCalledWith('a', 'New title')
      expect(api.renameFile).toHaveBeenCalledWith('f-a', 'new')
    })
    // The dialog closes on a successful save.
    expect(document.querySelector('[data-help="archive-edit-save"]')).toBeNull()
    const updated = useStore.getState().transcriptionHistory.find((h) => h.id === 'a')
    expect(updated?.title).toBe('New title')
    expect(updated?.original_filename).toBe('new.mp3')
  })

  it('keeps the original filename extension when renaming', async () => {
    vi.mocked(api.renameTitle).mockResolvedValue({ status: 'ok' } as never)
    vi.mocked(api.renameFile).mockResolvedValue({ id: 'f-a', original_filename: 'renamed.mp3', media_type: 'mp3', file_size: 1, has_video: false } as never)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Rename').click()
    // The filename field shows only the base name; the extension is shown but not editable.
    expect(field('[data-help="archive-edit-filename"]').value).toBe('a')
    expect(screen.getByText('.mp3')).toBeInTheDocument()
    fireEvent.change(field('[data-help="archive-edit-filename"]'), { target: { value: 'renamed' } })
    fireEvent.click(document.querySelector('[data-help="archive-edit-save"]') as HTMLButtonElement)

    await waitFor(() => expect(api.renameFile).toHaveBeenCalledWith('f-a', 'renamed'))
  })

  it('does not send an empty title when only the filename changes', async () => {
    // An untitled item starts the title field as '' while its title is null;
    // changing only the filename must not send a renameTitle to store an empty title.
    vi.mocked(api.renameTitle).mockResolvedValue({ status: 'ok' } as never)
    vi.mocked(api.renameFile).mockResolvedValue({ id: 'f-a', original_filename: 'renamed.mp3', media_type: 'mp3', file_size: 1, has_video: false } as never)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Rename').click()
    fireEvent.change(field('[data-help="archive-edit-filename"]'), { target: { value: 'renamed' } })
    fireEvent.click(document.querySelector('[data-help="archive-edit-save"]') as HTMLButtonElement)

    await waitFor(() => expect(api.renameFile).toHaveBeenCalledWith('f-a', 'renamed'))
    expect(api.renameTitle).not.toHaveBeenCalled()
  })

  it('shows the error text in the dialog when the save fails', async () => {
    vi.mocked(api.renameTitle).mockRejectedValue(new Error('title rejected'))
    vi.mocked(api.renameFile).mockResolvedValue({ status: 'ok' } as never)
    vi.mocked(api.listTranscriptions).mockResolvedValue([item('a', 'completed', undefined, 'Old title')])
    render(<TranscriptionList />)
    await screen.findByText('a.mp3')

    await screen.getByTitle('Rename').click()
    fireEvent.change(field('[data-help="archive-edit-title"]'), { target: { value: 'New title' } })
    fireEvent.click(document.querySelector('[data-help="archive-edit-save"]') as HTMLButtonElement)

    await waitFor(() => expect(api.renameTitle).toHaveBeenCalledWith('a', 'New title'))
    // The dialog stays open and tells the user what happened.
    expect(screen.getByText('title rejected')).toBeInTheDocument()
    expect(document.querySelector('[data-help="archive-edit-save"]')).toBeInTheDocument()
  })
})
