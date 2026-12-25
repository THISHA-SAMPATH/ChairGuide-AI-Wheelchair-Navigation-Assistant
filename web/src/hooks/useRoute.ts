import { useEffect, useState } from 'react'

/** Every page of the app, its address (#/...) and its title. */
export const PAGES = {
  home: { path: '', title: 'Start' },
  watch: { path: 'watch', title: 'Watch it drive' },
  drive: { path: 'drive', title: 'Drive it yourself' },
  check: { path: 'check-a-home', title: 'Check a home' },
  results: { path: 'results', title: 'Results' },
  doorway: { path: 'doorway-lab', title: 'Doorway lab' },
  physics: { path: 'physics', title: 'Physics check' },
} as const

export type Page = keyof typeof PAGES

export const link = (page: Page) => `#/${PAGES[page].path}`

const current = (): Page => {
  const path = window.location.hash.replace(/^#\/?/, '').replace(/\/$/, '')
  return (Object.keys(PAGES) as Page[]).find((p) => PAGES[p].path === path) ?? 'home'
}

/** The page in the address bar, so links, bookmarks and the Back button work. */
export function useRoute(): Page {
  const [page, setPage] = useState(current)
  useEffect(() => {
    const update = () => setPage(current())
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return page
}
