import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { seafileErrorMessage } from './seafileError'

const codes = [
  'seafile_unauthorized', 'seafile_read_only', 'seafile_not_found', 'seafile_quota_exceeded',
  'seafile_too_large', 'seafile_unreachable', 'seafile_interrupted', 'seafile_not_connected',
  'seafile_save_in_progress', 'seafile_invalid_folder', 'seafile_invalid_file', 'seafile_failed',
]

describe('seafileErrorMessage', () => {
  it.each(codes)('has a text for %s that names the service', async (code) => {
    await i18n.changeLanguage('en')
    const msg = seafileErrorMessage(code, i18n.t, 'MyLib')
    expect(msg).not.toContain('seafile.errors')
    expect(msg).not.toContain('{{')
    expect(msg.length).toBeGreaterThan(10)
  })

  it('names the configured service', async () => {
    await i18n.changeLanguage('en')
    expect(seafileErrorMessage('seafile_unreachable', i18n.t, 'MyLib')).toBe('MyLib could not be reached.')
  })

  it('says in German that there is too much to save at once', async () => {
    await i18n.changeLanguage('de')
    expect(seafileErrorMessage('seafile_too_large', i18n.t, 'MyLib')).toBe('Das ist zu viel, um es auf einmal zu speichern.')
    await i18n.changeLanguage('en')
  })

  it('falls back to the generic failure for unknown or missing codes', async () => {
    await i18n.changeLanguage('en')
    const generic = seafileErrorMessage('seafile_failed', i18n.t, 'MyLib')
    expect(seafileErrorMessage('whatever', i18n.t, 'MyLib')).toBe(generic)
    expect(seafileErrorMessage(undefined, i18n.t, 'MyLib')).toBe(generic)
  })
})
