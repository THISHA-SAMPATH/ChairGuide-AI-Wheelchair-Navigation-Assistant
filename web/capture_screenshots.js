/**
 * Take the pictures for the README and the user guide from the running app.
 *
 *   python launch.py --no-browser              (in another terminal)
 *   npm run screenshots -- [http://localhost:8000]
 */
import path from 'path'
import { fileURLToPath } from 'url'
import puppeteer from 'puppeteer'
import { SCREENS, open, press } from './screens.js'

const address = process.argv[2] ?? 'http://localhost:8000'
const docs = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'docs')
const screen = (name) => SCREENS.find((s) => s.name === name)
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// Compute the drive before Chrome starts: drawing in 3D at the same time is very slow on a small laptop
const drive = await fetch(`${address}/api/worlds/run`, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ world_id: 'apartment', mode: 'assisted' }),
})
if (!drive.ok) throw new Error(`The drive failed: ${await drive.text()}`)
const drawn = await drive.text()

const browser = await puppeteer.launch({
  channel: process.env.CHROME_CHANNEL, args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'],
})
const page = await browser.newPage()
page.on('pageerror', (error) => console.error('Error in the page:', error.message))
await page.setRequestInterception(true)
page.on('request', (request) => request.url().endsWith('/api/worlds/run')
  ? request.respond({ contentType: 'application/json', body: drawn }) : request.continue())
await page.setViewport({ width: 1280, height: 900, deviceScaleFactor: 1.5 })
await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }])

const save = async (name) => {
  await page.screenshot({ path: path.join(docs, `${name}.png`) })
  console.log(`Saved docs/${name}.png`)
}
/** Scroll the first element with this text to just below the menu bar. */
const show = async (selector, text = '') => {
  await page.evaluate((css, wanted) => {
    const found = [...document.querySelectorAll(css)].find((e) => e.textContent.includes(wanted))
    window.scrollTo({ top: found.getBoundingClientRect().top + window.scrollY - 100, behavior: 'instant' })
  }, selector, text)
  await wait(800)
}

try {
  await open(page, address, screen('Start, with the copilot'))
  await page.evaluate(() => {
    const bar = document.querySelector('[aria-label="Playback position"]')
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(bar, Math.round(bar.max * 0.55))
    bar.dispatchEvent(new Event('input', { bubbles: true }))
    window.scrollTo({ top: 0, behavior: 'instant' })
  })
  await wait(1500)
  await save('hero_demo')

  await open(page, address, screen('Doorway lab'))
  await show('#demo')
  await save('live_3d_demo')

  await open(page, address, screen('Watch'))
  await press(page, 'Drive this world')
  await page.waitForSelector('[aria-label="Playback position"]', { timeout: 30_000 })
  await page.evaluate(() => {
    const bar = document.querySelector('[aria-label="Playback position"]')
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(bar, Math.round(bar.max * 0.55))
    bar.dispatchEvent(new Event('input', { bubbles: true }))
  })
  await show('canvas')
  await save('worlds')

  await open(page, address, { ...screen('Drive'), clicks: ['Start driving'], ready: 'Hold to take over' })
  await page.keyboard.down('ArrowUp')
  await wait(12_000)
  await show('canvas')
  await save('drive')
  await page.keyboard.up('ArrowUp')

  await open(page, address, screen('Check a home'))
  await show('svg[aria-label^="Home plan"]')
  await save('home_check')

  await open(page, address, { ...screen('Results'), clicks: [], opensDetails: false, ready: 'Does the copilot help' })
  await save('evidence_page')
} finally {
  await browser.close()
}
