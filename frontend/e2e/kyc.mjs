/**
 * Browser test of the KYC application flow, against the real backend.
 *
 *   (backend on :8000, `npm run dev` on :5173)
 *   npm run e2e:kyc
 *
 * Uses fictional images from backend/dataset/kyc/images.
 */
import { chromium } from 'playwright-core'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const here = path.dirname(fileURLToPath(import.meta.url))
const KYC = path.resolve(here, '../../backend/dataset/kyc/images')
const SHOTS = path.join(here, 'screenshots')
const BASE = process.env.BASE_URL || 'http://127.0.0.1:5173'
const CHROME = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const RAW = ['ABCPE1234F', 'KA0120230012345']
mkdirSync(SHOTS, { recursive: true })

let failures = 0
const check = (ok, label) => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}`); if (!ok) failures++ }
const img = (f) => path.join(KYC, f)

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const errors = []
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } })
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('response', (r) => r.status() >= 500 && errors.push(`HTTP ${r.status()} ${r.url()}`))
  await page.goto(BASE)
  await page.getByRole('button', { name: 'Applications' }).click()

  // 1. create
  await page.getByRole('button', { name: 'Create application' }).click()
  const header = page.locator('h2.font-mono')
  await header.waitFor()
  const appId = (await header.innerText()).trim()
  check(/^APP-[A-Z2-7]{8}$/.test(appId), `application created (${appId})`)
  check(await page.getByText('Incomplete', { exact: true }).first().isVisible(), 'new application is Incomplete')

  const settle = () => page.waitForFunction(() => !/Waiting…|Uploading \d|Checking quality and reading fields/.test(document.body.innerText), null, { timeout: 120_000 })
  const upload = async (f) => { await page.locator('input[type=file][multiple]').setInputFiles(img(f)); await page.waitForTimeout(300); await settle() }

  // 2. sharp but cropped PAN -> information missing, action required
  await upload('pan_partial_number.jpg')
  check(await page.getByText('Information missing').first().isVisible(), 'cropped PAN: document status "Information missing"')
  check(await page.getByText('Action required', { exact: true }).first().isVisible(), 'cropped PAN: application "Action required"')
  check(/PAN: unreadable/.test(await page.locator('[aria-labelledby=documents]').innerText()), 'missing-field chip shows "PAN: unreadable"')
  await page.screenshot({ path: path.join(SHOTS, 'kyc-cropped-pan.png'), fullPage: true })

  // 3. replace it
  await page.getByLabel('Replacement for pan_partial_number.jpg').setInputFiles(img('pan_clear.jpg'))
  await page.waitForTimeout(300); await settle()
  await page.getByText('upload #2').first().waitFor({ timeout: 60_000 })
  check(await page.getByText('Complete', { exact: true }).first().isVisible(), 'replacement PAN is Complete (upload #2)')

  // 4. conflicting DOB
  await upload('dl_ananya_dob_2004.jpg')
  check(await page.getByText('Needs review', { exact: true }).first().isVisible(), 'DOB conflict: application "Needs review"')
  const cons = await page.locator('[aria-labelledby=consistency]').innerText()
  check(/Date of birth[\s\S]*12 May 2004[\s\S]*Mismatch|Date of birth[\s\S]*Mismatch/.test(cons), 'consistency table shows the DOB mismatch')
  await page.screenshot({ path: path.join(SHOTS, 'kyc-dob-conflict.png'), fullPage: true })

  // 5. document detail: masked values + boxes
  await page.getByRole('button', { name: 'Details' }).first().click()
  const drawer = page.getByRole('dialog')
  await drawer.waitFor()
  const drawerText = await drawer.innerText()
  check(drawerText.includes('XXXXX1234X'), 'detail view shows masked PAN')
  check(await drawer.locator('button[aria-label^="PAN:"]').count() === 1, 'detail view draws the PAN bounding box')
  check((await drawer.locator('img').first().getAttribute('src')).includes('/redacted/'), 'detail view shows the redacted image by default')
  await page.screenshot({ path: path.join(SHOTS, 'kyc-document-detail.png') })
  await drawer.locator('tr', { hasText: 'Date of birth' }).first().hover()
  check(await drawer.locator('button[aria-label^="Date of birth"].bg-yellow-300\\/30').count() === 1, 'hovering a field highlights its box')
  await page.keyboard.press('Escape')

  // 6. remove the conflicting licence, add the right one
  const dlCard = page.locator('li', { hasText: 'dl_ananya_dob_2004.jpg' }).first()
  await dlCard.getByRole('button', { name: 'Remove' }).click()
  await dlCard.getByRole('button', { name: 'Remove document' }).click()
  await page.waitForFunction(() => !document.body.innerText.includes('dl_ananya_dob_2004.jpg'), null, { timeout: 30_000 })
  await upload('dl_ananya.jpg')
  await page.getByText('Ready for verification', { exact: true }).first().waitFor({ timeout: 30_000 })
  const body = await page.locator('body').innerText()
  check(true, 'PAN + licence: "Ready for verification"')
  check(body.includes('NOT KYC approval') && !body.includes('KYC_APPROVED'), 'explicitly not KYC approval; external verification not started')
  check(RAW.every((r) => !body.includes(r)), 'no unmasked identifier anywhere on the page')
  await page.screenshot({ path: path.join(SHOTS, 'kyc-ready.png'), fullPage: true })

  // 7. persists across reload
  await page.reload()
  await page.getByRole('button', { name: 'Applications' }).click()
  await page.locator('h2.font-mono', { hasText: appId }).waitFor({ timeout: 15_000 })
  check(await page.getByText('Ready for verification', { exact: true }).first().isVisible(), 'application state restored after reload')

  // 8. mobile layout
  const phone = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true })
  phone.on('pageerror', (e) => errors.push(e.message))
  await phone.goto(BASE)
  await phone.getByRole('button', { name: 'Applications' }).click()
  await phone.getByRole('button', { name: new RegExp(appId) }).click()       // fresh browser: pick from the list
  await phone.locator('h2.font-mono', { hasText: appId }).waitFor({ timeout: 15_000 })
  const overflow = await phone.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  check(overflow <= 1, `mobile: no horizontal overflow (${overflow}px)`)
  await phone.screenshot({ path: path.join(SHOTS, 'kyc-mobile.png'), fullPage: true })

  // 9. evaluation tab shows the KYC section
  await page.getByRole('button', { name: 'Test evaluation' }).click()
  await page.getByText('Silent field errors').waitFor({ timeout: 180_000 })
  check(await page.getByText('Every test application').isVisible(), 'KYC evaluation section renders')
  await page.screenshot({ path: path.join(SHOTS, 'kyc-evaluation.png'), fullPage: true })

  // tidy up the demo application
  await page.request.delete(`${BASE}/api/applications/${appId}`)
} catch (err) {
  console.log('FAIL  exception:', err.message.split('\n')[0]); failures++
} finally {
  check(errors.length === 0, `no page errors or 5xx responses${errors.length ? ': ' + errors.join(' | ') : ''}`)
  await browser.close()
}
console.log(failures ? `\n${failures} check(s) failed` : '\nAll KYC browser checks passed')
process.exit(failures ? 1 : 0)
