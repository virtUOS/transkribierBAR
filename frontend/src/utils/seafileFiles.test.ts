import { describe, expect, it } from 'vitest'
import { buildSeafileFiles } from './seafileFiles'
import type { Utterance } from '../api/types'

const utt = (text: string, speaker = 'SPEAKER_00'): Utterance => ({ start: 0, end: 1, text, speaker }) as Utterance
const base = {
  baseName: 'talk', formats: ['txt', 'srt'] as ('txt' | 'srt')[], original: [utt('Hello')],
  refined: null, translated: null, mappings: { SPEAKER_00: 'Ann' }, analyses: [],
}

describe('buildSeafileFiles', () => {
  it('builds the original transcript in each format, with speaker names applied', () => {
    const files = buildSeafileFiles(base)
    expect(files.map((f) => f.name)).toEqual(['talk.txt', 'talk.srt'])
    expect(files[0].content).toBe('Ann: Hello')
    expect(files[1].content).toContain('[Ann]: Hello')
  })

  it('adds refined, translated and analysis files with numbered repeats', () => {
    const files = buildSeafileFiles({
      ...base,
      formats: ['txt'],
      refined: [utt('Hello!')],
      translated: { utterances: [utt('Hallo')], language: 'de' },
      analyses: [
        { template: 'summary', markdown: '# One' },
        { template: 'summary', markdown: '# Two' },
        { template: null, markdown: '# Custom' },
      ],
    })
    expect(files.map((f) => f.name)).toEqual([
      'talk.txt', 'talk.refined.txt', 'talk.de.txt',
      'talk_analysis_summary.md', 'talk_analysis_summary_2.md', 'talk_analysis_custom.md',
    ])
    expect(files[1].content).toBe('Ann: Hello!')
    expect(files[2].content).toBe('Ann: Hallo')
    expect(files[4].content).toBe('# Two')
  })

  it('writes only the chosen formats', () => {
    const files = buildSeafileFiles({ ...base, formats: ['srt'] })
    expect(files.map((f) => f.name)).toEqual(['talk.srt'])
  })
})
