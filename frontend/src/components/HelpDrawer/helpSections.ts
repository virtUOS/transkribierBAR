/**
 * Single source of truth for help drawer sections.
 * - `sections` is the ordered list rendered in the sidebar.
 * - `viewToSection` maps the app's current view to its default help sections, the first visible one wins.
 * - `loadContent(id, lang)` returns the raw markdown string for a section + language,
 *   or null if the file doesn't exist (e.g., en/de drift).
 * - `assetUrls` maps source asset paths to Vite-resolved URLs used by the markdown renderer.
 */

import { sections } from '../../help/sectionList.ts'
import type { HelpSectionId } from '../../help/sectionList.ts'

export { sections }
export type { HelpSection, HelpSectionId, HelpFeature } from '../../help/sectionList.ts'

import type { ShotMeta } from '../../help/shotMeta.ts'
import type { AppView } from '../../store'
import type { ConfigResponse } from '../../api/types'
import type { HelpSection } from '../../help/sectionList.ts'
import { fillSettings, formatDays } from '../../help/helpText.ts'
import type { SettingValues } from '../../help/helpText.ts'

export { fillSettings }

/** Sections whose feature is enabled on this host. Without config only ungated sections. */
export function visibleSections(config: ConfigResponse | null): readonly HelpSection[] {
  return sections.filter((s) => {
    if (s.feature === 'llm') return !!config?.llm_available
    if (s.feature === 'api_tokens') return !!config?.api_tokens_enabled
    if (s.feature === 'seafile') return !!config?.seafile_enabled
    return true
  })
}

/** Per-host values for the `{{...}}` placeholders; missing inputs are omitted. */
export function settingValues(config: ConfigResponse | null, lang: 'de' | 'en'): SettingValues {
  const values: SettingValues = {}
  if (!config) return values
  if (config.contact_email) values.contact_email = config.contact_email
  if (config.default_expiry_hours != null) values.retention_days = formatDays(config.default_expiry_hours, lang)
  if (config.archive_expiry_hours != null) values.archive_retention_days = formatDays(config.archive_expiry_hours, lang)
  if (config.default_model) values.default_model = config.default_model
  if (config.api_token_default_expiry_days != null) values.api_token_expiry_days = String(config.api_token_default_expiry_days)
  if (config.seafile_name) values.seafile_name = config.seafile_name
  return values
}

export const viewToSection: Record<AppView, readonly HelpSectionId[]> = {
  archive: ['getting-started'],
  upload: ['upload'],
  record: ['record'],
  detail: ['subtitle-editor'],
  presets: ['presets'],
  // Each settings section shows only with its feature.
  settings: ['api-access', 'seafile'],
}

// Vite glob: load every en/*.md and de/*.md as a raw string at build time.
// Both language bundles live in the same lazy chunk as the drawer, so language
// switching inside the drawer is instant.
const enMarkdown = import.meta.glob('/src/help/en/*.md', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

const deMarkdown = import.meta.glob('/src/help/de/*.md', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

// Vite glob: resolve asset URLs for SVG diagrams referenced from markdown.
// Diagrams are per language: /src/help/assets/<lang>/<name>.svg.
// These are post-build URLs (e.g. "/assets/main-flow-abc123.svg").
export const assetUrls = import.meta.glob('/src/help/assets/*/*.{svg,png}', {
  query: '?url',
  import: 'default',
  eager: true,
}) as Record<string, string>

/**
 * Resolves a markdown image src like "./assets/main-flow.svg" to this language's
 * diagram (src/help/assets/<lang>/main-flow.svg). Throws when that file is missing.
 */
export function resolveAssetUrl(src: string | undefined, lang: 'de' | 'en'): string | undefined {
  if (!src) return undefined
  const m = /^\.\/assets\/([\w-]+\.(?:svg|png))$/.exec(src)
  if (!m) return src
  const url = assetUrls[`/src/help/assets/${lang}/${m[1]}`]
  if (!url) throw new Error(`Help diagram "${m[1]}" has no ${lang} version in src/help/assets/${lang}/`)
  return url
}

export function loadContent(id: HelpSectionId, lang: 'en' | 'de'): string | null {
  const section = sections.find((s) => s.id === id)
  if (!section) return null
  const map = lang === 'en' ? enMarkdown : deMarkdown
  const key = `/src/help/${lang}/${section.filename}`
  return map[key] ?? null
}

// Screenshots recorded by the screenshot runner: src/help/shots/<lang>/<id>.{png,json}.
const shotUrls = import.meta.glob('/src/help/shots/*/*.png', {
  query: '?url',
  import: 'default',
  eager: true,
}) as Record<string, string>

const shotMetas = import.meta.glob('/src/help/shots/*/*.json', {
  import: 'default',
  eager: true,
}) as Record<string, ShotMeta>

/** Resolves a markdown `shots/<id>.png` src to this language's screenshot and marker boxes. */
export function shotFor(lang: 'de' | 'en', src: string): { url: string; meta: ShotMeta } | null {
  const m = /^shots\/([\w-]+)\.png$/.exec(src)
  if (!m) return null
  const base = `/src/help/shots/${lang}/${m[1]}`
  const url = shotUrls[`${base}.png`]
  const meta = shotMetas[`${base}.json`]
  return url && meta ? { url, meta } : null
}
