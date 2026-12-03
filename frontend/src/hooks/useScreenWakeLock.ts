import { useEffect } from 'react'

/**
 * Keeps the screen on while `active`, through the Screen Wake Lock API: on phones the
 * browser can stop capturing audio once the screen turns off (#343). The browser drops
 * the lock whenever the page is hidden, so it is taken again when the page is visible.
 * Without the API, or when the browser refuses (battery saver, hidden page), nothing
 * else happens.
 */
export function useScreenWakeLock(active: boolean): void {
  useEffect(() => {
    if (!active || !('wakeLock' in navigator)) return
    let sentinel: WakeLockSentinel | null = null
    let requesting = false
    let ended = false

    const acquire = async () => {
      if (requesting || (sentinel && !sentinel.released)) return
      requesting = true
      try {
        const granted = await navigator.wakeLock.request('screen')
        if (ended) void granted.release()
        else sentinel = granted
      } catch {
        // Refused: asked again the next time the page becomes visible.
      } finally {
        requesting = false
      }
    }
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') void acquire()
    }

    void acquire()
    document.addEventListener('visibilitychange', onVisibilityChange)
    return () => {
      ended = true
      document.removeEventListener('visibilitychange', onVisibilityChange)
      void sentinel?.release()
    }
  }, [active])
}
