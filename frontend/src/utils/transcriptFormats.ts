import { formatSrtTime, formatVttTime } from './format'
import type { Utterance } from '../api/types'

export type TranscriptFormat = 'txt' | 'srt' | 'vtt' | 'json'

export function getSpeakerLabel(utt: Utterance, mappings: Record<string, string>): string {
  if (!utt.speaker) return ''
  return mappings[utt.speaker] || utt.speaker
}

export function generateSrt(utterances: Utterance[], mappings: Record<string, string>): string {
  return utterances.map((utt, i) => {
    const speaker = getSpeakerLabel(utt, mappings)
    const prefix = speaker ? `[${speaker}]: ` : ''
    return `${i + 1}\n${formatSrtTime(utt.start)} --> ${formatSrtTime(utt.end)}\n${prefix}${utt.text}`
  }).join('\n\n')
}

export function generateVtt(utterances: Utterance[], mappings: Record<string, string>): string {
  const cues = utterances.map((utt) => {
    const speaker = getSpeakerLabel(utt, mappings)
    const prefix = speaker ? `[${speaker}]: ` : ''
    return `${formatVttTime(utt.start)} --> ${formatVttTime(utt.end)}\n${prefix}${utt.text}`
  }).join('\n\n')
  return `WEBVTT\n\n${cues}`
}

export function generateTxt(utterances: Utterance[], mappings: Record<string, string>): string {
  return utterances.map((utt) => {
    const speaker = getSpeakerLabel(utt, mappings)
    return speaker ? `${speaker}: ${utt.text}` : utt.text
  }).join('\n')
}

export function generateJson(utterances: Utterance[], mappings: Record<string, string>): string {
  const mapped = utterances.map((utt) => ({
    start: utt.start,
    end: utt.end,
    text: utt.text,
    speaker: getSpeakerLabel(utt, mappings) || utt.speaker,
  }))
  return JSON.stringify(mapped, null, 2)
}
