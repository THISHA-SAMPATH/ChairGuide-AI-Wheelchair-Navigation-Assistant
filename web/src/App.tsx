import React, { lazy, Suspense, useEffect, useRef } from 'react'
import { Footer } from './components/Footer'
import { Navbar } from './components/Navbar'
import { StartPage } from './components/StartPage'
import { PAGES, useRoute, type Page } from './hooks/useRoute'

// Loaded when opened, so the start page does not wait for the others
const LAZY: Record<Exclude<Page, 'home'>, React.LazyExoticComponent<React.FC>> = {
  watch: lazy(() => import('./components/WorldsLab').then((m) => ({ default: m.WorldsLab }))),
  drive: lazy(() => import('./components/DriveLab').then((m) => ({ default: m.DriveLab as React.FC }))),
  check: lazy(() => import('./components/home/HomeLab').then((m) => ({ default: m.HomeLab }))),
  physics: lazy(() => import('./components/PhysicsLab').then((m) => ({ default: m.PhysicsLab }))),
  results: lazy(() => import('./components/ResultsPage').then((m) => ({ default: m.ResultsPage }))),
  doorway: lazy(() => import('./components/DoorwayLab').then((m) => ({ default: m.DoorwayLab }))),
}

export const App: React.FC = () => {
  const page = useRoute()
  const main = useRef<HTMLElement>(null)
  const shown = useRef(page)

  useEffect(() => {
    document.title = page === 'home' ? 'ChairGuide: a driving copilot for power wheelchairs' : `${PAGES[page].title} | ChairGuide`
    if (shown.current === page) return // the first page keeps the browser's own focus
    shown.current = page
    window.scrollTo({ top: 0, behavior: 'instant' })
    main.current?.focus({ preventScroll: true }) // a screen reader continues at the new page, not at the old link
  }, [page])

  const Content = page === 'home' ? null : LAZY[page]
  return (
    <div className="min-h-screen bg-page text-ink flex flex-col font-sans selection:bg-highlight selection:text-primary">
      <a
        href="#content"
        onClick={(e) => {
          e.preventDefault() // the part after # is the page address
          main.current?.focus()
        }}
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:px-4 focus:py-3 focus:rounded-xl focus:bg-primary focus:text-white font-semibold"
      >
        Skip to the content
      </a>
      <Navbar page={page} />
      <main ref={main} id="content" tabIndex={-1} className="flex-1 focus:outline-none">
        {Content ? (
          <Suspense fallback={<p role="status" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 text-muted">Opening…</p>}>
            {page === 'doorway' ? <Content /> : <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10 page-in"><Content /></div>}
          </Suspense>
        ) : <StartPage />}
      </main>
      <Footer />
    </div>
  )
}

export default App
