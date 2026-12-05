import { ArrowRight } from 'lucide-react';

interface FinalCtaAndFooterProps {
  onOpenDashboard: () => void;
}

export function FinalCtaAndFooter({ onOpenDashboard }: FinalCtaAndFooterProps) {
  return (
    <>
      <section className="relative mx-auto max-w-6xl px-4 sm:px-6 py-24 border-t border-white/8 overflow-hidden">
        {/* Subtle verification node network SVG */}
        <svg
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 h-full w-full opacity-20"
          viewBox="0 0 800 320"
          fill="none"
        >
          <path
            d="M80 240 L220 140 L400 180 L580 90 L720 160"
            stroke="#8b5cf6"
            strokeWidth="1"
            strokeDasharray="4 4"
            className="animate-pipeline-dash"
          />
          <circle cx="80" cy="240" r="3" fill="#a78bfa" />
          <circle cx="220" cy="140" r="3" fill="#a78bfa" />
          <circle cx="400" cy="180" r="3" fill="#a78bfa" />
          <circle cx="580" cy="90" r="3" fill="#a78bfa" />
          <circle cx="720" cy="160" r="3" fill="#a78bfa" />
        </svg>

        <div className="relative z-10 max-w-2xl mx-auto text-center space-y-5">
          <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-[#f4f4f6]">
            Stop guessing. Start verifying.
          </h2>
          <p className="text-sm sm:text-base text-[#8a8f9e] leading-relaxed">
            Explore coding challenges backed by executable tests, validation evidence and
            reproducible evaluation.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <button
              type="button"
              onClick={onOpenDashboard}
              className="inline-flex items-center gap-2 rounded-lg bg-[#f4f4f6] px-5 py-2.5 text-sm font-semibold text-[#090a0f] hover:bg-white transition-colors cursor-pointer"
            >
              Launch Dashboard
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
            <a
              href="https://github.com/SGOD-pro/Coding_Task_Factory"
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-2 rounded-lg border border-white/15 bg-[#12141d] px-5 py-2.5 text-sm font-medium text-[#e4e6ed] hover:border-white/25 hover:bg-[#171925] transition-colors"
            >
              Explore Source Code
            </a>
          </div>
        </div>
      </section>

      <footer className="border-t border-white/8 bg-[#090a0f]">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 py-10 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-6">
          <div className="flex items-center gap-2.5">
            <img src="/swyra-micro-white.svg" alt="SWYRITH" className="h-5 w-5" />
            <span className="text-sm font-semibold text-[#f4f4f6]">SWYRITH</span>
            <span className="font-mono text-xs text-[#8a8f9e]">by SWYRA</span>
          </div>

          <div className="flex flex-wrap items-center gap-5 text-xs text-[#8a8f9e]">
            <a href="#capabilities" className="hover:text-[#f4f4f6] transition-colors">
              Product
            </a>
            <button
              type="button"
              onClick={onOpenDashboard}
              className="hover:text-[#f4f4f6] transition-colors cursor-pointer"
            >
              Dashboard
            </button>
            <a href="#architecture" className="hover:text-[#f4f4f6] transition-colors">
              Documentation
            </a>
            <a
              href="https://github.com/SGOD-pro/Coding_Task_Factory"
              target="_blank"
              rel="noreferrer noopener"
              className="hover:text-[#f4f4f6] transition-colors"
            >
              GitHub
            </a>
            <a
              href="https://github.com/SGOD-pro/Coding_Task_Factory/blob/main/docs/EVIDENCE.md"
              target="_blank"
              rel="noreferrer noopener"
              className="hover:text-[#f4f4f6] transition-colors"
            >
              Evidence Report
            </a>
          </div>

          <div className="font-mono text-[11px] text-[#64697a]">
            © {new Date().getFullYear()} SWYRA
          </div>
        </div>
      </footer>
    </>
  );
}
