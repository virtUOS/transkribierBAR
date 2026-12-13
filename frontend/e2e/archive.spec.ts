import { expect, test, transcribe } from './fixtures.ts'

test('the archive row keeps editing in a dialog, not inline', async ({ page, audioFile }) => {
  await transcribe(page, audioFile)

  await page.goto('/')
  await expect(page.locator('[data-help="archive-title"]')).toHaveText(['Weekly project meeting'])

  // A single "Edit" button opens a dialog that shows both the title and the
  // filename at once (the old inline edit hid one field while editing the other).
  await page.locator('[data-help="archive-edit"]').first().click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.locator('[data-help="archive-edit-title"]')).toHaveValue('Weekly project meeting')
  await expect(dialog.locator('[data-help="archive-edit-filename"]')).toHaveValue('sample')

  await dialog.locator('[data-help="archive-edit-title"]').fill('Renamed meeting')
  await dialog.locator('[data-help="archive-edit-filename"]').fill('renamed')
  await dialog.getByRole('button', { name: 'Save' }).click()
  await expect(dialog).toBeHidden()

  await expect(page.locator('[data-help="archive-title"]')).toHaveText(['Renamed meeting'])
  await expect(page.locator('[data-help="archive-filename"]')).toHaveText(['renamed.mp3'])
})

test('deleting a transcription from the overview removes its row', async ({ page, audioFile }) => {
  await transcribe(page, audioFile)

  await page.goto('/')
  await expect(page.locator('[data-help="archive-title"]')).toHaveCount(1)

  // The row carries a delete action with a confirmation, like the detail view.
  // The native confirm() freezes the page while it is open, so the click must be
  // auto-answered to unblock the action (see the confirmation in App.tsx too).
  const messages: string[] = []
  page.on('dialog', (d) => { messages.push(d.message()); void d.accept() })
  await page.locator('[data-help="archive-delete"]').first().click()
  await expect.poll(() => messages.length).toBe(1)
  expect(messages[0]).toContain('Are you sure')

  await expect(page.locator('[data-help="archive-title"]')).toHaveCount(0)
})

test('the archive row shows the expiration date', async ({ page, audioFile }) => {
  await transcribe(page, audioFile)

  await page.goto('/')
  await expect(page.locator('[data-help="archive-expires"]')).toBeVisible()
  expect(await page.locator('[data-help="archive-expires"]').first().textContent()).toContain('Expires:')
})
