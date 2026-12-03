import { vi } from 'vitest'

/** A stand-in for the browser's WakeLockSentinel: `release()` ends it once, as the browser does. */
class FakeSentinel extends EventTarget {
  readonly type = 'screen' as const
  released = false
  onrelease: ((this: WakeLockSentinel, ev: Event) => unknown) | null = null

  async release(): Promise<void> {
    if (this.released) return
    this.released = true
    this.dispatchEvent(new Event('release'))
  }
}

export interface FakeWakeLock {
  /** `navigator.wakeLock.request`, to answer one call differently with mockImplementationOnce. */
  request: ReturnType<typeof vi.fn<(type: string) => Promise<WakeLockSentinel>>>
  /** Locks the page holds right now. */
  held: () => FakeSentinel[]
  /** What the browser does when the page is hidden: it releases every lock. */
  dropAll: () => Promise<void>
  /** Hand out a sentinel, for a request answered later. */
  newSentinel: () => FakeSentinel
}

/** jsdom has no Screen Wake Lock API: put a fake one on `navigator` until `removeFakeWakeLock()`. */
export function installFakeWakeLock(): FakeWakeLock {
  const sentinels: FakeSentinel[] = []
  const newSentinel = () => {
    const s = new FakeSentinel()
    sentinels.push(s)
    return s
  }
  const request = vi.fn(async (type: string) => {
    if (type !== 'screen') throw new TypeError(`unsupported wake lock type ${type}`)
    return newSentinel() as unknown as WakeLockSentinel
  })
  Object.defineProperty(navigator, 'wakeLock', { value: { request }, configurable: true })
  return {
    request,
    held: () => sentinels.filter((s) => !s.released),
    dropAll: async () => { await Promise.all(sentinels.map((s) => s.release())) },
    newSentinel,
  }
}

/** Takes the fake off `navigator` and undoes `setPageVisibility`. */
export function removeFakeWakeLock() {
  Reflect.deleteProperty(navigator, 'wakeLock')
  Reflect.deleteProperty(document, 'visibilityState')
}

/** Tell the page it became visible (or hidden), as switching back to the tab or app does. */
export function setPageVisibility(state: DocumentVisibilityState) {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
  document.dispatchEvent(new Event('visibilitychange'))
}
