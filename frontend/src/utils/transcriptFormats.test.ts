import { describe, expect, it } from 'vitest'
import { generateJson, generateSrt, generateTxt, generateVtt, getSpeakerLabel } from './transcriptFormats'
import type { Utterance } from '../api/types'

const utterances: Utterance[] = [
  { start: 0, end: 1500, text: 'Hello there.', speaker: 'SPEAKER_00' },
  { start: 3_661_001, end: 3_662_250, text: 'General Kenobi.', speaker: 'SPEAKER_01' },
]
const mappings = { SPEAKER_00: 'Ann' }

describe('transcriptFormats', () => {
  it('prefers the mapped name and falls back to the raw label', () => {
    expect(getSpeakerLabel(utterances[0], mappings)).toBe('Ann')
    expect(getSpeakerLabel(utterances[1], mappings)).toBe('SPEAKER_01')
    expect(getSpeakerLabel({ ...utterances[0], speaker: null }, mappings)).toBe('')
  })

  it('generates SRT', () => {
    expect(generateSrt(utterances, mappings)).toBe(
      '1\n00:00:00,000 --> 00:00:01,500\n[Ann]: Hello there.\n\n'
      + '2\n01:01:01,001 --> 01:01:02,250\n[SPEAKER_01]: General Kenobi.',
    )
  })

  it('generates VTT', () => {
    expect(generateVtt(utterances, mappings)).toBe(
      'WEBVTT\n\n00:00:00.000 --> 00:00:01.500\n[Ann]: Hello there.\n\n'
      + '01:01:01.001 --> 01:01:02.250\n[SPEAKER_01]: General Kenobi.',
    )
  })

  it('generates TXT', () => {
    expect(generateTxt(utterances, mappings)).toBe('Ann: Hello there.\nSPEAKER_01: General Kenobi.')
  })

  it('generates JSON with mapped speakers', () => {
    expect(JSON.parse(generateJson(utterances, mappings))).toEqual([
      { start: 0, end: 1500, text: 'Hello there.', speaker: 'Ann' },
      { start: 3_661_001, end: 3_662_250, text: 'General Kenobi.', speaker: 'SPEAKER_01' },
    ])
  })
})
