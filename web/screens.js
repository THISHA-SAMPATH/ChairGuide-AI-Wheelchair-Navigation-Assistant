/** The screens of the app, and how to get to them. Used by the accessibility check and the screenshot script. */
export const SCREENS = [
  { name: 'Start', path: '', ready: 'With the copilot' },
  { name: 'Start, with the copilot', path: '', clicks: ['Same driver with the copilot'], ready: 'Now:' },
  { name: 'Watch', path: 'watch', ready: 'Drive this world' },
  { name: 'Drive', path: 'drive', ready: 'Start driving' },
  { name: 'While driving', path: 'drive', clicks: ['Start driving', 'Choose a destination'], ready: 'Hold to take over' },
  { name: 'Check a home', path: 'check-a-home', ready: 'Print the report' },
  { name: 'Results', path: 'results', clicks: ['Show the 1,000 doorway trials'], opensDetails: true, ready: 'Doorway Passage' },
  { name: 'Doorway lab', path: 'doorway-lab', ready: 'Standards' },
  { name: 'Physics check', path: 'physics', ready: 'Run in 3D' },
]

const hasText = (text) => document.body.innerText.toLowerCase().includes(text.toLowerCase())

export async function press(page, label) {
  await page.waitForFunction((text) => [...document.querySelectorAll('button')].some((b) => !b.disabled && b.innerText.trim().startsWith(text)),
    { timeout: 20_000 }, label)
  await page.evaluate((text) => [...document.querySelectorAll('button')].find((b) => b.innerText.trim().startsWith(text)).click(), label)
}

export async function open(page, address, screen) {
  await page.goto('about:blank')                                    // ends a live session
  await page.goto(`${address}/#/${screen.path}`, { waitUntil: 'load', timeout: 60_000 })
  for (const label of screen.clicks ?? []) await press(page, label)
  if (screen.opensDetails) await page.evaluate(() => document.querySelectorAll('details').forEach((d) => { d.open = true }))
  await page.waitForFunction(hasText, { timeout: 60_000 }, screen.ready)
  await page.waitForNetworkIdle({ idleTime: 500, timeout: 30_000 })
  await new Promise((resolve) => setTimeout(resolve, 1200))        // let the 3D view and late data settle
}
