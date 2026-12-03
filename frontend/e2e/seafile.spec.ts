import type { Page } from '@playwright/test'
import { expect, test, transcribe, uploadFile } from './fixtures.ts'
import { FAKE_PORT } from './ports.ts'

const fake = `http://127.0.0.1:${FAKE_PORT}`

type Library = { dirs: string[]; files: Record<string, number> }

async function connect(page: Page, token: string): Promise<void> {
  await page.goto('/')
  // The section clears the token field when the current connection arrives, so wait for it.
  const loaded = page.waitForResponse((r) => r.url().endsWith('/api/seafile/connection') && r.request().method() === 'GET')
  await page.locator('[data-help="nav-settings"]').click()
  await loaded
  const section = page.locator('[data-help="seafile-settings"]')
  await section.getByLabel('Library API token').fill(token)
  // The form starts with TXT only and no automatic copy; ask for what the test covers.
  await section.getByLabel('SRT').check()
  await section.getByLabel('Include the recording').check()
  await section.getByLabel('Save automatically when a transcription finishes').check()
  await section.getByRole('button', { name: 'Connect', exact: true }).click()
}

test('connecting MyShare copies a finished transcription and the save button updates it', async ({ page, request, user, audioFile }) => {
  const token = `fake-rw-${user}`
  // Workaround: PUT /api/seafile/connection fails with a foreign-key error (500) for a user who has
  // not uploaded anything yet, because only uploads (and token creation) insert the users row. An
  // upload first creates the row; the file is not transcribed. Remove this once that is fixed.
  await uploadFile(page, audioFile)
  await connect(page, token)
  const section = page.locator('[data-help="seafile-settings"]')
  await expect(section.getByText(`Library of ${token}`)).toBeVisible()

  await transcribe(page, audioFile)
  await expect(page.getByText(/Saved to MyShare/)).toBeVisible({ timeout: 20_000 })

  // created_at is SQLite CURRENT_TIMESTAMP (UTC); the title is the generated one.
  const heading = page.locator('[data-help="detail-title"]')
  await expect(heading).toContainText('Weekly project meeting', { timeout: 15_000 })
  // The heading adds the file name in brackets; the title itself has no characters safe_name changes.
  const title = (await heading.textContent())!.replace(/\[.*\]$/, '').trim()
  expect(title).toBe('Weekly project meeting')
  const today = new Date().toISOString().slice(0, 10)
  const folder = `/transkribierBAR/${today} ${title}`
  const state = async (): Promise<Library> => (await request.get(`${fake}/_fake/seafile/${token}`)).json()

  await expect.poll(async () => Object.keys((await state()).files).sort()).toEqual([
    `${folder}/sample.mp3`,
    `${folder}/sample.srt`,
    `${folder}/sample.txt`,
  ])

  const saved = page.waitForResponse((r) => /\/api\/seafile\/transcriptions\/.+\/save$/.test(r.url()) && r.status() === 202)
  await page.locator('[data-help="seafile-save"]').click()
  await saved
  await expect(page.getByText(/Saved to MyShare/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Save to MyShare' })).toBeEnabled()

  // Saving again replaces the files in the same folder; a mkdir of an existing
  // folder would have made the fake create "name (1)".
  const after = await state()
  expect(after.dirs.filter((d) => d.endsWith(' (1)'))).toEqual([])
  expect(Object.keys(after.files)).toHaveLength(3)
})

test('a read-only library token is refused with an explanation', async ({ page, request, user }) => {
  const token = `fake-ro-${user}`
  await connect(page, token)
  await expect(page.getByRole('alert')).toContainText('can only read')
  const state = await (await request.get(`${fake}/_fake/seafile/${token}`)).json()
  expect(state.dirs).toEqual(['/'])
  expect(state.files).toEqual({})
})
