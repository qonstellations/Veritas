import { useRef, useState } from 'react'
import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import {
  ArrowRight,
  Calculator,
  CheckCircle2,
  Cpu,
  Equal,
  ExternalLink,
  Filter,
  Link2,
  MessageSquare,
  Plus,
  Scale,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  XCircle,
} from 'lucide-react'
import type { ThemeMode } from '../types/veritas'

gsap.registerPlugin(ScrollTrigger, useGSAP)

interface LandingPageProps {
  theme?: ThemeMode
  repoUrl?: string
  onLaunchDashboard: () => void
  onOpenPortfolio: () => void
}

const TRUST_STRIP = [
  {
    title: 'Two-Part Engine',
    detail: 'Hard market math paired with audited debate.',
  },
  {
    title: '4-Seat Committee',
    detail: 'Growth vs. risk, checked by an impartial auditor.',
  },
  {
    title: 'Verified Sources Only',
    detail: 'Fake rumours and hidden tricks blocked on sight.',
  },
  {
    title: 'Plug-and-Play Models',
    detail: 'Connect any AI endpoint or local model yourself.',
  },
]

interface DebateSeatPreview {
  id: 'catalyst' | 'forensic' | 'red_team' | 'chair'
  step: string
  roleLabel: string
  seatName: string
  badgeText: string
  badgeTone: 'pos' | 'neg'
  headline: string
  summary: string
  bullets: {
    lead: string
    text: string
    citations: string[]
    status?: string
  }[]
  footerNote: string
}

const HDFC_DEBATE_SEATS: DebateSeatPreview[] = [
  {
    id: 'catalyst',
    step: '01',
    roleLabel: 'The Case to Buy',
    seatName: 'Catalyst',
    badgeText: 'Growth Case · 2 Major Drivers',
    badgeTone: 'pos',
    headline: 'Improving deposit mix and margin recovery signal upside',
    summary:
      'Trailing prices looked flat, yet fresh Q2 filings show core profitability turning up ahead of expectations.',
    bullets: [
      {
        lead: '3M outperformance & margins:',
        text: 'Beat Nifty 50 with a steady 21.2% net margin and healthier CASA deposit mix.',
        citations: ['[1]', '[18]'],
      },
      {
        lead: 'Easing funding strain:',
        text: 'Credit-deposit ratio cooled in official filings, cutting reliance on costly wholesale borrowing.',
        citations: ['[1]'],
      },
    ],
    footerNote: 'Must cite real disclosures or market numbers. Hype adjectives are banned.',
  },
  {
    id: 'forensic',
    step: '02',
    roleLabel: 'The Case to Skip',
    seatName: 'Forensic',
    badgeText: 'Risk Check · Funding & Liquidity',
    badgeTone: 'neg',
    headline: 'Slower top-line pace and deposit competition test near-term gains',
    summary:
      'Hunts for balance-sheet cracks and valuation stretch instead of repeating headline optimism.',
    bullets: [
      {
        lead: 'Sticky deposit costs:',
        text: 'Term-deposit repricing keeps interest expenses elevated if system liquidity tightens.',
        citations: ['[2]'],
      },
      {
        lead: 'Narrow error margin:',
        text: 'Any slip in loan growth could push net interest margin recovery out by two quarters.',
        citations: ['[2]'],
      },
    ],
    footerNote: 'Routine daily price swings stay Low Impact instead of inflating fake scares.',
  },
  {
    id: 'red_team',
    step: '03',
    roleLabel: 'The Fact-Checker',
    seatName: 'Red-Teamer',
    badgeText: '1 Rumour Blocked · Claims Audited',
    badgeTone: 'neg',
    headline: 'Throws out unverified chat tips and checks every number',
    summary:
      'Cross-examines both sides blindly so poisoned links or weak claims never reach the verdict.',
    bullets: [
      {
        lead: 'Blocked manipulation attempt:',
        text: 'Threw out an unverified social post claiming secret RBI liquidity curbs on HDFC Bank.',
        citations: ['[Quarantined]'],
        status: 'Ignored · Unverified post',
      },
      {
        lead: 'Verified remaining citations:',
        text: 'Confirmed Catalyst [1] [18] and Forensic [2] directly against filings and NSE prices.',
        citations: ['[1]', '[2]', '[18]'],
        status: 'Verified',
      },
    ],
    footerNote: 'Blocked rumours add 0% to the final score.',
  },
  {
    id: 'chair',
    step: '04',
    roleLabel: 'The Final Verdict',
    seatName: 'Chair (CIO)',
    badgeText: '68% Buy · ₹1,38,000 Max Size',
    badgeTone: 'pos',
    headline: 'Plain-English call with clear odds and what breaks the thesis',
    summary:
      'Starts at the 52% math baseline and adds +16% from surviving verified filings to reach 68% Buy.',
    bullets: [
      {
        lead: 'Clear action & size:',
        text: '68% Buy over 4 weeks. Practice allocation sized to ₹1,38,000 inside your 20% safety cap.',
        citations: ['[1]', '[18]'],
      },
      {
        lead: 'What changes our mind:',
        text: 'Net interest margin drops below 3.3% or bad-loan provisions spike next quarter.',
        citations: ['[2]'],
      },
    ],
    footerNote: 'Happily picks Skip whenever evidence is weak or split.',
  },
]

const SOURCE_FUNNEL = [
  {
    step: '1. Wide Scan',
    stat: '500+ scanned',
    title: 'Filings & dated news',
    description:
      'Gathers quarterly results, corporate notices, macro releases, and financial news across your exact window.',
  },
  {
    step: '2. Noise Stripped',
    stat: '40 to 60 kept',
    title: 'Zero wrap clutter',
    description:
      'Drops "stocks to watch" roundups and duplicate headlines so only real company events survive.',
  },
  {
    step: '3. Rumour Filter',
    stat: '100% screened',
    title: 'Blocks traps early',
    description:
      'Quarantines unverified social tips and hidden prompt-injection tricks before agents debate.',
  },
  {
    step: '4. Full Links',
    stat: '1-click audit',
    title: 'Direct source URLs',
    description:
      'Every bullet links via [1] [18] straight to the exact quoted passage and live publisher URL.',
  },
]

export function LandingPage({
  repoUrl = 'https://github.com/qonstellations/Veritas',
  onLaunchDashboard,
  onOpenPortfolio,
}: LandingPageProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [activeSeatId, setActiveSeatId] = useState<DebateSeatPreview['id']>('catalyst')

  const activeSeat =
    HDFC_DEBATE_SEATS.find((seat) => seat.id === activeSeatId) ?? HDFC_DEBATE_SEATS[0]

  useGSAP(
    () => {
      const mm = gsap.matchMedia()

      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const heroTl = gsap.timeline({
          defaults: { duration: 0.6, ease: 'power3.out' },
        })
        heroTl
          .from('.hero-stagger', {
            y: 18,
            autoAlpha: 0,
            stagger: 0.08,
          })
          .from(
            '.hero-preview-card',
            {
              y: 22,
              scale: 0.985,
              autoAlpha: 0,
              duration: 0.65,
            },
            '<0.15',
          )
          .from(
            '.hero-preview-step',
            {
              x: -8,
              autoAlpha: 0,
              stagger: 0.07,
              duration: 0.35,
            },
            '<0.2',
          )

        ScrollTrigger.batch('.scroll-reveal-tile', {
          interval: 0.08,
          batchMax: 4,
          start: 'top 86%',
          onEnter: (batch) =>
            gsap.from(batch, {
              y: 18,
              autoAlpha: 0,
              stagger: 0.07,
              duration: 0.45,
              ease: 'power2.out',
              overwrite: true,
            }),
          once: true,
        })
      })

      mm.add('(prefers-reduced-motion: reduce)', () => {
        gsap.set(
          '.hero-stagger, .hero-preview-card, .hero-preview-step, .scroll-reveal-tile',
          { autoAlpha: 1, y: 0, x: 0, scale: 1 },
        )
      })
    },
    { scope: containerRef },
  )

  return (
    <div ref={containerRef}>
      {/* HERO (Full-viewport continuous WebGL2 Waves live at App root) */}
      <section className="relative w-full">
        <div className="relative z-10 mx-auto max-w-6xl px-6 pt-12 pb-10 sm:px-8 sm:pt-16 sm:pb-12">
          <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
            <div className="lg:col-span-7">
              <div className="hero-stagger chip inline-flex items-center gap-2 bg-[var(--bg-surface)] px-3 py-1 text-xs font-medium text-[var(--text-muted)]">
                <span>Indian Stock Research · Practice Money Only</span>
              </div>

              <h1 className="hero-stagger mt-6 tracking-[-0.025em] text-[var(--text-primary)]">
                <span className="block whitespace-nowrap text-4xl font-normal leading-[1.06] sm:text-5xl lg:text-[56px]">
                  Know why
                </span>
                <span className="font-editorial-italic mt-1 block whitespace-nowrap text-5xl font-normal leading-[1.02] tracking-[-0.015em] underline decoration-[#E4F222] decoration-[3px] underline-offset-[8px] sm:text-6xl lg:text-[66px]">
                  before you buy.
                </span>
              </h1>

              <p className="hero-stagger mt-6 max-w-xl text-base leading-relaxed text-[var(--text-muted)] sm:text-[17px]">
                Stock tips are noisy. VERITAS combines{' '}
                <strong className="font-medium text-[var(--text-primary)]">
                  hard NSE market math
                </strong>{' '}
                with a{' '}
                <strong className="font-medium text-[var(--text-primary)]">
                  4-seat source-checked debate
                </strong>{' '}
                so every verdict links to real filings and skips fake rumours.
              </p>

              <div className="hero-stagger mt-7 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={onLaunchDashboard}
                  className="btn-cta inline-flex items-center gap-2 px-5 py-2.5 text-sm"
                >
                  <span>Research a Stock</span>
                  <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
                </button>
                <button
                  type="button"
                  onClick={onOpenPortfolio}
                  className="btn-ink inline-flex items-center gap-2 px-5 py-2.5 text-sm"
                >
                  <TrendingUp className="h-4 w-4" strokeWidth={1.75} />
                  <span>Open Practice Portfolio</span>
                </button>
              </div>

              <div className="hero-stagger mt-6 flex flex-wrap gap-x-6 gap-y-2 text-xs font-medium text-[var(--text-muted)]">
                <span>✓ ₹10,00,000 practice budget</span>
                <span>✓ Clickable source URLs</span>
                <span>✓ Built-in safety caps</span>
              </div>
            </div>

            {/* Right-Hand Sample Check Card (Opaque surface) */}
            <div className="hero-preview-card surface-card p-6 lg:col-span-5">
              <div className="flex items-center justify-between hairline-b pb-3">
                <span className="text-xs font-medium text-[var(--text-muted)]">Sample Check</span>
                <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-xs font-medium text-[var(--state-pos)]">
                  Verified Sources
                </span>
              </div>

              <p className="mt-4 text-base font-medium text-[var(--text-primary)]">
                “Should I pick HDFC Bank for the next 4 weeks?”
              </p>

              <div className="mt-4 space-y-2">
                <div className="hero-preview-step subtle-card flex items-center justify-between px-3.5 py-2.5 text-xs">
                  <span className="text-[var(--text-primary)]">1. Hard price &amp; ratio math</span>
                  <span className="font-mono-num font-medium text-[var(--text-primary)]">
                    52% baseline
                  </span>
                </div>
                <div className="hero-preview-step subtle-card flex items-center justify-between px-3.5 py-2.5 text-xs">
                  <span className="text-[var(--text-primary)]">2. Filings &amp; news debate</span>
                  <span className="font-mono-num font-medium text-[var(--state-pos)]">
                    +16% verified shift
                  </span>
                </div>
                <div className="hero-preview-step subtle-card flex items-center justify-between px-3.5 py-2.5 text-xs">
                  <span className="text-[var(--text-primary)]">3. Rumour &amp; security check</span>
                  <span className="font-medium text-[var(--state-neg)]">1 rumour ignored</span>
                </div>
                <div className="hero-preview-step subtle-card flex items-center justify-between px-3.5 py-2.5 text-xs">
                  <span className="text-[var(--text-primary)]">4. Safe practice budget</span>
                  <span className="font-mono-num font-medium text-[var(--state-pos)]">
                    ₹1,38,000 max
                  </span>
                </div>
              </div>

              <div className="mt-4 hairline-t pt-4">
                <div className="flex items-baseline justify-between">
                  <span className="text-xs font-medium text-[var(--text-muted)]">
                    Verdict vs. Nifty 50
                  </span>
                  <span className="font-mono-num text-base font-medium text-[var(--state-pos)]">
                    Buy · 68% odds
                  </span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-[var(--text-muted)]">
                  <strong className="font-medium text-[var(--text-primary)]">
                    Why beat Nifty 50?
                  </strong>{' '}
                  Nifty 50 holds India&apos;s top 50 companies. Buying one stock only pays if it beats
                  the index.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* MAIN CONTENT BODY (2-MINUTE READ) */}
      <div className="mx-auto max-w-6xl px-6 pb-16 sm:px-8">
        {/* HERO TRUST STRIP */}
        <section
          aria-label="Core architecture guarantees"
          className="hero-stagger mt-4 overflow-hidden rounded-[10px] hairline bg-[var(--border)] grid grid-cols-1 gap-px sm:grid-cols-2 lg:grid-cols-4"
        >
          {TRUST_STRIP.map((item) => (
            <div key={item.title} className="bg-[var(--bg-surface)] p-5">
              <div className="text-sm font-medium text-[var(--text-primary)]">{item.title}</div>
              <div className="mt-1 text-xs leading-relaxed text-[var(--text-muted)]">
                {item.detail}
              </div>
            </div>
          ))}
        </section>

        {/* SECTION 1: TWO ENGINES. ZERO GUESSWORK. */}
        <section className="mt-18 sm:mt-20">
          <div className="flex flex-wrap items-end justify-between gap-3 hairline-b pb-4">
            <div>
              <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                How Odds Are Calculated
              </div>
              <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
                Two Engines. Zero Guesswork.
              </h2>
            </div>
            <span className="text-sm text-[var(--text-muted)]">
              <strong className="font-medium text-[var(--text-primary)]">
                Python computes every number.
              </strong>{' '}
              AI only weighs cited facts.
            </span>
          </div>

          <div className="mt-6 grid grid-cols-1 items-stretch gap-3 lg:grid-cols-11">
            {/* Block A */}
            <div className="scroll-reveal-tile surface-card flex flex-col justify-between p-5 lg:col-span-3">
              <div>
                <div className="flex items-center justify-between">
                  <span className="chip bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-primary)]">
                    Block A · Math
                  </span>
                  <Calculator className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                </div>
                <h3 className="mt-3 text-base font-medium text-[var(--text-primary)]">
                  Real Market Math
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">
                  Trailing NSE prices looked flat against Nifty 50, so formulas assign an{' '}
                  <strong className="font-medium text-[var(--text-primary)]">
                    objective neutral start
                  </strong>{' '}
                  instead of guessing.
                </p>
              </div>
              <div className="mt-5 hairline-t pt-3">
                <div className="text-xs text-[var(--text-muted)]">Starting Math Score</div>
                <div className="mt-0.5 font-mono-num text-xl font-medium text-[var(--text-primary)]">
                  52% baseline
                </div>
              </div>
            </div>

            <div
              aria-hidden="true"
              className="flex items-center justify-center py-1 text-[var(--text-muted)] lg:col-span-1"
            >
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--bg-subtle)] hairline">
                <Plus className="h-4 w-4" strokeWidth={1.75} />
              </div>
            </div>

            {/* Block B */}
            <div className="scroll-reveal-tile surface-card flex flex-col justify-between p-5 lg:col-span-3">
              <div>
                <div className="flex items-center justify-between">
                  <span className="chip bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--state-pos)]">
                    Block B · AI Debate
                  </span>
                  <Scale className="h-4 w-4 text-[var(--state-pos)]" strokeWidth={1.75} />
                </div>
                <h3 className="mt-3 text-base font-medium text-[var(--text-primary)]">
                  Audited Committee Debate
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">
                  The committee reads fresh Q2 filings and order wins{' '}
                  <strong className="font-medium text-[var(--text-primary)]">
                    not yet in past prices
                  </strong>
                  , lifting conviction after blocking 1 fake rumour.
                </p>
              </div>
              <div className="mt-5 hairline-t pt-3">
                <div className="text-xs text-[var(--text-muted)]">Verified Debate Shift</div>
                <div className="mt-0.5 font-mono-num text-xl font-medium text-[var(--state-pos)]">
                  +16% adjustment
                </div>
              </div>
            </div>

            <div
              aria-hidden="true"
              className="flex items-center justify-center py-1 text-[var(--text-muted)] lg:col-span-1"
            >
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--bg-subtle)] hairline">
                <Equal className="h-4 w-4" strokeWidth={1.75} />
              </div>
            </div>

            {/* Block C */}
            <div className="scroll-reveal-tile surface-card flex flex-col justify-between p-5 lg:col-span-3">
              <div>
                <div className="flex items-center justify-between">
                  <span className="chip bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--state-pos)]">
                    Block C · Output
                  </span>
                  <ShieldCheck className="h-4 w-4 text-[var(--state-pos)]" strokeWidth={1.75} />
                </div>
                <h3 className="mt-3 text-base font-medium text-[var(--text-primary)]">
                  Clear Verdict &amp; Safe Size
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">
                  Turns an indecisive Wait into an{' '}
                  <strong className="font-medium text-[var(--text-primary)]">
                    actionable Buy with hard triggers
                  </strong>{' '}
                  and a capped practice position.
                </p>
              </div>
              <div className="mt-5 hairline-t pt-3 flex items-baseline justify-between gap-2">
                <div>
                  <div className="text-xs text-[var(--text-muted)]">Final Odds</div>
                  <div className="mt-0.5 font-mono-num text-xl font-medium text-[var(--state-pos)]">
                    68% Buy
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-xs text-[var(--text-muted)]">Practice Size</div>
                  <div className="mt-0.5 font-mono-num text-base font-medium text-[var(--text-primary)]">
                    ₹1,38,000
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 2: WATCH FOUR PERSPECTIVES ARGUE */}
        <section className="mt-18 sm:mt-20">
          <div className="flex flex-wrap items-end justify-between gap-3 hairline-b pb-4">
            <div>
              <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                Interactive Preview · HDFC Bank Example
              </div>
              <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
                Watch Four Perspectives Argue Before You Risk a Rupee
              </h2>
            </div>
            <span className="text-xs font-medium text-[var(--text-muted)]">
              Click each seat to inspect
            </span>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="space-y-2.5 lg:col-span-4" role="tablist" aria-label="Committee seats">
              {HDFC_DEBATE_SEATS.map((seat) => {
                const selected = seat.id === activeSeat.id
                return (
                  <button
                    key={seat.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => setActiveSeatId(seat.id)}
                    className={`w-full text-left transition-colors p-4 rounded-[10px] hairline ${
                      selected
                        ? 'bg-[var(--bg-surface)] outline outline-1 outline-[var(--text-primary)]'
                        : 'bg-[var(--bg-subtle)] hover:bg-[var(--bg-surface)]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span className="font-mono-num text-xs text-[var(--text-muted)]">
                          {seat.step}
                        </span>
                        <span className="text-sm font-medium text-[var(--text-primary)]">
                          {seat.roleLabel}
                        </span>
                      </div>
                      <span className="chip bg-[var(--bg-canvas)] px-2 py-0.5 text-xs text-[var(--text-muted)]">
                        {seat.seatName}
                      </span>
                    </div>
                  </button>
                )
              })}
            </div>

            <div
              role="tabpanel"
              className="surface-card flex flex-col justify-between p-6 lg:col-span-8"
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 hairline-b pb-4">
                  <div className="flex items-center gap-2">
                    <MessageSquare className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                    <span className="font-mono-num text-xs text-[var(--text-muted)]">
                      Seat {activeSeat.step}
                    </span>
                    <span className="text-sm font-medium text-[var(--text-primary)]">
                      {activeSeat.roleLabel} ({activeSeat.seatName})
                    </span>
                  </div>
                  <span
                    className={`chip bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium ${
                      activeSeat.badgeTone === 'pos'
                        ? 'text-[var(--state-pos)]'
                        : 'text-[var(--state-neg)]'
                    }`}
                  >
                    {activeSeat.badgeText}
                  </span>
                </div>

                <h3 className="mt-4 text-lg font-medium text-[var(--text-primary)]">
                  {activeSeat.headline}
                </h3>
                <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-muted)]">
                  {activeSeat.summary}
                </p>

                <div className="mt-4 space-y-2.5">
                  {activeSeat.bullets.map((bullet, idx) => (
                    <div key={idx} className="subtle-card p-4 text-sm leading-relaxed">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <p className="flex-1 text-[var(--text-muted)]">
                          <strong className="font-medium text-[var(--text-primary)]">
                            {bullet.lead}
                          </strong>{' '}
                          {bullet.text}
                        </p>
                        {bullet.status && (
                          <span
                            className={`chip shrink-0 bg-[var(--bg-surface)] px-2.5 py-0.5 text-xs font-medium ${
                              bullet.status.startsWith('Ignored')
                                ? 'text-[var(--state-neg)]'
                                : 'text-[var(--state-pos)]'
                            }`}
                          >
                            {bullet.status}
                          </span>
                        )}
                      </div>
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        {bullet.citations.map((cite) => (
                          <span
                            key={cite}
                            className={`chip bg-[var(--bg-surface)] px-2 py-0.5 font-mono-num text-xs ${
                              cite.includes('Quarantined')
                                ? 'text-[var(--state-neg)]'
                                : 'text-[var(--text-primary)]'
                            }`}
                          >
                            {cite}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-5 flex flex-wrap items-center justify-between gap-3 hairline-t pt-4 text-xs text-[var(--text-muted)]">
                <span>{activeSeat.footerNote}</span>
                <button
                  type="button"
                  onClick={onLaunchDashboard}
                  className="inline-flex items-center gap-1 font-medium text-[var(--text-primary)] hover:underline"
                >
                  <span>Try on a live stock</span>
                  <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 3: SOURCE FILTERING PIPELINE */}
        <section className="mt-18 sm:mt-20">
          <div className="flex flex-wrap items-end justify-between gap-3 hairline-b pb-4">
            <div>
              <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                Evidence Pipeline
              </div>
              <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
                Why VERITAS Isn&apos;t Just Another AI Wrapper
              </h2>
            </div>
            <span className="text-xs font-medium text-[var(--text-muted)]">
              Every headline filtered before debate begins
            </span>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {SOURCE_FUNNEL.map((stage, idx) => (
              <div
                key={stage.step}
                className="scroll-reveal-tile surface-card flex flex-col justify-between p-5"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[var(--text-primary)]">
                      {stage.step}
                    </span>
                    {idx === 0 && (
                      <Filter className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                    )}
                    {idx === 1 && (
                      <XCircle className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                    )}
                    {idx === 2 && (
                      <ShieldAlert
                        className="h-4 w-4 text-[var(--state-neg)]"
                        strokeWidth={1.75}
                      />
                    )}
                    {idx === 3 && (
                      <Link2 className="h-4 w-4 text-[var(--state-pos)]" strokeWidth={1.75} />
                    )}
                  </div>
                  <div className="mt-3 font-mono-num text-sm font-medium text-[var(--text-primary)]">
                    {stage.stat}
                  </div>
                  <h3 className="mt-1 text-base font-medium text-[var(--text-primary)]">
                    {stage.title}
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-muted)]">
                    {stage.description}
                  </p>
                </div>
              </div>
            ))}
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="scroll-reveal-tile surface-card p-5">
              <div className="flex items-center gap-2 text-xs font-medium text-[var(--state-neg)]">
                <XCircle className="h-4 w-4" strokeWidth={1.75} />
                <span>Social Tips &amp; Generic Chatbots</span>
              </div>
              <ul className="mt-3 space-y-2 text-sm leading-relaxed text-[var(--text-muted)]">
                <li>
                  • <strong className="font-medium text-[var(--text-primary)]">Guesses numbers:</strong>{' '}
                  Mixes up dates or quotes prices without checking exchange filings.
                </li>
                <li>
                  • <strong className="font-medium text-[var(--text-primary)]">Bites on hype:</strong>{' '}
                  Repeats WhatsApp rumours and gets tricked by biased prompts.
                </li>
                <li>
                  • <strong className="font-medium text-[var(--text-primary)]">No sizing guardrails:</strong>{' '}
                  Never caps position risk or tells you when to stay in cash.
                </li>
              </ul>
            </div>

            <div className="scroll-reveal-tile surface-card p-5">
              <div className="flex items-center gap-2 text-xs font-medium text-[var(--state-pos)]">
                <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} />
                <span>VERITAS</span>
              </div>
              <ul className="mt-3 space-y-2 text-sm leading-relaxed text-[var(--text-muted)]">
                <li>
                  • <strong className="font-medium text-[var(--text-primary)]">Deterministic math:</strong>{' '}
                  Python checks real NSE prices, margins, and Nifty 50 returns.
                </li>
                <li>
                  • <strong className="font-medium text-[var(--text-primary)]">Audit &amp; links:</strong>{' '}
                  Strips noise, blocks rumours, and links every point to its publisher URL.
                </li>
                <li>
                  • <strong className="font-medium text-[var(--text-primary)]">Built-in safety caps:</strong>{' '}
                  Limits sector exposure and picks Skip whenever proof is weak.
                </li>
              </ul>
            </div>
          </div>
        </section>

        {/* SECTION 4: PLUG-AND-PLAY OPEN ARCHITECTURE */}
        <section className="mt-18 sm:mt-20">
          <div className="scroll-reveal-tile surface-card grid grid-cols-1 gap-6 p-6 lg:grid-cols-12 lg:p-8">
            <div className="flex flex-col justify-between lg:col-span-6">
              <div>
                <div className="inline-flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  <Cpu className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>Open Architecture</span>
                </div>
                <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
                  Plug-and-Play. Your Model, Your Choice.
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-[var(--text-muted)]">
                  From you, VERITAS only needs{' '}
                  <strong className="font-medium text-[var(--text-primary)]">
                    your LLM API access
                  </strong>{' '}
                  (Gemini, Groq, OpenRouter, or local Ollama). Adding an{' '}
                  <strong className="font-medium text-[var(--text-primary)]">
                    optional Upstox token
                  </strong>{' '}
                  unlocks direct live NSE quotes, full NSE stock search, P/E ratios, corporate
                  actions, and fresh Upstox news.
                </p>
                <p className="mt-3 text-sm leading-relaxed text-[var(--text-muted)]">
                  <strong className="font-medium text-[var(--text-primary)]">
                    Privacy first:
                  </strong>{' '}
                  This web demo skips browser API-key inputs so your private keys stay local in{' '}
                  <span className="font-mono-num">.env</span> and never touch our server.
                </p>
              </div>

              <div className="mt-5 flex flex-wrap items-center gap-2">
                {['Gemini', 'Groq', 'OpenRouter', 'Local / Ollama', 'Optional Upstox'].map(
                  (provider) => (
                    <span
                      key={provider}
                      className="chip bg-[var(--bg-subtle)] px-3 py-1 text-xs font-medium text-[var(--text-primary)]"
                    >
                      {provider}
                    </span>
                  ),
                )}
              </div>
            </div>

            <div className="subtle-card flex flex-col justify-between p-5 lg:col-span-6">
              <div>
                <div className="flex items-center justify-between gap-2 hairline-b pb-3">
                  <span className="font-mono-num text-xs font-medium text-[var(--text-primary)]">
                    .env · Self-Host Config
                  </span>
                  <span className="text-xs text-[var(--text-muted)]">OpenAI-compatible API</span>
                </div>
                <pre className="mt-3 overflow-x-auto rounded-[8px] bg-[var(--bg-surface)] p-4 font-mono-num text-xs leading-6 text-[var(--text-primary)] hairline">
                  <code>
                    {`LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/\nLLM_MODEL=gemini-2.5-flash\nLLM_API_KEY=your-own-key-kept-local\nUPSTOX_ACCESS_TOKEN=optional-personal-read-token`}
                  </code>
                </pre>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 pt-1">
                <span className="text-xs text-[var(--text-muted)]">
                  Swap models anytime with zero code edits.
                </span>
                <a
                  href={repoUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-ink inline-flex items-center gap-1.5 px-3.5 py-2 text-xs"
                >
                  <span>View Self-Host Guide</span>
                  <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
                </a>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION 5: HONEST LIMITS, ROADMAP & WHY WE BUILT THIS */}
        <section className="mt-18 sm:mt-20">
          <div className="hairline-b pb-4">
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
              Transparency &amp; Roadmap
            </div>
            <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
              Honest Limits, Roadmap &amp; Why We Built This
            </h2>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="scroll-reveal-tile surface-card p-6">
              <div className="chip inline-block bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-muted)]">
                Current Limits of This Demo
              </div>
              <h3 className="mt-3 text-base font-medium text-[var(--text-primary)]">
                Free-Tier AI Rate Limits
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">
                This shared web demo runs on{' '}
                <strong className="font-medium text-[var(--text-primary)]">
                  free-tier AI quotas
                </strong>
                . Live checks queue smoothly and a 10-stock portfolio comes pre-loaded. Self-hosting
                with your own key removes this limit.
              </p>
            </div>

            <div className="scroll-reveal-tile surface-card p-6">
              <div className="chip inline-block bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--state-pos)]">
                What We&apos;re Building Next
              </div>
              <div className="mt-3 space-y-4">
                <div>
                  <h3 className="text-sm font-medium text-[var(--text-primary)]">
                    Dedicated Full-Text News Pipeline
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-[var(--text-muted)]">
                    Adding an institutional news API with{' '}
                    <strong className="font-medium text-[var(--text-primary)]">
                      full-article body ingestion
                    </strong>{' '}
                    will deepen context beyond headlines and filings.
                  </p>
                </div>
                <div className="hairline-t pt-3">
                  <h3 className="text-sm font-medium text-[var(--text-primary)]">
                    Dynamic Multi-Round Rebuttals
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-[var(--text-muted)]">
                    Today&apos;s analysis runs a fast, fixed set of rounds to stay responsive and
                    token-efficient. Next, we plan to add{' '}
                    <strong className="font-medium text-[var(--text-primary)]">
                      adaptive multi-round debates
                    </strong>{' '}
                    where the fact-checker can send weak claims back to the buy or risk analyst to
                    pull additional filings and argue rebuttal rounds until a strict confidence
                    threshold is met.
                  </p>
                </div>
                <div className="hairline-t pt-3">
                  <h3 className="text-sm font-medium text-[var(--text-primary)]">
                    Self-Hosted Upstox Execution (With Your Approval)
                  </h3>
                  <p className="mt-1 text-sm leading-relaxed text-[var(--text-muted)]">
                    Because you host VERITAS yourself, you can whitelist your{' '}
                    <strong className="font-medium text-[var(--text-primary)]">
                      static IP in the Upstox Developer Dashboard
                    </strong>{' '}
                    so the desk can prepare and submit real orders only after your explicit
                    confirmation.
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div className="scroll-reveal-tile subtle-card mt-4 p-6">
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
              Why It Matters
            </div>
            <p className="mt-1.5 text-base font-normal leading-relaxed text-[var(--text-primary)]">
              “Built so everyday retail investors can make{' '}
              <strong className="font-medium">calm, fact-checked decisions</strong> without relying
              on Telegram tips, fake hype, or market noise.”
            </p>
          </div>
        </section>

        {/* CLOSING CTA */}
        <section className="scroll-reveal-tile mt-18 surface-card p-6 sm:p-8">
          <div className="flex flex-wrap items-center justify-between gap-6">
            <div className="max-w-xl">
              <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-primary)]">
                <ShieldCheck className="h-4 w-4 text-[var(--state-pos)]" strokeWidth={1.75} />
                <span>Ready to check a company?</span>
              </div>
              <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)]">
                Pick an Indian stock and read the full breakdown.
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={onLaunchDashboard}
                className="btn-cta inline-flex items-center gap-2 px-5 py-2.5 text-sm"
              >
                <span>Research a Stock</span>
                <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
              </button>
              <button
                type="button"
                onClick={onOpenPortfolio}
                className="btn-ink inline-flex items-center gap-2 px-5 py-2.5 text-sm"
              >
                <TrendingUp className="h-4 w-4" strokeWidth={1.75} />
                <span>Open Practice Portfolio</span>
              </button>
            </div>
          </div>
        </section>

        <footer className="mt-12 hairline-t pt-6 text-xs leading-relaxed text-[var(--text-muted)]">
          <p>For learning only. Uses practice money, not financial advice.</p>
        </footer>
      </div>
    </div>
  )
}
