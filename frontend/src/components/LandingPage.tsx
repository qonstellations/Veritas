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
    tag: 'FACTS',
    title: 'Check the facts',
    plainEnglish:
      'Pulls real NSE prices, company financials, and official filings up to your chosen date.',
    whyItMatters: 'Every claim links back to a real source so nothing can be made up.',
    sampleBadge: 'Source-linked data',
  },
  {
    step: '02',
    tag: 'DEBATE',
    title: 'Hear both sides',
    plainEnglish:
      'One view looks for growth, another hunts for risks, and a fact-checker throws out weak claims or rumours.',
    whyItMatters: 'You see both the upside and the dangers before risking a rupee.',
    sampleBadge: 'Growth vs. Risks',
  },
  {
    step: '03',
    tag: 'DECISION',
    title: 'Get a clear answer',
    plainEnglish:
      'Plain-English summary, simple odds over the next 4 weeks, and what could change our mind.',
    whyItMatters: 'No confusing finance jargon—just clear reasoning anyone can follow.',
    sampleBadge: '4-week outlook',
  },
  {
    step: '04',
    tag: 'SAFETY',
    title: 'Practice safely',
    plainEnglish:
      'Builds a pretend portfolio with built-in safety caps, and happily skips stocks when the evidence isn’t strong enough.',
    whyItMatters: 'No single stock takes too much of your practice budget.',
    sampleBadge: 'Practice money only',
  },
]

const DESK_MODES = [
  {
    number: '01',
    title: 'Research Any Stock',
    description:
      'Pick an Indian company, read both sides in plain English, and click through to the exact sources.',
    cta: 'Research a Stock',
    action: 'research' as const,
  },
  {
    number: '02',
    title: 'Test a Breaking News Event',
    description:
      'Drop in a rate hike, fake fraud rumour, or tricked document and watch how the verdict reacts.',
    cta: 'Open News Tester',
    action: 'shock' as const,
  },
  {
    number: '03',
    title: 'Practice With ₹10,00,000',
    description:
      'Build a balanced practice portfolio with automatic safety limits and test how it held up in the past.',
    cta: 'Open Practice Portfolio',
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
      {/* Hero */}
      <section className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
        <div className="lg:col-span-7">
          <div className="hero-stagger chip inline-flex items-center gap-2 bg-[var(--bg-surface)] px-3 py-1 text-xs text-[var(--text-muted)]">
            <span>Indian Stock Research · Practice Money Only</span>
          </div>

          <h1 className="hero-stagger mt-6 text-4xl font-normal leading-[1.08] tracking-[-0.025em] text-[var(--text-primary)] sm:text-5xl lg:text-[54px]">
            Know why before you buy.
          </h1>

          <p className="hero-stagger mt-5 max-w-xl text-base leading-relaxed text-[var(--text-muted)] sm:text-lg">
            Stock tips and headlines are noisy. VERITAS checks real Indian market numbers, argues
            both sides of a company, ignores fake rumours, and tests ideas with practice money—with
            every claim linked to its source.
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
              onClick={onOpenShock}
              className="btn-ink inline-flex items-center gap-2 px-5 py-2.5 text-sm"
            >
              <ShieldAlert className="h-4 w-4" strokeWidth={1.75} />
              <span>Test a Fake Rumour</span>
            </button>
          </div>

          <div className="hero-stagger mt-6 flex flex-wrap gap-x-6 gap-y-2 text-xs text-[var(--text-muted)]">
            <span>✓ ₹10,00,000 practice budget</span>
            <span>✓ Every claim cites its source</span>
            <span>✓ Built-in safety caps</span>
          </div>
        </div>

        {/* Plain Example Outcome Card */}
        <div className="hero-preview-card surface-card p-6 lg:col-span-5">
          <div className="flex items-center justify-between hairline-b pb-3">
            <span className="text-xs font-medium text-[var(--text-muted)]">Sample Check</span>
            <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--state-pos)]">
              Verified Sources
            </span>
          </div>

          <p className="mt-4 text-sm font-medium text-[var(--text-primary)]">
            “Is HDFC Bank a good practice pick for the next 4 weeks?”
          </p>

          <div className="mt-4 space-y-2">
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">1. Prices &amp; company filings</span>
              <span className="text-[var(--text-muted)]">Checked</span>
            </div>
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">2. Case to buy vs. case to skip</span>
              <span className="text-[var(--text-muted)]">6 linked points</span>
            </div>
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">3. Fact-check &amp; rumour filter</span>
              <span className="text-[var(--state-neg)]">1 rumour ignored</span>
            </div>
            <div className="hero-preview-step subtle-card flex items-center justify-between px-3 py-2 text-xs">
              <span className="text-[var(--text-primary)]">4. Safe practice size</span>
              <span className="font-mono-num text-[var(--state-pos)]">₹1,42,000 max</span>
            </div>
          </div>

          <div className="mt-4 hairline-t pt-4">
            <div className="flex items-baseline justify-between">
              <span className="text-xs text-[var(--text-muted)]">Verdict vs. Nifty 50</span>
              <span className="font-mono-num text-sm font-medium text-[var(--state-pos)]">
                Buy · 64% odds
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-[var(--text-muted)]">
              <strong className="font-medium text-[var(--text-primary)]">
                Why compare to Nifty 50?
              </strong>{' '}
              Nifty 50 tracks India&apos;s top 50 companies. Picking a single stock only makes sense
              if it can beat buying the whole index.
            </p>
          </div>
        </div>
      </section>

      {/* Scroll-Driven 4-Step Story */}
      <section className="mt-24 sm:mt-28">
        <div className="flex flex-wrap items-end justify-between gap-3 hairline-b pb-4">
          <div>
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
              How It Works
            </div>
            <h2 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
              Four simple steps from question to clear answer
            </h2>
          </div>
          <span className="text-xs text-[var(--text-muted)]">Scroll to follow</span>
        </div>

        <div className="story-stages-wrap relative mt-10 pl-8 sm:pl-12">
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
                      Step {stage.step}
                    </span>
                    <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-muted)]">
                      {stage.tag}
                    </span>
                  </div>
                  <span className="text-xs text-[var(--text-muted)]">{stage.sampleBadge}</span>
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
                      Why it matters
                    </span>
                    <span className="mt-1 block">{stage.whyItMatters}</span>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* Comparison */}
      <section className="mt-24">
        <div className="hairline-b pb-4">
          <h2 className="text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
            Social stock tips vs. VERITAS
          </h2>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="scroll-reveal-tile surface-card p-6 will-change-transform">
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--state-neg)]">
              <XCircle className="h-4 w-4" strokeWidth={1.75} />
              <span>Typical Stock Tips</span>
            </div>
            <ul className="mt-4 space-y-2.5 text-sm text-[var(--text-muted)]">
              <li>• Makes bold claims without showing where numbers came from.</li>
              <li>• Falls for unverified chat rumours and hype headlines.</li>
              <li>• Can be tricked by misleading or biased articles.</li>
              <li>• Never warns you to stay in cash or limit your bet size.</li>
            </ul>
          </div>

          <div className="scroll-reveal-tile surface-card p-6 will-change-transform">
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--state-pos)]">
              <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} />
              <span>VERITAS</span>
            </div>
            <ul className="mt-4 space-y-2.5 text-sm text-[var(--text-primary)]">
              <li>• Every claim clicks straight through to its exact source passage.</li>
              <li>• Ignores unverified rumours and shows why they were skipped.</li>
              <li>• Blocks articles that try to manipulate the final verdict.</li>
              <li>• Enforces hard practice safety caps and skips weak setups.</li>
            </ul>
          </div>
        </div>
      </section>

      {/* Three Things You Can Do */}
      <section className="mt-24">
        <div className="hairline-b pb-4">
          <h2 className="text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-3xl">
            Start in 60 seconds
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
                    {mode.number}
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

      {/* Bottom CTA */}
      <section className="scroll-reveal-tile mt-20 surface-card p-6 sm:p-8 will-change-transform">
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
          <button
            type="button"
            onClick={onLaunchDashboard}
            className="btn-cta inline-flex items-center gap-2 px-5 py-2.5 text-sm"
          >
            <span>Research a Stock</span>
            <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>
      </section>

      <footer className="mt-14 hairline-t pt-6 text-xs leading-relaxed text-[var(--text-muted)]">
        <p>For learning only — uses practice money, not financial advice.</p>
      </footer>
    </div>
  )
}
