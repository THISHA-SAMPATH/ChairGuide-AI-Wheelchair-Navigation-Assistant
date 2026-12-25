/** The screens of the app, and how to get to them. Used by the accessibility check and the screenshot script. */
export const SCREENS = [
  { name: 'Copilot app', clicks: ['Copilot App'], ready: 'Standards' },
  { name: 'Worlds', clicks: ['3D Simulator', 'Worlds'], ready: 'Drive this world' },
  { name: 'Drive it yourself', clicks: ['3D Simulator', 'Drive it yourself'], ready: 'Start driving' },
  { name: 'While driving', clicks: ['3D Simulator', 'Drive it yourself', 'Start driving', 'Choose a destination'], ready: 'Hold to take over' },
  { name: 'Check your home', clicks: ['3D Simulator', 'Check your home'], ready: 'Print the report' },
  { name: 'Physics check', clicks: ['3D Simulator', 'Physics check'], ready: 'Run in 3D' },
  { name: 'Evidence', clicks: ['Evidence (N=1000)'], ready: 'Doorway Passage' },
]

const hasText = (text) => document.body.innerText.toLowerCase().includes(text.toLowerCase())

export async function press(page, label) {
  await page.waitForFunction((text) => [...document.querySelectorAll('button')].some((b) => !b.disabled && b.innerText.trim() === text),
    { timeout: 20_000 }, label)
  await page.evaluate((text) => [...document.querySelectorAll('button')].find((b) => b.innerText.trim() === text).click(), label)
}

export async function open(page, address, screen) {
  await page.goto('about:blank')                                    // ends a live session
  await page.goto(address, { waitUntil: 'load', timeout: 60_000 })
  for (const label of screen.clicks) await press(page, label)
  await page.waitForFunction(hasText, { timeout: 60_000 }, screen.ready)
  await page.waitForNetworkIdle({ idleTime: 500, timeout: 30_000 })
  await new Promise((resolve) => setTimeout(resolve, 1200))        // let the 3D view and late data settle
}
