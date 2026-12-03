import type { TFunction } from 'i18next'

const known = new Set([
  'seafile_unauthorized', 'seafile_read_only', 'seafile_not_found', 'seafile_quota_exceeded',
  'seafile_too_large', 'seafile_unreachable', 'seafile_interrupted', 'seafile_not_connected',
  'seafile_save_in_progress', 'seafile_invalid_folder', 'seafile_invalid_file', 'seafile_failed',
])

/** The text for a Seafile error code; an unknown or missing code reads as the generic failure. */
export function seafileErrorMessage(code: string | undefined | null, t: TFunction, name: string): string {
  const key = code && known.has(code) ? code : 'seafile_failed'
  return t(`seafile.errors.${key}`, { name })
}
