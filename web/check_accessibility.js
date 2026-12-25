/**
 * Open every screen of the running app in Chrome and check it with axe-core against WCAG 2.2 A and AA rules,
 * at desktop and phone size. Also checks that nothing needs sideways scrolling on a 320 px wide screen.
 *
 *   python launch.py --no-browser              (in another terminal)
 *   npm run a11y -- [http://localhost:8000]
 *
 * Automatic checks find only part of all accessibility problems. They do not replace testing with disabled people.
 */
import fs from 'fs'
import { createRequire } from 'module'
import puppeteer from 'puppeteer'
import { SCREENS, open } from './screens.js'

const address = process.argv[2] ?? 'http://localhost:8000'
const axe = fs.readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8')
const RULES = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
const SIZES = { desktop: { width: 1280, height: 900 }, phone: { width: 390, height: 844 }, narrow: { width: 320, height: 640 } }

let problems = 0
const report = (screen, size, text) => { problems += 1; console.log(`${screen}, ${size}: ${text}`) }
for (const [size, viewport] of Object.entries(SIZES)) {
  const browser = await puppeteer.launch({ // a new one each time, because the 3D views fill the memory
    channel: process.env.CHROME_CHANNEL, args: ['--no-sandbox', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'],
  })
  try {
    const page = await browser.newPage()
    await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }])
    await page.setViewport(viewport)
    for (const screen of SCREENS) {
      await open(page, address, screen)
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      if (sideways > 0) report(screen.name, size, `the page is ${sideways} px too wide`)
      if (size === 'narrow') continue                      // same content as the phone size
      await page.evaluate(axe)
      const found = await page.evaluate((values) => window.axe.run({ runOnly: { type: 'tag', values } }), RULES)
      for (const rule of found.violations) {
        report(screen.name, size, `${rule.help} (${rule.id}, ${rule.impact}), ${rule.nodes.length} times`)
        for (const node of rule.nodes.slice(0, 40)) {
          const colours = node.any[0]?.data
          console.log('    ' + node.html.slice(0, 150).replace(/\s+/g, ' ')
            + (colours?.contrastRatio ? `  [${colours.fgColor} on ${colours.bgColor}: ${colours.contrastRatio}]` : ''))
        }
      }
    }
  } finally {
    await browser.close()
  }
}
console.log(problems ? `${problems} problems found.` : `No problems found on ${SCREENS.length} screens.`)
process.exit(problems ? 1 : 0)
