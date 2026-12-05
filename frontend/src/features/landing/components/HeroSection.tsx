import * as React from 'react';
import { ArrowRight, GitCommit, Shield, CheckCircle2, XCircle, Box, Cpu } from 'lucide-react';

interface HeroSectionProps {
  onOpenDashboard: () => void;
}

const PIPELINE_NODES = [
  { id: 'repo', label: 'Repository', meta: 'tinydb @ 811910c', icon: GitCommit },
  { id: 'factory', label: 'Task Factory', meta: 'Type A / Type B', icon: Cpu },
  { id: 'sandbox', label: 'Sandbox', meta: 'Docker isolated', icon: Box },
  { id: 'gates', label: 'Validation Gates', meta: 'G1–G7 + Arena', icon: Shield },
  { id: 'passport', label: 'Task Passport', meta: 'SHA-256 sealed', icon: CheckCircle2 },
];

const GATES = ['G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7'];

export function HeroSection({ onOpenDashboard }: HeroSectionProps) {
  const [activeStep, setActiveStep] = React.useState(0);
  const [activeGate, setActiveGate] = React.useState(0);
  const [outcome, setOutcome] = React.useState<'accepted' | 'rejected'>('accepted');
  const [tilt, setTilt] = React.useState({ x: 0, y: 0 });
  const containerRef = React.useRef<HTMLDivElement>(null);
  const [inView, setInView] = React.useState(true);

  React.useEffect(() => {
    const el = containerRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      ([entry]) => setInView(entry.isIntersecting),
      { threshold: 0.1 }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  React.useEffect(() => {
    if (!inView) return;
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) return;

    const timer = window.setInterval(() => {
      setActiveStep((prev) => {
        const next = (prev + 1) % PIPELINE_NODES.length;
        if (next === 0) {
          setOutcome((o) => (o === 'accepted' ? 'rejected' : 'accepted'));
        }
        return next;
      });
      setActiveGate((prev) => (prev + 1) % GATES.length);
    }, 1400);

    return () => window.clearInterval(timer);
  }, [inView]);

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width - 0.5;
    const ny = (e.clientY - rect.top) / rect.height - 0.5;
    setTilt({ x: -ny * 7, y: nx * 9 });
  };

  const resetTilt = () => setTilt({ x: 0, y: 0 });

  return (
    <section
      id="top"
      ref={containerRef}
      className="relative mx-auto max-w-6xl px-4 sm:px-6 pt-14 pb-20 sm:pt-20 sm:pb-28"
    >
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-10 items-center">
        {/* Left copy */}
        <div className="lg:col-span-6 space-y-6">
          <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-violet-300">
            EVIDENCE-DRIVEN AI CODING INFRASTRUCTURE
          </p>

          <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight text-[#f4f4f6] leading-[1.08]">
            Build coding benchmarks you can trust.
          </h1>

          <p className="text-lg sm:text-xl text-[#c4c8d4] font-normal leading-snug">
            Without unreliable tests, ambiguous tasks or unverifiable results.
          </p>

          <p className="text-sm sm:text-base text-[#8a8f9e] leading-relaxed max-w-xl">
            Transform real repositories into executable coding challenges. Validate them
            through isolated execution, adversarial testing and reproducible evidence
            before using them to evaluate AI models.
          </p>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button
              type="button"
              onClick={onOpenDashboard}
              className="inline-flex items-center gap-2 rounded-lg bg-[#f4f4f6] px-5 py-2.5 text-sm font-semibold text-[#090a0f] hover:bg-white transition-colors cursor-pointer"
            >
              Explore Dashboard
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
            <a
              href="https://github.com/SGOD-pro/Coding_Task_Factory"
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-2 rounded-lg border border-white/15 bg-[#12141d] px-5 py-2.5 text-sm font-medium text-[#e4e6ed] hover:border-white/25 hover:bg-[#171925] transition-colors"
            >
              View GitHub
            </a>
          </div>
        </div>

        {/* Right interactive isometric 3D pipeline */}
        <div
          className="lg:col-span-6 iso-stage"
          onMouseMove={handleMouseMove}
          onMouseLeave={resetTilt}
        >
          <div
            className="iso-plane rounded-2xl border border-white/10 bg-[#0d0f16] p-5 sm:p-6 shadow-2xl"
            style={{
              transform: `rotateX(${4 + tilt.x}deg) rotateY(${-5 + tilt.y}deg)`,
            }}
          >
            <div className="flex items-center justify-between border-b border-white/8 pb-3 mb-5">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-violet-400" />
                <span className="font-mono text-[11px] text-[#c4c8d4]">
                  SWYRITH Pipeline
                </span>
              </div>
              <span className="font-mono text-[10px] text-[#8a8f9e] rounded border border-white/10 px-2 py-0.5">
                Workflow demonstration — not live execution
              </span>
            </div>

            {/* 5-stage isometric flow */}
            <div className="space-y-2.5">
              {PIPELINE_NODES.map((node, idx) => {
                const Icon = node.icon;
                const isActive = idx === activeStep;
                const isPassed = idx < activeStep;
                return (
                  <button
                    key={node.id}
                    type="button"
                    onClick={() => setActiveStep(idx)}
                    className={`w-full text-left flex items-center justify-between rounded-xl border px-3.5 py-2.5 transition-all cursor-pointer ${
                      isActive
                        ? 'border-violet-400/50 bg-violet-500/10'
                        : isPassed
                          ? 'border-emerald-500/25 bg-emerald-500/5'
                          : 'border-white/8 bg-[#12141d]/70 hover:border-white/15'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <span
                        className={`flex h-7 w-7 items-center justify-center rounded-lg border ${
                          isActive
                            ? 'border-violet-400/40 bg-violet-500/20 text-violet-300'
                            : isPassed
                              ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-300'
                              : 'border-white/10 bg-[#090a0f] text-[#8a8f9e]'
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                      <div>
                        <div className="text-xs font-medium text-[#f4f4f6]">
                          {node.label}
                        </div>
                        <div className="font-mono text-[11px] text-[#8a8f9e]">
                          {node.meta}
                        </div>
                      </div>
                    </div>

                    <span className="font-mono text-[10px] tabular-nums">
                      {isActive ? (
                        <span className="text-violet-300">RUNNING</span>
                      ) : isPassed ? (
                        <span className="text-emerald-400">VERIFIED</span>
                      ) : (
                        <span className="text-[#64697a]">QUEUED</span>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>

            {/* Sequential G1-G7 + Accepted/Rejected path */}
            <div className="mt-5 pt-4 border-t border-white/8 space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] text-[#8a8f9e]">
                  Validation Gates (G1–G7)
                </span>
                <span className="font-mono text-[11px] text-[#c4c8d4]">
                  task-001 · QueryInstance.__init__
                </span>
              </div>

              <div className="grid grid-cols-7 gap-1.5">
                {GATES.map((gate, i) => {
                  const isCurrent = i === activeGate;
                  const isRejectedG1 = outcome === 'rejected' && gate === 'G1';
                  return (
                    <div
                      key={gate}
                      className={`rounded-md border py-1.5 text-center font-mono text-[11px] transition-colors ${
                        isRejectedG1
                          ? 'border-rose-500/50 bg-rose-500/15 text-rose-300'
                          : isCurrent
                            ? 'border-violet-400/50 bg-violet-500/15 text-violet-200'
                            : 'border-white/8 bg-[#12141d] text-[#a1a6b5]'
                      }`}
                    >
                      {gate}
                    </div>
                  );
                })}
              </div>

              {/* Outcome branch */}
              <div className="grid grid-cols-2 gap-2 pt-1">
                <div
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                    outcome === 'accepted'
                      ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                      : 'border-white/8 bg-[#12141d]/50 text-[#64697a]'
                  }`}
                >
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="font-mono text-[11px]">Accepted → Passport</span>
                </div>
                <div
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                    outcome === 'rejected'
                      ? 'border-rose-500/40 bg-rose-500/10 text-rose-200'
                      : 'border-white/8 bg-[#12141d]/50 text-[#64697a]'
                  }`}
                >
                  <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="font-mono text-[11px]">Rejected → Evidence</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
