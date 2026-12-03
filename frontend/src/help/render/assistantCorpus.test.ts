/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { buildAssistantCorpus } from './assistantCorpus.ts'
import { sections } from '../sectionList.ts'

const helpDir = join(dirname(fileURLToPath(import.meta.url)), '..')

describe('buildAssistantCorpus', () => {
  it('keeps section order and separates sections with a rule', () => {
    const out = buildAssistantCorpus([
      { id: 'a', markdown: '# First' },
      { id: 'b', markdown: '# Second' },
    ])
    expect(out).toContain('# First\n\n---\n\n# Second')
  })

  it('wraps gated sections in feature markers', () => {
    const out = buildAssistantCorpus([
      { id: 'a', markdown: '# Plain' },
      { id: 'b', markdown: '# Gated', feature: 'llm' },
    ])
    expect(out).toContain('<!--tw-feature:llm-->\n# Gated\n<!--/tw-feature:llm-->')
    expect(out.indexOf('<!--tw-feature:llm-->')).toBeGreaterThan(out.indexOf('# Plain'))
  })

  it('turns placeholders into sentinels', () => {
    const out = buildAssistantCorpus([{ id: 'a', markdown: 'Kept {{retention_days}} days' }])
    expect(out).toContain('__TW_SETTING_retention_days__')
    expect(out).not.toContain('{{')
  })

  it('drops image lines', () => {
    const out = buildAssistantCorpus([
      {
        id: 'a',
        markdown: 'Before\n\n![Upload screen](shots/upload.png)\n\n![Ablauf](./assets/main-flow.svg)\n\nAfter',
      },
    ])
    expect(out).not.toContain('![')
    expect(out).toContain('Before')
    expect(out).toContain('After')
  })

  it('wraps contact paragraphs in the contact feature, except inside gated sections', () => {
    const out = buildAssistantCorpus([
      { id: 'a', markdown: 'Intro\n\nSchreiben Sie an {{contact_email}}.\n\nOutro' },
      { id: 'b', markdown: 'Gated, mail {{contact_email}}', feature: 'llm' },
    ])
    expect(out).toContain(
      '<!--tw-feature:contact-->\nSchreiben Sie an __TW_SETTING_contact_email__.\n<!--/tw-feature:contact-->',
    )
    expect(out).not.toContain('<!--tw-feature:contact-->\nGated')
    expect(out.match(/tw-feature:contact/g)).toHaveLength(2)
    const gated = out.slice(out.indexOf('<!--tw-feature:llm-->'))
    expect(gated).not.toContain('tw-feature:contact')
  })

  it('wraps the Seafile section of the real manual in its feature markers', () => {
    for (const lang of ['de', 'en'] as const) {
      const out = buildAssistantCorpus(sections.map((s) => ({
        id: s.id,
        markdown: readFileSync(join(helpDir, lang, s.filename), 'utf8'),
        feature: s.feature,
      })))
      const start = out.indexOf('<!--tw-feature:seafile-->')
      const end = out.indexOf('<!--/tw-feature:seafile-->')
      expect(start, lang).toBeGreaterThan(-1)
      expect(end, lang).toBeGreaterThan(start)
      const block = out.slice(start, end)
      expect(block, lang).toContain('__TW_SETTING_seafile_name__')
      expect(out.slice(0, start) + out.slice(end), lang).not.toContain('__TW_SETTING_seafile_name__')
    }
  })
})
