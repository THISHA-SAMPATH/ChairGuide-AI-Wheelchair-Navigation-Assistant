import React from 'react'
import { link, type Page } from '../hooks/useRoute'

const MENU: { page: Page; label: string }[] = [
  { page: 'home', label: 'Start' },
  { page: 'watch', label: 'Watch' },
  { page: 'drive', label: 'Drive' },
  { page: 'check', label: 'Check a home' },
  { page: 'results', label: 'Results' },
]

/** A chair seen from above, with the way ahead. */
export const Logo: React.FC<{ className?: string }> = ({ className = 'w-10 h-10' }) => (
  <svg viewBox="0 0 40 40" className={className} aria-hidden="true">
    <rect width="40" height="40" rx="11" fill="#17352B" />
    <path d="M20 6v8" stroke="#E3F26D" strokeWidth="2.6" strokeLinecap="round" strokeDasharray="0.1 4.6" />
    <rect x="13.5" y="17" width="13" height="14" rx="3.5" fill="#E3F26D" />
    <rect x="8.5" y="20" width="3.4" height="12" rx="1.7" fill="#fff" />
    <rect x="28.1" y="20" width="3.4" height="12" rx="1.7" fill="#fff" />
  </svg>
)

export const Navbar: React.FC<{ page: Page }> = ({ page }) => (
  <header className="print:hidden sticky top-0 z-50 w-full bg-page/90 backdrop-blur-md border-b border-ink/10">
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-2 min-h-16 flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
      <a href={link('home')} className="flex items-center gap-3 rounded-xl" aria-label="ChairGuide start page">
        <Logo />
        <span className="font-extrabold text-xl tracking-tight">ChairGuide</span>
      </a>
      <span className="order-2 sm:order-3 px-3 py-1 rounded-full border border-ink/15 text-xs font-semibold text-muted">Simulation</span>
      <nav aria-label="Main" className="order-3 sm:order-2 sm:ml-auto w-full sm:w-auto">
        <ul className="flex flex-wrap -mx-2 sm:mx-0 sm:gap-x-1">
          {MENU.map((item) => (
            <li key={item.page}>
              <a
                href={link(item.page)} aria-current={page === item.page ? 'page' : undefined}
                className={`flex items-center min-h-[44px] px-2 sm:px-4 text-sm font-semibold border-b-2 transition-colors ${
                  page === item.page ? 'text-ink border-primary' : 'text-muted border-transparent hover:text-ink hover:border-ink/20'}`}
              >
                {item.label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  </header>
)
