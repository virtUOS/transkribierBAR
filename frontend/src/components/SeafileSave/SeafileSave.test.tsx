import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useStore } from '../../store'
import i18n from '../../i18n'
import { api, ApiError } from '../../api/client'
import type { SeafileConnection, SeafileExport } from '../../api/types'
import { SeafileSave } from './SeafileSave'

vi.mock('../../api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../api/client')>()),
  api: {
    getSeafileConnection: vi.fn(),
    getSeafileExport: vi.fn(),
    saveToSeafile: vi.fn(),
    listAnalyses: vi.fn(),
    getAnalysis: vi.fn(),
  },
}))

const none: SeafileConnection = {
  connected: false, repo_name: null, folder: null, formats: [], include_audio: false,
  auto_save: false, error_code: null, folder_url: null,
}
const connected: SeafileConnection = {
  connected: true, repo_name: 'Lib', folder: '/x', formats: ['txt'], include_audio: false,
  auto_save: false, error_code: null, folder_url: 'https://seafile.example/lib/1/',
}
const noExport: SeafileExport = { status: 'none', saved_at: null, error_code: null, folder_url: null }
const saving: SeafileExport = { ...noExport, status: 'saving' }
const saved: SeafileExport = {
  status: 'saved', saved_at: '2026-12-03 10:00:00', error_code: null, folder_url: 'https://seafile.example/lib/1/talk/',
}

const initialState = useStore.getState()

beforeEach(async () => {
  // Also drops the queued mockResolvedValueOnce answers a test did not use.
  vi.resetAllMocks()
  useStore.setState(initialState, true)
  useStore.setState({
    config: { seafile_enabled: true, seafile_name: 'MyShare' } as never,
    transcriptionResult: { utterances: [{ start: 0, end: 1, text: 'Hello', speaker: null }] } as never,
    file: { original_filename: 'talk.mp3' } as never,
  })
  vi.mocked(api.listAnalyses).mockResolvedValue([])
  await i18n.changeLanguage('en')
})
afterEach(() => vi.useRealTimers())

describe('SeafileSave', () => {
  it('offers to connect when no library is connected and opens Settings', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    render(<SeafileSave transcriptionId="t1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Connect MyShare' }))
    expect(useStore.getState().currentView).toBe('settings')
    expect(screen.queryByRole('button', { name: 'Save to MyShare' })).not.toBeInTheDocument()
  })

  it('shows the connection problem with a connect button', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue({ ...connected, error_code: 'seafile_unauthorized' })
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    render(<SeafileSave transcriptionId="t1" />)
    expect(await screen.findByText(/token is invalid or was revoked/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Connect MyShare' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save to MyShare' })).not.toBeInTheDocument()
  })

  it('posts the built files and shows the saved line with the folder link', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    vi.mocked(api.saveToSeafile).mockResolvedValue(saved)
    render(<SeafileSave transcriptionId="t1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Save to MyShare' }))
    await waitFor(() => expect(api.saveToSeafile).toHaveBeenCalledWith('t1', [{ name: 'talk.txt', content: 'Hello' }]))
    expect(await screen.findByText(/Saved to MyShare/)).toBeInTheDocument()
    const link = screen.getByRole('link')
    expect(link).toHaveAttribute('href', 'https://seafile.example/lib/1/talk/')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('includes every analysis rendered as markdown', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    vi.mocked(api.saveToSeafile).mockResolvedValue(saved)
    vi.mocked(api.listAnalyses).mockResolvedValue([{ id: 'a1', template: 'summary' } as never])
    vi.mocked(api.getAnalysis).mockResolvedValue('plain result')
    render(<SeafileSave transcriptionId="t1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Save to MyShare' }))
    await waitFor(() => expect(api.saveToSeafile).toHaveBeenCalled())
    const files = vi.mocked(api.saveToSeafile).mock.calls[0][1]
    expect(files.map((f) => f.name)).toEqual(['talk.txt', 'talk_analysis_summary.md'])
  })

  it('disables the button while there are unsaved edits', async () => {
    useStore.setState({ unsavedEdits: true })
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    render(<SeafileSave transcriptionId="t1" />)
    const button = await screen.findByRole('button', { name: 'Save to MyShare' })
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('title', 'Save your edits first.')
  })

  it('polls while saving and stops once saved', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValueOnce(saving).mockResolvedValue(saved)
    render(<SeafileSave transcriptionId="t1" />)
    expect(await screen.findByText('Saving to MyShare…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save to MyShare' })).toBeDisabled()
    await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
    expect(await screen.findByText(/Saved to MyShare/)).toBeInTheDocument()
    const calls = vi.mocked(api.getSeafileExport).mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(6000) })
    expect(api.getSeafileExport).toHaveBeenCalledTimes(calls)
  })

  describe('waiting for the automatic copy', () => {
    const autoSaving: SeafileConnection = { ...connected, auto_save: true }
    const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      useStore.setState({ transcriptionId: 't1', transcriptionTitle: null })
    })

    it('polls while nothing is saved yet, then shows saving and saved', async () => {
      vi.mocked(api.getSeafileConnection).mockResolvedValue(autoSaving)
      vi.mocked(api.getSeafileExport)
        .mockResolvedValueOnce(noExport) // on opening: the copy waits for the title
        .mockResolvedValueOnce(noExport)
        .mockResolvedValueOnce(saving)
        .mockResolvedValue(saved)
      render(<SeafileSave transcriptionId="t1" />)
      await screen.findByRole('button', { name: 'Save to MyShare' })
      await advance(2000)
      expect(screen.queryByText('Saving to MyShare…')).not.toBeInTheDocument()
      await advance(2000)
      expect(screen.getByText('Saving to MyShare…')).toBeInTheDocument()
      await advance(2000)
      expect(screen.getByText(/Saved to MyShare/)).toBeInTheDocument()
      const calls = vi.mocked(api.getSeafileExport).mock.calls.length
      await advance(10_000)
      expect(api.getSeafileExport).toHaveBeenCalledTimes(calls)
    })

    it('stops after three minutes', async () => {
      vi.mocked(api.getSeafileConnection).mockResolvedValue(autoSaving)
      vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
      render(<SeafileSave transcriptionId="t1" />)
      await screen.findByRole('button', { name: 'Save to MyShare' })
      await advance(3 * 60_000)
      const calls = vi.mocked(api.getSeafileExport).mock.calls.length
      expect(calls).toBeGreaterThanOrEqual(85)
      expect(calls).toBeLessThanOrEqual(91) // the first load and one request every 2 s
      await advance(60_000)
      expect(api.getSeafileExport).toHaveBeenCalledTimes(calls)
    })

    it('does not poll when the automatic copy is off', async () => {
      vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
      vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
      render(<SeafileSave transcriptionId="t1" />)
      await screen.findByRole('button', { name: 'Save to MyShare' })
      await advance(10_000)
      expect(api.getSeafileExport).toHaveBeenCalledTimes(1)
    })

    it('asks again as soon as the generated title arrives', async () => {
      vi.mocked(api.getSeafileConnection).mockResolvedValue(autoSaving)
      vi.mocked(api.getSeafileExport).mockResolvedValueOnce(noExport).mockResolvedValue(saving)
      render(<SeafileSave transcriptionId="t1" />)
      await screen.findByRole('button', { name: 'Save to MyShare' })
      expect(api.getSeafileExport).toHaveBeenCalledTimes(1)
      act(() => { useStore.getState().setTranscriptionTitle('Weekly meeting') })
      await waitFor(() => expect(api.getSeafileExport).toHaveBeenCalledTimes(2))
      expect(await screen.findByText('Saving to MyShare…')).toBeInTheDocument()
    })
  })

  it('treats an already running save as saving, not as an error', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    vi.mocked(api.saveToSeafile).mockRejectedValue(new ApiError(409, 'busy', 'seafile_save_in_progress'))
    render(<SeafileSave transcriptionId="t1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Save to MyShare' }))
    expect(await screen.findByText('Saving to MyShare…')).toBeInTheDocument()
    expect(screen.queryByText('A save is already running.')).not.toBeInTheDocument()
  })

  it('shows the localized reason of a failed export and keeps the button available', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValue({ ...noExport, status: 'failed', error_code: 'seafile_quota_exceeded' })
    render(<SeafileSave transcriptionId="t1" />)
    expect(await screen.findByText('The library is over its quota.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save to MyShare' })).toBeEnabled()
  })

  it.each([
    ['an API error without a code', new ApiError(500, 'Internal Server Error')],
    ['a network error', new TypeError('network')],
  ])('says the status could not be loaded instead of showing nothing: %s', async (_, error) => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockRejectedValue(error)
    render(<SeafileSave transcriptionId="t1" />)
    expect(await screen.findByText('The MyShare status could not be loaded.')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('shows the reason when loading the status fails with a Seafile code', async () => {
    vi.mocked(api.getSeafileConnection).mockRejectedValue(new ApiError(502, 'x', 'seafile_unreachable'))
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    render(<SeafileSave transcriptionId="t1" />)
    expect(await screen.findByText('MyShare could not be reached.')).toBeInTheDocument()
  })

  it('says in German that the status could not be loaded', async () => {
    await i18n.changeLanguage('de')
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockRejectedValue(new TypeError('network'))
    render(<SeafileSave transcriptionId="t1" />)
    expect(await screen.findByText('Der Status in MyShare konnte nicht geladen werden.')).toBeInTheDocument()
  })

  it('shows the generic reason when the save request itself fails', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.getSeafileExport).mockResolvedValue(noExport)
    vi.mocked(api.saveToSeafile).mockRejectedValue(new Error('network'))
    render(<SeafileSave transcriptionId="t1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Save to MyShare' }))
    expect(await screen.findByText('Saving to MyShare failed.')).toBeInTheDocument()
  })
})
