import { afterEach, describe, expect, it } from 'vitest'
import { act, renderHook, waitFor } from '@testing-library/react'
import { installFakeWakeLock, removeFakeWakeLock, setPageVisibility } from '../test/fakeWakeLock'
import { useScreenWakeLock } from './useScreenWakeLock'

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)) })

describe('useScreenWakeLock', () => {
  afterEach(() => removeFakeWakeLock())

  it('keeps the screen on while active', async () => {
    const lock = installFakeWakeLock()

    renderHook(() => useScreenWakeLock(true))

    await waitFor(() => expect(lock.held()).toHaveLength(1))
    expect(lock.request).toHaveBeenCalledWith('screen')
  })

  it('takes no lock while inactive', async () => {
    const lock = installFakeWakeLock()

    renderHook(() => useScreenWakeLock(false))
    await flush()

    expect(lock.request).not.toHaveBeenCalled()
  })

  it('lets the screen turn off once inactive', async () => {
    const lock = installFakeWakeLock()
    const { rerender } = renderHook(({ active }) => useScreenWakeLock(active), { initialProps: { active: true } })
    await waitFor(() => expect(lock.held()).toHaveLength(1))

    rerender({ active: false })

    await waitFor(() => expect(lock.held()).toHaveLength(0))
  })

  it('lets the screen turn off when the component goes away', async () => {
    const lock = installFakeWakeLock()
    const { unmount } = renderHook(() => useScreenWakeLock(true))
    await waitFor(() => expect(lock.held()).toHaveLength(1))

    unmount()

    await waitFor(() => expect(lock.held()).toHaveLength(0))
  })

  // The browser releases the lock whenever the page is hidden (another tab or app).
  it('takes the lock again when the page is visible again', async () => {
    const lock = installFakeWakeLock()
    renderHook(() => useScreenWakeLock(true))
    await waitFor(() => expect(lock.held()).toHaveLength(1))

    await act(async () => {
      setPageVisibility('hidden')
      await lock.dropAll()
    })
    expect(lock.held()).toHaveLength(0)
    act(() => setPageVisibility('visible'))

    await waitFor(() => expect(lock.held()).toHaveLength(1))
  })

  it('does not take a second lock while it holds one', async () => {
    const lock = installFakeWakeLock()
    renderHook(() => useScreenWakeLock(true))
    await waitFor(() => expect(lock.held()).toHaveLength(1))

    act(() => setPageVisibility('visible'))
    await flush()

    expect(lock.request).toHaveBeenCalledTimes(1)
  })

  it('does not take the lock again once inactive', async () => {
    const lock = installFakeWakeLock()
    const { rerender } = renderHook(({ active }) => useScreenWakeLock(active), { initialProps: { active: true } })
    await waitFor(() => expect(lock.held()).toHaveLength(1))
    rerender({ active: false })
    await waitFor(() => expect(lock.held()).toHaveLength(0))

    act(() => setPageVisibility('visible'))
    await flush()

    expect(lock.request).toHaveBeenCalledTimes(1)
  })

  // Stop can come before the browser has answered the request.
  it('releases a lock the browser grants after the recording ended', async () => {
    const lock = installFakeWakeLock()
    let grant!: () => void
    lock.request.mockImplementationOnce(() => new Promise((resolve) => {
      grant = () => resolve(lock.newSentinel() as unknown as WakeLockSentinel)
    }))
    const { rerender } = renderHook(({ active }) => useScreenWakeLock(active), { initialProps: { active: true } })
    rerender({ active: false })

    await act(async () => grant())
    await flush()

    expect(lock.held()).toHaveLength(0)
  })

  // A browser refuses the lock with NotAllowedError, e.g. in battery saver mode.
  it('keeps going when the browser refuses the lock, and asks again later', async () => {
    const lock = installFakeWakeLock()
    lock.request.mockRejectedValueOnce(new DOMException('Battery saver', 'NotAllowedError'))
    renderHook(() => useScreenWakeLock(true))
    await flush()
    expect(lock.held()).toHaveLength(0)

    act(() => setPageVisibility('visible'))

    await waitFor(() => expect(lock.held()).toHaveLength(1))
  })

  it('does nothing in a browser without the Screen Wake Lock API', async () => {
    expect('wakeLock' in navigator).toBe(false)

    const { unmount } = renderHook(() => useScreenWakeLock(true))
    act(() => setPageVisibility('visible'))
    await flush()
    unmount()
  })
})
