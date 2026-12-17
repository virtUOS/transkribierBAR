import { expect, test, transcribe } from './fixtures.ts'

test('the header logo returns to the archive', async ({ page, audioFile }) => {
  await transcribe(page, audioFile)

  // transcribe() leaves the app on the detail view of the finished transcription.
  await expect(page.locator('[data-help="detail-title"]')).toBeVisible()

  // The logo and its title together form the "home" shortcut back to the overview;
  // click the title text to prove it (not only the icon) is clickable.
  await page.locator('[data-help="nav-home"] h1').click()
  await expect(page.locator('[data-help="archive-title"]')).toBeVisible()
})
