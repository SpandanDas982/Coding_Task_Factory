import * as React from 'react';
import { ArrowRight, GitCommit, Shield, CheckCircle2, XCircle, Box, Cpu, Award } from 'lucide-react';
import {
  createInitialPipelineState,
  getGateStatus,
  getNodeStatus,
  nextPipelineState,
  selectPipelineStage,
  type StageId,
} from './heroPipelineMachine';

interface HeroSectionProps {
  onOpenDashboard: () => void;
}

const PIPELINE_NODES: Array<{ id: StageId; label: string; meta: string; icon: typeof GitCommit }> = [
  { id: 'repo', label: 'Repository', meta: 'click @ c06d2d0', icon: GitCommit },
  { id: 'factory', label: 'Task Factory', meta: 'Type B Feature', icon: Cpu },
  { id: 'sandbox', label: 'Sandbox', meta: 'Isolated execution', icon: Box },
  { id: 'gates', label: 'Validation Gates', meta: 'G1–G7 sequential', icon: Shield },
  { id: 'passport', label: 'Task Passport', meta: 'SHA-256 sealed', icon: CheckCircle2 },
  { id: 'harbor', label: 'Harbor Qualification', meta: 'NOP=0.0 · Oracle=1.0', icon: Award },
];

const GATES = ['G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7'];

export function HeroSection({ onOpenDashboard }: HeroSectionProps) {
  const [pipeline, setPipeline] = React.useState(() => {
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    return createInitialPipelineState('accepted', reduced);
  });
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
      setPipeline((prev) => nextPipelineState(prev));
    }, 1050);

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
          <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-secondary">
            EVIDENCE-DRIVEN AI CODING INFRASTRUCTURE
          </p>

          <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight text-foreground leading-[1.08]">
            Build coding benchmarks you can trust.
          </h1>

          <p className="text-lg sm:text-xl text-foreground/85 font-normal leading-snug">
            Without unreliable tests, ambiguous tasks or unverifiable results.
          </p>

          <p className="text-sm sm:text-base text-muted-foreground leading-relaxed max-w-xl">
            Transform real repositories into executable coding challenges. Validate them
            through isolated execution, adversarial testing and reproducible evidence
            before using them to evaluate AI models.
          </p>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button
              type="button"
              onClick={onOpenDashboard}
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground hover:opacity-90 transition-opacity cursor-pointer"
            >
              Explore Dashboard
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
            <a
              href="https://github.com/SpandanDas982/Coding_Task_Factory"
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-5 py-2.5 text-sm font-medium text-foreground hover:bg-muted/60 transition-colors"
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
            className="iso-plane rounded-2xl border border-border bg-card p-5 sm:p-6 shadow-2xl"
            style={{
              transform: `rotateX(${4 + tilt.x}deg) rotateY(${-5 + tilt.y}deg)`,
            }}
          >
            <div className="flex items-center justify-between border-b border-border/60 pb-3 mb-5">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-secondary" />
                <span className="font-mono text-[11px] text-foreground">
                  SWYRITH Pipeline
                </span>
              </div>
              <span className="font-mono text-[10px] text-muted-foreground rounded border border-border px-2 py-0.5">
                Workflow demonstration — not live execution
              </span>
            </div>

            {/* 6-stage sequential flow */}
            <div className="space-y-2">
              {PIPELINE_NODES.map((node) => {
                const Icon = node.icon;
                const status = getNodeStatus(pipeline, node.id);
                const isActive = status === 'running';
                const isPassed = status === 'verified';
                const isFailed = status === 'failed';
                const isSkipped = status === 'skipped';
                return (
                  <button
                    key={node.id}
                    type="button"
                    onClick={() => setPipeline((prev) => selectPipelineStage(prev, node.id))}
                    className={`w-full text-left flex items-center justify-between rounded-xl border px-3.5 py-2 transition-all cursor-pointer ${
                      isFailed
                        ? 'border-rose-500/50 bg-rose-500/10'
                        : isActive
                          ? 'border-violet-400/50 bg-violet-500/10'
                          : isPassed
                            ? 'border-emerald-500/25 bg-emerald-500/5'
                            : 'border-white/8 bg-[#12141d]/70 hover:border-white/15'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <span
                        className={`flex h-7 w-7 items-center justify-center rounded-lg border ${
                          isFailed
                            ? 'border-rose-500/40 bg-rose-500/20 text-rose-300'
                            : isActive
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
                      {isFailed ? (
                        <span className="text-rose-400">FAILED</span>
                      ) : isActive ? (
                        <span className="text-violet-300">RUNNING</span>
                      ) : isPassed ? (
                        <span className="text-emerald-400">VERIFIED</span>
                      ) : isSkipped ? (
                        <span className="text-[#64697a]">SKIPPED</span>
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
                  task-001 · pass_context
                </span>
              </div>

              <div className="grid grid-cols-7 gap-1.5">
                {GATES.map((gate, i) => {
                  const gStatus = getGateStatus(pipeline, i);
                  return (
                    <div
                      key={gate}
                      className={`rounded-md border py-1.5 text-center font-mono text-[11px] transition-colors ${
                        gStatus === 'failed'
                          ? 'border-rose-500/50 bg-rose-500/15 text-rose-300'
                          : gStatus === 'passed'
                            ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                            : gStatus === 'running'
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
                    pipeline.scenario === 'accepted' &&
                    (pipeline.phase === 'passport' || pipeline.phase === 'harbor' || pipeline.phase === 'terminal_hold')
                      ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                      : 'border-white/8 bg-[#12141d]/50 text-[#64697a]'
                  }`}
                >
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="font-mono text-[11px]">Accepted → Passport</span>
                </div>
                <div
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                    pipeline.scenario === 'rejected' && pipeline.phase === 'terminal_hold'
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
