import type { Page } from '@playwright/test'
import { expect, test, uploadFile } from './fixtures.ts'
import { FAKE_PORT } from './ports.ts'

const fake = `http://127.0.0.1:${FAKE_PORT}`

type Library = { dirs: string[]; files: Record<string, number>; uploads: number }

async function connect(page: Page, token: string): Promise<void> {
  await page.goto('/')
  await page.locator('[data-help="nav-settings"]').click()
  const section = page.locator('[data-help="seafile-settings"]')
  // The form starts with the defaults (TXT and SRT, the recording, automatic copy): touch only the token.
  await section.getByLabel('Library API token').fill(token)
  await section.getByRole('button', { name: 'Connect', exact: true }).click()
}

test('connecting MyShare copies a finished transcription and the save button updates it', async ({ page, request, user, audioFile }) => {
  // The title comes 8 s late, and the WebSocket checks every 5 s.
  test.setTimeout(60_000)
  const token = `fake-rw-${user}`
  await connect(page, token)
  const section = page.locator('[data-help="seafile-settings"]')
  await expect(section.getByText(`Library of ${token}`)).toBeVisible()

  // As with a real LLM, the title comes after the transcript is shown, and the automatic
  // copy waits for it: the save line is there before the copy starts and must notice it.
  await uploadFile(page, audioFile)
  await page.locator('[data-help="upload-advanced-toggle"]').click()
  await page.locator('[data-help="upload-advanced"] textarea').first().fill('fake:slow-title')
  await page.locator('[data-help="transcribe-start"]').click()
  await expect(page.locator('table tbody tr')).toHaveCount(4, { timeout: 20_000 })
  const heading = page.locator('[data-help="detail-title"]')
  await expect(heading).not.toContainText('Weekly project meeting')
  await expect(page.locator('[data-help="seafile-save"]')).toBeVisible()

  await expect(page.getByText(/Saved to MyShare/)).toBeVisible({ timeout: 20_000 })

  // created_at is SQLite CURRENT_TIMESTAMP (UTC); the title is the generated one.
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

  // The automatic copy uploaded the text files and the recording.
  expect((await state()).uploads).toBe(3)

  await page.locator('[data-help="seafile-save"]').click()

  // The save runs in the background after the 202. Saving again uploads the two text files and
  // skips the recording, which is already in the folder: wait for those two uploads, so the
  // checks below see the second run's folder handling and do not pass before it started.
  await expect.poll(async () => (await state()).uploads).toBe(5)

  // A mkdir of an existing folder would have made the fake create "name (1)".
  const after = await state()
  expect(after.dirs.filter((d) => d.endsWith(' (1)'))).toEqual([])
  expect(Object.keys(after.files).sort()).toEqual([`${folder}/sample.mp3`, `${folder}/sample.srt`, `${folder}/sample.txt`])
})

test('a read-only library token is refused with an explanation', async ({ page, request, user }) => {
  const token = `fake-ro-${user}`
  await connect(page, token)
  await expect(page.getByRole('alert')).toContainText('can only read')
  const state = await (await request.get(`${fake}/_fake/seafile/${token}`)).json()
  expect(state.dirs).toEqual(['/'])
  expect(state.files).toEqual({})
})
