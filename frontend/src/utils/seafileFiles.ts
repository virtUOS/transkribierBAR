import type { SeafileTextFile, Utterance } from '../api/types'
import { generateJson, generateSrt, generateTxt, generateVtt } from './transcriptFormats'
import type { TranscriptFormat } from './transcriptFormats'

const generators: Record<TranscriptFormat, (u: Utterance[], m: Record<string, string>) => string> = {
  txt: generateTxt, srt: generateSrt, vtt: generateVtt, json: generateJson,
}

export interface SeafileFilesInput {
  baseName: string
  formats: TranscriptFormat[]
  original: Utterance[]
  refined: Utterance[] | null
  translated: { utterances: Utterance[]; language: string } | null
  mappings: Record<string, string>
  analyses: { template: string | null; markdown: string }[]
}

/** The files of one save: each transcript version in each chosen format, then every analysis as Markdown. */
export function buildSeafileFiles(input: SeafileFilesInput): SeafileTextFile[] {
  const { baseName, formats, mappings } = input
  const files: SeafileTextFile[] = []
  const versions: { infix: string; utterances: Utterance[] }[] = [{ infix: '', utterances: input.original }]
  if (input.refined) versions.push({ infix: '.refined', utterances: input.refined })
  if (input.translated) versions.push({ infix: `.${input.translated.language}`, utterances: input.translated.utterances })
  for (const { infix, utterances } of versions) {
    for (const fmt of formats) {
      files.push({ name: `${baseName}${infix}.${fmt}`, content: generators[fmt](utterances, mappings) })
    }
  }
  const seen = new Map<string, number>()
  for (const { template, markdown } of input.analyses) {
    const key = template ?? 'custom'
    const n = (seen.get(key) ?? 0) + 1
    seen.set(key, n)
    files.push({ name: `${baseName}_analysis_${key}${n > 1 ? `_${n}` : ''}.md`, content: markdown })
  }
  return files
}
