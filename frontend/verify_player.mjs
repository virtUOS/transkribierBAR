import { chromium } from 'playwright'

const URL = 'http://127.0.0.1:15173/'
const HEADERS = {
  'X-Auth-Request-User': 'e2e-snapshot',
  'X-Auth-Request-Email': 'e2e-snapshot@example.org',
}

const browser = await chromium.launch({ headless: true })
const context = await browser.newContext({
  viewport: { width: 390, height: 844 },
  extraHTTPHeaders: HEADERS,
})
const page = await context.newPage()

// --- Video detail, expanded: open eye (show video) + download ---
await page.goto(URL, { waitUntil: 'networkidle' })
await page.waitForSelector('[data-help="archive"]', { timeout: 15000 })
await page.locator('[data-help="archive"]').getByText('sample.mp4').first().click()
await page.waitForSelector('[data-help="player"]', { timeout: 20000 })
await page.waitForTimeout(2000)
await page.screenshot({ path: '/tmp/tw-media/player-expanded.png' })
console.log('expanded done')

// --- Collapse: crossed eye (minimize) + download ---
await page.locator('button[aria-label="Minimize player"]').first().click()
await page.waitForTimeout(1200)
await page.screenshot({ path: '/tmp/tw-media/player-collapsed.png' })
console.log('collapsed done')

await browser.close()
console.log('DONE')
