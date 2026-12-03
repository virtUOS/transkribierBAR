import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useStore } from '../../store'
import i18n from '../../i18n'
import { api, ApiError } from '../../api/client'
import type { SeafileConnection } from '../../api/types'
import { SeafileSection } from './SeafileSection'

vi.mock('../../api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../api/client')>()),
  api: {
    getSeafileConnection: vi.fn(),
    saveSeafileConnection: vi.fn(),
    deleteSeafileConnection: vi.fn(),
  },
}))

const none: SeafileConnection = {
  connected: false, repo_name: null, folder: null, formats: [], include_audio: false,
  auto_save: false, error_code: null, folder_url: null,
}
const connected: SeafileConnection = {
  connected: true, repo_name: 'My Library', folder: '/transkribierBAR', formats: ['txt', 'srt'],
  include_audio: true, auto_save: true, error_code: null, folder_url: 'https://seafile.example/library/1/',
}

const initialState = useStore.getState()

beforeEach(async () => {
  vi.clearAllMocks()
  useStore.setState(initialState, true)
  useStore.setState({ config: { seafile_enabled: true, seafile_name: 'MyShare' } as never })
  await i18n.changeLanguage('en')
})

describe('SeafileSection', () => {
  it('renders nothing when Seafile is not enabled', () => {
    useStore.setState({ config: { seafile_enabled: false, seafile_name: 'MyShare' } as never })
    const { container } = render(<SeafileSection />)
    expect(container).toBeEmptyDOMElement()
    expect(api.getSeafileConnection).not.toHaveBeenCalled()
  })

  it('starts the unconnected form with the backend defaults and sends them with only the token', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    vi.mocked(api.saveSeafileConnection).mockResolvedValue(connected)
    render(<SeafileSection />)
    await screen.findByRole('button', { name: 'Connect' })
    expect(screen.getByLabelText('TXT')).toBeChecked()
    expect(screen.getByLabelText('SRT')).toBeChecked()
    expect(screen.getByLabelText('VTT')).not.toBeChecked()
    expect(screen.getByLabelText('JSON')).not.toBeChecked()
    expect(screen.getByLabelText('Include the recording')).toBeChecked()
    expect(screen.getByLabelText('Save automatically when a transcription finishes')).toBeChecked()
    fireEvent.change(screen.getByLabelText('Library API token'), { target: { value: 'secret' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    await waitFor(() => expect(api.saveSeafileConnection).toHaveBeenCalledWith({
      token: 'secret', folder: '/transkribierBAR', formats: ['txt', 'srt'], include_audio: true, auto_save: true,
    }))
  })

  it.each([
    ['an API error without a code', new ApiError(500, 'Internal Server Error')],
    ['a network error', new TypeError('network')],
    ['an API error with a code that is not a Seafile one', new ApiError(500, 'x', 'internal')],
  ])('says the connection could not be loaded: %s', async (_, error) => {
    vi.mocked(api.getSeafileConnection).mockRejectedValue(error)
    render(<SeafileSection />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The MyShare connection could not be loaded.')
  })

  it('says in German that the connection could not be loaded', async () => {
    await i18n.changeLanguage('de')
    vi.mocked(api.getSeafileConnection).mockRejectedValue(new TypeError('network'))
    render(<SeafileSection />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Die Verbindung zu MyShare konnte nicht geladen werden.')
  })

  it('drops the load failure once connecting works', async () => {
    vi.mocked(api.getSeafileConnection).mockRejectedValue(new TypeError('network'))
    vi.mocked(api.saveSeafileConnection).mockResolvedValue(connected)
    render(<SeafileSection />)
    await screen.findByRole('alert')
    fireEvent.change(screen.getByLabelText('Library API token'), { target: { value: 'secret' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText('My Library')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows the reason when loading the connection fails with a code', async () => {
    vi.mocked(api.getSeafileConnection).mockRejectedValue(new ApiError(502, 'x', 'seafile_unreachable'))
    render(<SeafileSection />)
    expect(await screen.findByRole('alert')).toHaveTextContent('MyShare could not be reached.')
  })

  it('keeps a token typed before the connection arrives', async () => {
    let resolve!: (c: SeafileConnection) => void
    vi.mocked(api.getSeafileConnection).mockReturnValue(new Promise((r) => { resolve = r }))
    render(<SeafileSection />)
    fireEvent.change(screen.getByLabelText('Library API token'), { target: { value: 'secret' } })
    resolve(none)
    await waitFor(() => expect(api.getSeafileConnection).toHaveBeenCalled())
    await act(async () => { await Promise.resolve() })
    expect(screen.getByLabelText('Library API token')).toHaveValue('secret')
  })

  it('connects with the token and options, then shows the library and folder link', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    vi.mocked(api.saveSeafileConnection).mockResolvedValue(connected)
    render(<SeafileSection />)
    const connect = await screen.findByRole('button', { name: 'Connect' })
    expect(connect).toBeDisabled()
    expect(screen.getByLabelText('Library API token')).toHaveAttribute('type', 'password')
    // Browsers ignore "off" on password fields; "new-password" keeps a login password out of it.
    expect(screen.getByLabelText('Library API token')).toHaveAttribute('autocomplete', 'new-password')
    expect(screen.getByLabelText('Folder')).toHaveValue('/transkribierBAR')
    fireEvent.change(screen.getByLabelText('Library API token'), { target: { value: 'secret' } })
    fireEvent.click(screen.getByLabelText('VTT'))
    fireEvent.click(screen.getByLabelText('Include the recording'))
    fireEvent.click(screen.getByLabelText('Save automatically when a transcription finishes'))
    fireEvent.click(connect)
    await waitFor(() => expect(api.saveSeafileConnection).toHaveBeenCalledWith({
      token: 'secret', folder: '/transkribierBAR', formats: ['txt', 'srt', 'vtt'], include_audio: false, auto_save: false,
    }))
    expect(await screen.findByText('My Library')).toBeInTheDocument()
    const link = screen.getByRole('link', { name: /transkribierBAR/ })
    expect(link).toHaveAttribute('href', connected.folder_url)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('keeps at least one format selected', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    render(<SeafileSection />)
    const txt = await screen.findByLabelText('TXT')
    fireEvent.click(screen.getByLabelText('SRT'))
    expect(txt).toBeChecked()
    fireEvent.click(txt)
    expect(txt).toBeChecked()
  })

  it('shows the read-only message and keeps the form on a 422', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    vi.mocked(api.saveSeafileConnection).mockRejectedValue(new ApiError(422, 'x', 'seafile_read_only'))
    render(<SeafileSection />)
    fireEvent.change(await screen.findByLabelText('Library API token'), { target: { value: 'secret' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('read-write')
    expect(screen.getByRole('button', { name: 'Connect' })).toBeEnabled()
    expect(screen.getByLabelText('Library API token')).toHaveValue('secret')
  })

  it('shows the generic failure for a network error', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    vi.mocked(api.saveSeafileConnection).mockRejectedValue(new TypeError('network'))
    render(<SeafileSection />)
    fireEvent.change(await screen.findByLabelText('Library API token'), { target: { value: 's' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Saving to MyShare failed.')
  })

  it('saves changes without a token and always sends the folder', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.saveSeafileConnection).mockResolvedValue({ ...connected, auto_save: false })
    render(<SeafileSection />)
    await screen.findByText('My Library')
    fireEvent.click(screen.getByLabelText('Save automatically when a transcription finishes'))
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(api.saveSeafileConnection).toHaveBeenCalledWith({
      folder: '/transkribierBAR', formats: ['txt', 'srt'], include_audio: true, auto_save: false,
    }))
  })

  it('disconnects only after confirmation', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue(connected)
    vi.mocked(api.deleteSeafileConnection).mockResolvedValue()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    render(<SeafileSection />)
    const button = await screen.findByRole('button', { name: 'Disconnect' })
    fireEvent.click(button)
    expect(confirm).toHaveBeenCalledOnce()
    expect(api.deleteSeafileConnection).not.toHaveBeenCalled()
    fireEvent.click(button)
    await waitFor(() => expect(api.deleteSeafileConnection).toHaveBeenCalledOnce())
    expect(await screen.findByRole('button', { name: 'Connect' })).toBeInTheDocument()
  })

  it('shows the reconnect message and a token field when the connection has an error', async () => {
    vi.mocked(api.getSeafileConnection).mockResolvedValue({ ...connected, error_code: 'seafile_unauthorized' })
    vi.mocked(api.saveSeafileConnection).mockResolvedValue(connected)
    render(<SeafileSection />)
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid or was revoked')
    fireEvent.change(screen.getByLabelText('Library API token'), { target: { value: 'new' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(api.saveSeafileConnection).toHaveBeenCalledWith(
      expect.objectContaining({ token: 'new', folder: '/transkribierBAR' }),
    ))
  })

  it('renders German text', async () => {
    await i18n.changeLanguage('de')
    vi.mocked(api.getSeafileConnection).mockResolvedValue(none)
    render(<SeafileSection />)
    expect(await screen.findByRole('button', { name: 'Verbinden' })).toBeInTheDocument()
  })
})
