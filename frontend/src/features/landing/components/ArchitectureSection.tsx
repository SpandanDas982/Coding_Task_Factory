import * as React from 'react';

const STAGES = [
  {
    id: 'commit',
    title: 'Repository & Pinned Commit',
    purpose: 'Pin an exact repository revision (e.g. click @ c06d2d0) so every artifact traces to immutable source.',
  },
  {
    id: 'ingest',
    title: 'Repository Ingestion & Analysis',
    purpose: 'Run baseline tests, Python AST parsing, and coverage context extraction to identify covered targets.',
  },
  {
    id: 'generate',
    title: 'Type A / Type B Generation',
    purpose: 'Generate Type A restoration tasks from existing functions or Type B bounded feature tasks.',
  },
  {
    id: 'spec',
    title: 'Specification & Hidden Tests',
    purpose: 'Freeze the task specification, implementation stub, and hidden behavioral test suite.',
  },
  {
    id: 'sandbox',
    title: 'Sandbox + G1–G7 Validation',
    purpose: 'Execute reference and stub in isolated Docker containers and run G1–G7 + Adversarial Arena.',
  },
  {
    id: 'decision',
    title: 'Accepted / Rejected / Bounded Repair',
    purpose: 'Accept tasks that pass all applicable gates, apply bounded repair within retry budget, or reject with recorded failure evidence.',
  },
  {
    id: 'passport',
    title: 'Task Passport',
    purpose: 'Seal commit hash, runtime identity, gate outcomes, and SHA-256 artifact digests into passport.json.',
  },
  {
    id: 'eval',
    title: 'Blind Model Evaluation',
    purpose: 'Evaluate independent models against the validated task and hidden tests without leaking reference code.',
  },
  {
    id: 'harbor',
    title: 'Harbor 0.25.x Export & Qualification',
    purpose: 'Export self-contained Harbor packages and verify NOP=0.0 and Oracle=1.0 against regression and feature suites.',
  },
];

export function ArchitectureSection() {
  const [activeIndex, setActiveIndex] = React.useState(0);
  const stageRefs = React.useRef<(HTMLButtonElement | null)[]>([]);

  React.useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            const idx = Number(entry.target.getAttribute('data-stage-index'));
            if (!Number.isNaN(idx)) setActiveIndex(idx);
          }
        });
      },
      { rootMargin: '-35% 0px -45% 0px', threshold: 0.1 }
    );

    stageRefs.current.forEach((el) => {
      if (el) observer.observe(el);
    });

    return () => observer.disconnect();
  }, []);

  const activeStage = STAGES[activeIndex];

  return (
    <section
      id="architecture"
      className="mx-auto max-w-6xl px-4 sm:px-6 py-20 border-t border-border/60"
    >
      <div className="max-w-2xl space-y-3 mb-12">
        <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-muted-foreground">
          Architecture
        </p>
        <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground">
          Every stage is bounded, inspected, and recorded.
        </h2>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        <div className="lg:col-span-7 space-y-2">
          {STAGES.map((stage, idx) => {
            const isActive = idx === activeIndex;
            const isDecision = stage.id === 'decision';
            return (
              <button
                key={stage.id}
                ref={(el) => {
                  stageRefs.current[idx] = el;
                }}
                data-stage-index={idx}
                type="button"
                onClick={() => setActiveIndex(idx)}
                className={`w-full text-left flex items-center justify-between rounded-xl border px-4 py-3 transition-colors cursor-pointer ${
                  isActive
                    ? 'border-secondary/60 bg-muted/60'
                    : 'border-border/60 bg-card hover:border-border'
                }`}
              >
                <div className="flex items-center gap-3">
                  <span className="font-mono text-xs text-muted-foreground tabular-nums w-5">
                    {String(idx + 1).padStart(2, '0')}
                  </span>
                  <span className="text-sm font-medium text-foreground">
                    {stage.title}
                  </span>
                </div>
                {isDecision && (
                  <span className="font-mono text-[10px] text-warning">
                    Accept · Repair · Reject
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="lg:col-span-5 lg:sticky lg:top-24 rounded-2xl border border-border bg-card p-6 space-y-4">
          <div className="font-mono text-xs text-secondary">
            Stage {String(activeIndex + 1).padStart(2, '0')} / {STAGES.length}
          </div>
          <h3 className="text-xl font-semibold text-foreground">
            {activeStage.title}
          </h3>
          <p className="text-sm text-muted-foreground leading-relaxed">
            {activeStage.purpose}
          </p>

          {activeStage.id === 'decision' && (
            <div className="pt-2 grid grid-cols-3 gap-2 font-mono text-[11px]">
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-2 text-emerald-200 text-center">
                Accepted
              </div>
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-2 text-amber-200 text-center">
                Bounded Repair
              </div>
              <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-2 text-rose-200 text-center">
                Rejected
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
