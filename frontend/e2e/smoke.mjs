/**
 * Browser smoke test: drives the real UI against the real backend.
 *
 *   (backend running on :8000, `npm run dev` running on :5173)
 *   npm run e2e
 *
 * Uses the locally installed Chrome via playwright-core (no browser download).
 * Override with CHROME_PATH=/path/to/chrome and BASE_URL=http://host:port.
 * Screenshots are written to e2e/screenshots/ for visual review.
 */
import { chromium } from 'playwright-core'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const here = path.dirname(fileURLToPath(import.meta.url))
const DATASET = path.resolve(here, '../../backend/dataset/images')
const SHOTS = path.join(here, 'screenshots')
const BASE = process.env.BASE_URL || 'http://127.0.0.1:5173'
const CHROME = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
mkdirSync(SHOTS, { recursive: true })

let failures = 0
const check = (ok, label) => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}`); if (!ok) failures++ }

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const errors = []
const watch = (page) => {
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('response', (r) => r.status() >= 500 && errors.push(`HTTP ${r.status()} ${r.url()}`))
}

try {
  // ---------- Desktop: upload a mixed batch ----------
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } })
  watch(page)
  await page.goto(BASE)
  await page.getByText(/OCR ready/).first().waitFor({ state: 'attached' })

  const notImage = path.join(SHOTS, 'not-an-image.png')
  writeFileSync(notImage, 'this is text, not a PNG')
  const uploads = ['clear_invoice.jpg', 'dark_letter.jpg', 'rotated_sideways_letter.jpg', 'nondoc_landscape.jpg']
    .map((f) => path.join(DATASET, f)).concat([notImage])
  const before = Number((await page.locator('section[aria-label=Summary] p.text-2xl').first().innerText()) || 0)
  await page.locator('input[type=file][multiple]').setInputFiles(uploads)
  await page.waitForFunction(() => !/Waiting…|Uploading|Analysing image/.test(document.body.innerText), null, { timeout: 120_000 })
  await page.screenshot({ path: path.join(SHOTS, 'desktop-results.png'), fullPage: true })

  const card = (name) => page.locator('div.relative', { hasText: name }).first()
  check(/Accepted/.test(await card('clear_invoice.jpg').innerText()), 'clear invoice accepted')
  check(/too dark/.test(await card('dark_letter.jpg').innerText()), 'dark letter rejected with a specific reason')
  check(/Accepted after correction/.test(await card('rotated_sideways_letter.jpg').innerText()), 'rotated letter accepted after correction')
  check(/does not appear to contain a document/.test(await card('nondoc_landscape.jpg').innerText()), 'landscape rejected as non-document')
  check(/Could not inspect this file/.test(await card('not-an-image.png').innerText()), 'invalid file shows an error without breaking the batch')
  const after = Number(await page.locator('section[aria-label=Summary] p.text-2xl').first().innerText())
  check(after === before + 4, `dashboard counts 4 new inspections (${before} -> ${after})`)

  await card('rotated_sideways_letter.jpg').getByRole('button', { name: /Details/ }).click()
  const dialog = page.getByRole('dialog')
  check(/Dear Ms Example/.test(await dialog.innerText()), 'detail drawer shows extracted OCR text')
  check(/Letter/.test(await dialog.innerText()), 'detail drawer shows document type')
  await page.keyboard.press('Escape')
  check((await dialog.count()) === 0, 'Escape closes the drawer')

  // ---------- Evaluation tab ----------
  await page.getByRole('button', { name: 'Test evaluation' }).click()
  // exact: the loading message also contains "every test image" (case-insensitive substring)
  await page.getByText('Every test image', { exact: true }).waitFor({ timeout: 180_000 })
  await page.screenshot({ path: path.join(SHOTS, 'evaluation.png'), fullPage: true })
  check(/Confusion matrix/.test(await page.locator('main').innerText()), 'evaluation shows a confusion matrix')

  // ---------- Mobile ----------
  const m = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  watch(m)
  await m.goto(BASE)
  await m.getByText(/OCR ready/).first().waitFor({ state: 'attached' })
  await m.screenshot({ path: path.join(SHOTS, 'mobile.png') })
  check((await m.evaluate(() => document.documentElement.scrollWidth - innerWidth)) === 0, 'no horizontal scrolling on a 390 px phone')
  check((await m.locator('input[capture=environment]').count()) === 1, 'camera capture input present')

  check(errors.length === 0, `no page errors or HTTP 5xx (${errors.join('; ') || 'none'})`)
} finally {
  await browser.close()
}
console.log(failures ? `\n${failures} check(s) failed` : '\nAll browser checks passed')
process.exit(failures ? 1 : 0)
