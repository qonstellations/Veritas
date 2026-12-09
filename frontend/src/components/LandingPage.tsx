import { useRef } from 'react'
import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import {
  ArrowRight,
  CheckCircle2,
  Scale,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  XCircle,
} from 'lucide-react'

gsap.registerPlugin(ScrollTrigger, useGSAP)

interface LandingPageProps {
  onLaunchDashboard: () => void
  onOpenShock: () => void
  onOpenPortfolio: () => void
}

const STORY_STAGES = [
  {
    step: '01',
    tag: 'TIME-LOCKED FACTS',
    title: 'Gather real NSE numbers and filings—no peeking into the future',
    plainEnglish:
      'When you pick a company and a date, VERITAS pulls stock prices, financial ratios, quarterly filings, and news published strictly on or before that date.',
    whyItMatters:
      'Every paragraph gets an exact tracking ID like [HDFCBANK_filing_q2fy27_c1], so the AI can never invent fake facts.',
    sampleBadge: '100% Date-Bounded <= as_of',
  },
  {
    step: '02',
    tag: 'OPPOSING ANALYSTS',
    title: 'Two analysts argue opposite sides—under strict evidence rules',
    plainEnglish:
      'The Catalyst searches for real growth triggers. The Forensic hunts debt pressure, expensive valuation, and slowing margins.',
    whyItMatters:
      'If the upside is weak, The Catalyst must admit it. Every single claim must link to a real document ID or Python metric.',
    sampleBadge: 'The Catalyst vs. The Forensic',
  },
  {
    step: '03',
    tag: 'MANIPULATION FIREWALL',
    title: 'A hostile auditor strikes out fake rumours and hidden prompt attacks',
    plainEnglish:
      'What happens if an anonymous WhatsApp tip or poisoned article tries to trick the AI into yelling "99% BUY"?',
    whyItMatters:
      'Our Python sanitizer flags suspicious inputs first, and The Red-Teamer stamps uncorroborated claims STRUCK FROM RECORD.',
    sampleBadge: 'Zero Rumour Contamination',
  },
  {
    step: '04',
    tag: 'PLAIN-ENGLISH DECISION',
    title: 'One beginner-friendly verdict plus automatic ₹10,00,000 safety caps',
    plainEnglish:
      'The Chair speaks in everyday English: clear forecast vs. Nifty 50, what would prove the call wrong, and whether staying in cash (NO_TRADE) is smarter.',
    whyItMatters:
      'All position weights and drawdown brakes run deterministically in Python—max 20% in one stock, max 35% in one sector.',
    sampleBadge: 'Bounded Paper Allocation or NO_TRADE',
  },
]

const DESK_MODES = [
  {
    number: '01',
    title: 'Research Any NSE Stock',
    description:
      'Pick a Nifty 50 leader or search any NSE company. Read the verdict, bull-vs-bear debate, and every verified source.',
    cta: 'Open Stock Research',
    action: 'research' as const,
  },
  {
    number: '02',
    title: 'Test a Breaking News or Fake Tip',
    description:
      'Drop a real RBI rate shock, fake fraud rumour, or prompt-injection attack into the feed and inspect the Before vs. After diff.',
    cta: 'Open Shock Tester',
    action: 'shock' as const,
  },
  {
    number: '03',
    title: 'Build a Safe Paper Portfolio',
    description:
      'Spread ₹10,00,000 virtual capital across stocks under hard risk limits and replay history to check performance vs. Nifty 50.',
    cta: 'Open Paper Portfolio',
    action: 'portfolio' as const,
  },
]

export function LandingPage({
  onLaunchDashboard,
  onOpenShock,
  onOpenPortfolio,
}: LandingPageProps) {
  const containerRef = useRef<HTMLDivElement>(null)

  useGSAP(
    () => {
      const mm = gsap.matchMedia()

      mm.add('(prefers-reduced-motion: no-preference)', () => {
        // 1. Hero choreographed entrance timeline
        const heroTl = gsap.timeline({
          defaults: { duration: 0.65, ease: 'power3.out' },
        })
        heroTl
          .from('.hero-stagger', {
            y: 22,
            autoAlpha: 0,
            stagger: 0.08,
          })
          .from(
            '.hero-preview-card',
            {
              y: 26,
              scale: 0.985,
              autoAlpha: 0,
              duration: 0.75,
            },
            '<0.15',
          )
          .from(
            '.hero-preview-step',
            {
              x: -10,
              autoAlpha: 0,
              stagger: 0.09,
              duration: 0.45,
            },
            '<0.2',
          )

        // 2. Vertical timeline progress spine scrubbed smoothly on scroll
        gsap.fromTo(
          '.timeline-progress-fill',
          { scaleY: 0, transformOrigin: 'top center' },
          {
            scaleY: 1,
            ease: 'none',
            scrollTrigger: {
              trigger: '.story-stages-wrap',
              start: 'top 72%',
              end: 'bottom 68%',
              scrub: 0.6,
            },
          },
        )

        // 3. Each courtroom stage card animates smoothly as user scrolls into it
        const stageCards = gsap.utils.toArray<HTMLElement>('.story-stage-card')
        stageCards.forEach((card) => {
          gsap.from(card, {
            y: 28,
            autoAlpha: 0,
            duration: 0.6,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: card,
              start: 'top 84%',
              toggleActions: 'play none none reverse',
            },
          })
        })

        // 4. Batched comparison & goal cards entrance
        ScrollTrigger.batch('.scroll-reveal-tile', {
          interval: 0.1,
          batchMax: 3,
          start: 'top 86%',
          onEnter: (batch) =>
            gsap.from(batch, {
              y: 24,
              autoAlpha: 0,
              stagger: 0.1,
              duration: 0.55,
              ease: 'power2.out',
              overwrite: true,
            }),
          once: true,
        })
      })

      mm.add('(prefers-reduced-motion: reduce)', () => {
        gsap.set(
          '.hero-stagger, .hero-preview-card, .hero-preview-step, .story-stage-card, .scroll-reveal-tile',
          { autoAlpha: 1, y: 0, x: 0, scale: 1 },
        )
        gsap.set('.timeline-progress-fill', { scaleY: 1 })
      })
    },
    { scope: containerRef },
  )

  return (
    <div ref={containerRef} className="mx-auto max-w-6xl px-6 py-12 sm:py-20">
      {/* SECTION 1: Hero + Interactive Example Outcome */}
      <section className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
        <div className="lg:col-span-7">
          <div className="hero-stagger chip inline-flex items-center gap-2 bg-[var(--bg-surface)] px-3 py-1 text-xs text-[var(--text-muted)]">
            <span className="font-mono-num uppercase tracking-wider">
              VERITAS · Educational NSE Investment Research Desk
            </span>
          </div>

          <h1 className="hero-stagger mt-6 text-4xl font-normal leading-[1.08] tracking-[-0.025em] text-[var(--text-primary)] sm:text-5xl lg:text-[54px]">
            Stop guessing from stock tips. Watch four analysts verify the facts.
          </h1>

          <p className="hero-stagger mt-5 max-w-xl text-base leading-relaxed text-[var(--text-muted)] sm:text-lg">
            Pick any Indian stock on NSE. Four specialized AI analysts debate real prices, company
            filings, and news—strike out fake rumours and hidden prompt traps—and tell you in plain
            English whether to allocate paper capital or stay safely in cash.
          </p>

          <div className="hero-stagger mt-7 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={onLaunchDashboard}
              className="btn-cta inline-flex items-center gap-2 px-5 py-2.5 text-sm"
            >
              <span>Research an NSE Stock</span>
              <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
            </button>
            <button
              type="button"
              onClick={onOpenShock}
              className="btn-ink inline-flex items-center gap-2 px-5 py-2.5 text-sm"
            >
              <ShieldAlert className="h-4 w-4" strokeWidth={1.75} />
              <span>Test a Fake Rumour Attack</span>
            </button>
          </div>

          <div className="hero-stagger mt-6 flex flex-wrap gap-x-6 gap-y-2 text-xs text-[var(--text-muted)]">
            <span>✓ Paper Trading Only (₹10,00,000 virtual)</span>
            <span>✓ Every Claim Links to a Source ID</span>
            <span>✓ Plain-English Indian Retail Mode</span>
          </div>
        </div>

        {/* Example Question -> Committee Outcome Card */}
        <div className="hero-preview-card surface-card p-6 lg:col-span-5">
          <div className="flex items-center justify-between hairline-b pb-3">
            <span className="font-mono-num text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
              Sample Question Answered
            </span>
            <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--state-pos)]">
              100% VERIFIED
            </span>
          </div>

          <p className="mt-4 text-sm font-medium text-[var(--text-primary)]">
            “Should I put paper money into HDFC Bank for the next 4 weeks?”
          </p>

          <div className="mt-4 space-y-2">
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">1. Python Numbers & Filings</span>
              <span className="font-mono-num text-[var(--text-muted)]">as_of locked</span>
            </div>
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">2. Catalyst vs. Forensic</span>
              <span className="font-mono-num text-[var(--text-muted)]">6 cited claims</span>
            </div>
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">3. Red-Team Manipulation Check</span>
              <span className="font-mono-num text-[var(--state-neg)]">1 rumour struck</span>
            </div>
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">4. Chair Verdict & Risk Cap</span>
              <span className="font-mono-num text-[var(--state-pos)]">₹1,42,000 max</span>
            </div>
          </div>

          <div className="mt-4 hairline-t pt-4">
            <div className="flex items-baseline justify-between">
              <span className="text-xs text-[var(--text-muted)]">Outcome vs. Nifty 50</span>
              <span className="font-mono-num text-sm font-medium text-[var(--state-pos)]">
                64% OUTPERFORM (4W)
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-[var(--text-muted)]">
              <strong className="font-medium text-[var(--text-primary)]">
                Why compare to Nifty 50?
              </strong>{' '}
              Nifty 50 represents India&apos;s top 50 blue-chip stocks. Picking a single stock only
              makes sense if it has a verified edge over just holding the index.
            </p>
          </div>
        </div>
      </section>

      {/* SECTION 2: Scroll-Driven 4-Stage Courtroom Timeline */}
      <section className="mt-24 sm:mt-28">
        <div className="flex flex-wrap items-end justify-between gap-3 hairline-b pb-4">
          <div>
            <div className="font-mono-num text-xs uppercase tracking-wider text-[var(--text-muted)]">
              Step-by-Step Workflow
            </div>
            <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
              What happens the moment you pick a stock
            </h2>
          </div>
          <span className="font-mono-num text-xs text-[var(--text-muted)]">
            SCROLL TO TRACE THE AUDIT
          </span>
        </div>

        <div className="story-stages-wrap relative mt-10 pl-8 sm:pl-12">
          {/* Background hairline rail + GSAP scroll-scrubbed progress fill */}
          <div
            aria-hidden="true"
            className="absolute top-2 bottom-2 left-3 w-px bg-[var(--border)] sm:left-4"
          />
          <div
            aria-hidden="true"
            className="timeline-progress-fill absolute top-2 bottom-2 left-3 w-[2px] -translate-x-[0.5px] bg-[var(--text-primary)] will-change-transform sm:left-4"
          />

          <div className="space-y-6">
            {STORY_STAGES.map((stage) => (
              <article
                key={stage.step}
                className="story-stage-card surface-card relative p-6 will-change-transform"
              >
                <span
                  aria-hidden="true"
                  className="absolute top-7 -left-[25px] flex h-4 w-4 items-center justify-center rounded-full bg-[var(--bg-canvas)] hairline sm:-left-[37px]"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-[var(--text-primary)]" />
                </span>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="font-mono-num text-xs font-medium text-[var(--text-primary)]">
                      STAGE {stage.step}
                    </span>
                    <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-muted)]">
                      {stage.tag}
                    </span>
                  </div>
                  <span className="font-mono-num text-xs text-[var(--text-muted)]">
                    {stage.sampleBadge}
                  </span>
                </div>

                <h3 className="mt-3 text-lg font-medium text-[var(--text-primary)] sm:text-xl">
                  {stage.title}
                </h3>

                <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <p className="text-sm leading-relaxed text-[var(--text-primary)]">
                    {stage.plainEnglish}
                  </p>
                  <div className="subtle-card p-3.5 text-xs leading-relaxed text-[var(--text-muted)]">
                    <span className="block font-medium text-[var(--text-primary)]">
                      Why this protects you
                    </span>
                    <span className="mt-1 block">{stage.whyItMatters}</span>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* SECTION 3: Why VERITAS vs. Generic Stock Tips */}
      <section className="mt-24">
        <div className="hairline-b pb-4">
          <div className="font-mono-num text-xs uppercase tracking-wider text-[var(--text-muted)]">
            Built Against Real Failures
          </div>
          <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
            Generic AI chatbots vs. VERITAS Desk
          </h2>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="scroll-reveal-tile surface-card p-6 will-change-transform">
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--state-neg)]">
              <XCircle className="h-4 w-4" strokeWidth={1.75} />
              <span>Typical Stock Chatbot / Social Tip</span>
            </div>
            <ul className="mt-4 space-y-2.5 text-sm text-[var(--text-muted)]">
              <li>• Invents confident price targets without showing where numbers came from.</li>
              <li>• Falls for unverified Telegram/WhatsApp fraud rumours and hype headlines.</li>
              <li>• Can be hijacked by hidden prompt injections inside articles.</li>
              <li>• Never refuses a bad trade or caps how much capital you risk on one stock.</li>
            </ul>
          </div>

          <div className="scroll-reveal-tile surface-card p-6 will-change-transform">
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--state-pos)]">
              <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} />
              <span>VERITAS Audited Research Desk</span>
            </div>
            <ul className="mt-4 space-y-2.5 text-sm text-[var(--text-primary)]">
              <li>• Every claim maps to a clickable source ID or deterministic Python math.</li>
              <li>• Quarantine flags and Red-Team cross-examination strike out weak rumours.</li>
              <li>• Untrusted news is isolated from AI system instructions automatically.</li>
              <li>• Enforces 20% single-stock, 35% sector, and 10% drawdown caps—or NO_TRADE.</li>
            </ul>
          </div>
        </div>
      </section>

      {/* SECTION 4: What You Can Do Inside the App */}
      <section className="mt-24">
        <div className="hairline-b pb-4">
          <div className="font-mono-num text-xs uppercase tracking-wider text-[var(--text-muted)]">
            Start in 60 Seconds
          </div>
          <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
            Three things you can do inside VERITAS
          </h2>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-3">
          {DESK_MODES.map((mode) => (
            <div
              key={mode.number}
              className="scroll-reveal-tile surface-card flex flex-col justify-between p-6 will-change-transform"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-mono-num text-xs text-[var(--text-muted)]">
                    FLOW {mode.number}
                  </span>
                  {mode.action === 'research' && (
                    <Scale className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                  )}
                  {mode.action === 'shock' && (
                    <ShieldAlert className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                  )}
                  {mode.action === 'portfolio' && (
                    <TrendingUp className="h-4 w-4 text-[var(--text-muted)]" strokeWidth={1.75} />
                  )}
                </div>
                <h3 className="mt-3 text-base font-medium text-[var(--text-primary)]">
                  {mode.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">
                  {mode.description}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  if (mode.action === 'research') onLaunchDashboard()
                  else if (mode.action === 'shock') onOpenShock()
                  else onOpenPortfolio()
                }}
                className="btn-ghost mt-6 inline-flex items-center justify-between px-3.5 py-2 text-xs"
              >
                <span>{mode.cta}</span>
                <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* SECTION 5: Final Call to Action + Mandatory Disclosures */}
      <section className="scroll-reveal-tile mt-20 surface-card p-6 sm:p-8 will-change-transform">
        <div className="flex flex-wrap items-center justify-between gap-6">
          <div className="max-w-xl">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-primary)]">
              <ShieldCheck className="h-4 w-4 text-[var(--state-pos)]" strokeWidth={1.75} />
              <span>Ready to inspect a stock?</span>
            </div>
            <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)]">
              Pick an NSE company and watch the committee debate live.
            </h2>
          </div>
          <button
            type="button"
            onClick={onLaunchDashboard}
            className="btn-cta inline-flex items-center gap-2 px-5 py-2.5 text-sm"
          >
            <span>Open Research Desk</span>
            <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>
      </section>

      <footer className="mt-14 hairline-t pt-6 text-xs leading-relaxed text-[var(--text-muted)]">
        <p>
          Educational research only — VERITAS is not SEBI-registered and does not provide
          investment advice. No promised or guaranteed returns. Paper trading simulation only; no
          live brokerage orders or real money are executed.
        </p>
      </footer>
    </div>
  )
}
