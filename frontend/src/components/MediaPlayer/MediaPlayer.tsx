import { useEffect, useRef, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '../Button'

import videojs from 'video.js'
import videojsGerman from 'video.js/dist/lang/de.json'
import 'video.js/dist/video-js.css'
import { useStore } from '../../store'
import { api } from '../../api/client'
import { formatVttTime } from '../../utils/format'
import type { Utterance } from '../../api/types'

// The player's own labels (Play, Mute, …) in German; English is built in
videojs.addLanguage('de', videojsGerman)

const mimeTypes: Record<string, string> = {
  mp4: 'video/mp4',
  webm: 'video/webm',
  mov: 'video/quicktime',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
  m4a: 'audio/mp4',
  aac: 'audio/aac',
  opus: 'audio/ogg',
  ogg: 'audio/ogg',
}

function generateVtt(utterances: Utterance[], speakerMappings: Record<string, string>): string {
  let vtt = 'WEBVTT\n\n'
  for (const u of utterances) {
    const start = formatVttTime(u.start)
    const end = formatVttTime(u.end)
    const speaker = u.speaker ? (speakerMappings[u.speaker] || u.speaker) : ''
    const prefix = speaker ? `[${speaker}]: ` : ''
    vtt += `${start} --> ${end}\n${prefix}${u.text}\n\n`
  }
  return vtt
}

interface Props {
  fileId: string
  mediaType: string
  hasVideo: boolean
  onCollapsedChange?: (collapsed: boolean) => void
}

export function MediaPlayer({ fileId, mediaType, hasVideo, onCollapsedChange }: Props) {
  const { t, i18n } = useTranslation()
  const language = i18n.resolvedLanguage
  const containerRef = useRef<HTMLDivElement | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const playerRef = useRef<ReturnType<typeof videojs> | null>(null)
  const trackRef = useRef<HTMLTrackElement | null>(null)
  const blobUrlRef = useRef<string | null>(null)
  const setCurrentTime = useStore((s) => s.setCurrentTime)
  const seekTo = useStore((s) => s.seekTo)
  const setSeekTo = useStore((s) => s.setSeekTo)
  const transcriptionResult = useStore((s) => s.transcriptionResult)
  const speakerMappings = useStore((s) => s.speakerMappings)

  const [playbackErrorKey, setPlaybackErrorKey] = useState<string | null>(null)
  const [mediaNotFound, setMediaNotFound] = useState(false)
  const [collapsed, setCollapsed] = useState(false)

  const toggleCollapsed = () => {
    const next = !collapsed
    setCollapsed(next)
    onCollapsedChange?.(next)
    const player = playerRef.current
    if (player) {
      player.audioOnlyMode(next)
    }
  }

  const mediaUrl = api.getMediaUrl(fileId)

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    // Dispose previous player if it exists (e.g. when fileId changes)
    if (playerRef.current) {
      playerRef.current.dispose()
      playerRef.current = null
      videoRef.current = null
      container.innerHTML = ''
    }

    // Create video element imperatively — video.js dispose() removes it
    // from the DOM, so a JSX <video ref> would go stale across re-renders
    const videoEl = document.createElement('video')
    videoEl.classList.add('video-js', 'vjs-theme-city')
    container.appendChild(videoEl)
    videoRef.current = videoEl

    const player = videojs(videoEl, {
      language: i18n.resolvedLanguage,
      controls: true,
      responsive: true,
      fluid: true,
      sources: [{
        src: mediaUrl,
        type: mimeTypes[mediaType] || 'audio/mpeg',
      }],
      ...(hasVideo ? {} : { audioOnlyMode: true, height: 50 }),
    })

    player.on('timeupdate', () => {
      setCurrentTime(Math.floor(player.currentTime()! * 1000))
    })

    let triedFallback = false
    player.on('error', () => {
      const error = player.error()
      const isNotFound = error?.code === 4 // MEDIA_ERR_SRC_NOT_SUPPORTED (covers 404)

      if (!triedFallback) {
        triedFallback = true
        player.src({ src: api.getMediaFallbackUrl(fileId), type: 'audio/mpeg' })
        if (hasVideo) {
          player.audioOnlyMode(true)
        }
      } else {
        if (isNotFound) {
          setMediaNotFound(true)
          setPlaybackErrorKey('player.mediaNotFound')
        } else {
          setPlaybackErrorKey('player.playbackFailed')
        }
      }
    })

    playerRef.current = player

    // Only dispose on actual unmount (component removed from DOM),
    // not on StrictMode's dev-only remount cycle
    return () => {
      // Defer disposal — if React is about to remount (StrictMode),
      // the next effect will handle cleanup before re-init
      if (blobUrlRef.current) {
        URL.revokeObjectURL(blobUrlRef.current)
        blobUrlRef.current = null
      }
    }
  }, [fileId, mediaType, hasVideo, mediaUrl, setCurrentTime, i18n])

  // A language switch while the player is open relabels its controls
  useEffect(() => {
    if (language) playerRef.current?.language(language)
  }, [language])

  // Dispose player on actual component unmount
  useEffect(() => {
    return () => {
      if (playerRef.current) {
        playerRef.current.dispose()
        playerRef.current = null
        videoRef.current = null
      }
    }
  }, [])

  // Generate and update captions track reactively from store data
  const vttContent = useMemo(() => {
    if (!hasVideo || collapsed || !transcriptionResult?.utterances?.length) return null
    return generateVtt(transcriptionResult.utterances, speakerMappings)
  }, [hasVideo, collapsed, transcriptionResult, speakerMappings])

  useEffect(() => {
    const player = playerRef.current
    if (!player || !hasVideo) return

    player.ready(() => {
      // Always remove old track first
      if (trackRef.current) {
        player.removeRemoteTextTrack(trackRef.current as unknown as ReturnType<typeof player.addRemoteTextTrack>)
        trackRef.current = null
      }
      if (blobUrlRef.current) {
        URL.revokeObjectURL(blobUrlRef.current)
        blobUrlRef.current = null
      }

      if (!vttContent) return

      // Create new blob URL and track
      const blob = new Blob([vttContent], { type: 'text/vtt' })
      const url = URL.createObjectURL(blob)
      blobUrlRef.current = url

      const trackEl = player.addRemoteTextTrack({
        kind: 'captions',
        srclang: 'auto',
        // Named when the track is built: rebuilding it on a language switch would turn subtitles off
        label: i18n.t('player.subtitles'),
        src: url,
        default: false,
      }, false)

      trackRef.current = trackEl as unknown as HTMLTrackElement
    })
  }, [vttContent, hasVideo, i18n])

  useEffect(() => {
    if (seekTo !== null && playerRef.current) {
      playerRef.current.currentTime(seekTo / 1000)
      if (playerRef.current.paused()) {
        playerRef.current.play()
      }
      setSeekTo(null)
    }
  }, [seekTo, setSeekTo])

  const handleDownload = () => {
    const a = document.createElement('a')
    a.href = mediaUrl
    a.download = ''
    a.click()
  }

  return (
    <div data-help="player" className={`mx-6 my-2 ${hasVideo ? 'flex flex-col items-left' : ''}`}>
      {playbackErrorKey && (
        <div className="p-4 bg-gray-800 rounded-lg border border-gray-700 text-center w-full">
          <p className="text-gray-400 text-sm">{t(playbackErrorKey)}</p>
          {mediaNotFound && (
            <Button
              onClick={handleDownload}
              variant="secondary"
              className="mt-2 px-3 py-1"
            >
              {t('player.download')}
            </Button>
          )}
        </div>
      )}
      {/* Recording actions grouped as one unit at the left: download plus the show/minimize toggle. */}
      <div className="flex items-center gap-2 px-1">
        <Button
          aria-label={t('player.download')}
          title={t('player.download')}
          onClick={handleDownload}
          variant="icon"
          className="p-2"
        >
          <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 3v12m0 0l-4-4m4 4l4-4M5 21h14" />
          </svg>
        </Button>
        {hasVideo && !playbackErrorKey && (
          <Button
            aria-label={collapsed ? t('player.showVideo') : t('player.minimize')}
            title={collapsed ? t('player.showVideo') : t('player.minimize')}
            onClick={toggleCollapsed}
            variant="icon"
            className="p-2"
          >
            {!collapsed ? (
              // Show video: an open eye.
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                <path d="M15.19,14.69q1.31-1.31 1.31-3.19T15.19,8.31T12,7T8.81,8.31T7.5,11.5t1.31,3.19T12,16t3.19-1.31Zm-5.1-1.28Q9.3,12.63 9.3,11.5t0.79-1.91T12,8.8t1.91,0.79q0.79,0.79 0.79,1.91t-0.79,1.91T12,14.2t-1.91-0.79ZM5.35,16.96Q2.35,14.93 1,11.5Q2.35,8.07 5.35,6.04T12,4t6.65,2.04T23,11.5q-1.35,3.42-4.35,5.46T12,19T5.35,16.96ZM12,11.5Zm5.19,4.01q2.36-1.49 3.61-4.01q-1.25-2.53-3.61-4.01T12,6Q9.18,6 6.81,7.49T3.2,11.5q1.25,2.52 3.61,4.01T12,17t5.19-1.49Z" />
              </svg>
            ) : (
              // Minimize: an eye with a diagonal line through it.
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor">
                <path d="M16.1,13.3l-1.45-1.45q0.22-1.18-0.67-2.2q-0.9-1.02-2.33-0.8L10.2,7.4q0.42-0.2 0.86-0.3T12,7q1.88,0 3.19,1.31T16.5,11.5q0,0.5-0.1,0.94T16.1,13.3Zm3.2,3.15l-1.45-1.4q0.95-0.72 1.69-1.59T20.8,11.5q-1.25-2.53-3.59-4.01T12,6q-0.72,0-1.42,0.1T9.2,6.4L7.65,4.85q1.03-0.43 2.1-0.64T12,4q3.78,0 6.73,2.09T23,11.5q-0.57,1.47-1.51,2.74T19.3,16.45Zm0.5,6.15l-4.2-4.15q-0.88,0.28-1.76,0.41T12,19q-3.78,0-6.73-2.09T1,11.5q0.53-1.33 1.33-2.46T4.15,7L1.4,4.2L2.8,2.8L21.2,21.2l-1.4,1.4ZM5.55,8.4Q4.83,9.05 4.23,9.82T3.2,11.5q1.25,2.52 3.59,4.01T12,17q0.5,0 0.98-0.06t0.97-0.14l-0.9-0.95q-0.28,0.07-0.53,0.11T12,16q-1.88,0-3.19-1.31T7.5,11.5q0-0.28 0.04-0.53t0.11-0.53L5.55,8.4Zm7.98,2.33ZM9.75,12.6Z" />
              </svg>
            )}
          </Button>
        )}
      </div>
      <div ref={containerRef} className={`${hasVideo && !collapsed ? 'w-full overflow-hidden' : ''} ${playbackErrorKey ? 'hidden' : ''} ${collapsed ? 'max-h-12' : ''} ${!hasVideo ? 'max-h-16 overflow-hidden' : ''}`} />
    </div>
  )
}
