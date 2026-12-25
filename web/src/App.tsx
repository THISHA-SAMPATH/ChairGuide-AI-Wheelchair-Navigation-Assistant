import React, { useState, useEffect } from 'react'
import { Navbar } from './components/Navbar'
import { Hero } from './components/Hero'
import { StatStrip } from './components/StatStrip'
import { LiveDemo } from './components/LiveDemo'
import { VoiceSection } from './components/VoiceSection'
import { CaregiverDashboard } from './components/CaregiverDashboard'
import { StandardsSection } from './components/StandardsSection'
import { EvidencePage } from './components/EvidencePage'
import { SimulatorPage } from './components/SimulatorPage'
import { Footer } from './components/Footer'
import { api } from './api/client'
import type { MonteCarloSummaryResponse } from './types'

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<'app' | 'simulator' | 'evidence'>('app')
  const [summary, setSummary] = useState<MonteCarloSummaryResponse | null>(null)
  const [loadingSummary, setLoadingSummary] = useState<boolean>(true)
  const [summaryError, setSummaryError] = useState<string | null>(null)

  useEffect(() => {
    const fetchSummary = async () => {
      setLoadingSummary(true)
      try {
        const data = await api.getMonteCarloSummary()
        setSummary(data)
      } catch (err: any) {
        setSummaryError(err?.message || 'Failed to load Monte Carlo summary')
      } finally {
        setLoadingSummary(false)
      }
    }
    fetchSummary()
  }, [])

  useEffect(() => {
    const page = { app: 'Copilot', simulator: '3D simulator', evidence: 'Evidence' }[currentTab]
    document.title = `${page} — WAYLO wheelchair copilot`
  }, [currentTab])

  const scrollToSection = (id: string) => {
    if (currentTab !== 'app') {
      setCurrentTab('app')
      setTimeout(() => {
        const el = document.getElementById(id)
        if (el) el.scrollIntoView({ behavior: 'smooth' })
      }, 100)
    } else {
      const el = document.getElementById(id)
      if (el) el.scrollIntoView({ behavior: 'smooth' })
    }
  }

  const [doorRequest, setDoorRequest] = useState<{ widthM: number } | null>(null)

  const handleApplyDoorWidth = (widthM: number) => {
    setDoorRequest({ widthM })
    scrollToSection('demo')
  }

  return (
    <div className="min-h-screen bg-[#F4F2EC] text-[#14201B] flex flex-col font-sans selection:bg-[#E3F26D] selection:text-[#17352B]">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:px-4 focus:py-3 focus:rounded-xl focus:bg-[#17352B] focus:text-white font-semibold"
      >
        Skip to the content
      </a>
      {/* Sticky Top Navigation */}
      <Navbar
        currentTab={currentTab}
        onSelectTab={(tab) => {
          setCurrentTab(tab)
          window.scrollTo({ top: 0, behavior: 'smooth' })
        }}
        onScrollToSection={scrollToSection}
      />

      <main id="content" tabIndex={-1} className="flex-1 focus:outline-none">
        {currentTab === 'app' ? (
          <>
            {/* Section 1: Hero */}
            <Hero
              onTryDemo={() => scrollToSection('demo')}
              onSeeEvidence={() => {
                setCurrentTab('evidence')
                window.scrollTo({ top: 0, behavior: 'smooth' })
              }}
            />

            {/* Section 2: Empirical Stat Strip */}
            <StatStrip
              summary={summary}
              loading={loadingSummary}
              error={summaryError}
            />

            {/* Section 3: Interactive 3D Digital Twin Demo */}
            <LiveDemo doorRequest={doorRequest} />

            {/* Section 4: Voice Adaptation */}
            <VoiceSection />

            {/* Section 5: Caregiver Dashboard & Privacy Receipt */}
            <CaregiverDashboard />

            {/* Section 6: Accessibility Standards */}
            <StandardsSection onApplyDoorWidth={handleApplyDoorWidth} />
          </>
        ) : currentTab === 'simulator' ? (
          <SimulatorPage />
        ) : (
          /* Section 7: Full Evidence Page */
          <EvidencePage
            onBackToApp={() => {
              setCurrentTab('app')
              window.scrollTo({ top: 0, behavior: 'smooth' })
            }}
          />
        )}
      </main>

      {/* Section 8: Partner Wordmarks & Footer */}
      <Footer />
    </div>
  )
}

export default App
