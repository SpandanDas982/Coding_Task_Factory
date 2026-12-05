import * as React from 'react';
import { ChevronDown } from 'lucide-react';

const FAQS = [
  {
    q: 'What is SWYRITH?',
    a: 'SWYRITH (by SWYRA) is an evidence-driven platform for generating and evaluating AI coding tasks from real Python repositories. It turns source code into executable challenges, validates them with G1–G7 gates and adversarial testing, and records Task Passports for reproducible evaluation.',
  },
  {
    q: 'What is the difference between Type A and Type B tasks?',
    a: 'Type A (Restore) removes existing functionality from a covered function and asks a model to reconstruct it, using the original implementation as the reference. Type B (Feature) generates a bounded new feature, a specification, a stub, hidden tests, and independent implementations.',
  },
  {
    q: 'How are generated coding tasks validated?',
    a: 'Every candidate task is evaluated in an isolated sandbox against seven sequential validation gates (G1–G7): stub fails / reference passes (G1), existing repo suite for Type B (G2, skipped for Type A), repeat stability (G3), Adversarial Task Arena (G4), duplicate detection (G5), spec-test alignment judge (G6), and independent solver verification (G7).',
  },
  {
    q: 'How does the Adversarial Task Arena work?',
    a: 'Extending gate G4, the Arena generates intentionally incorrect or shortcut implementations and requirement-linked counterexamples to challenge weak test suites. If a wrong solution passes, SWYRITH can apply bounded test repair within its retry budget and re-run validation.',
  },
  {
    q: 'What is a Task Passport?',
    a: 'A Task Passport (passport.json) records the pinned repository revision, runtime identity, artifact SHA-256 hashes, and validation evidence. It can be verified offline with `factory verify-passport`.',
  },
  {
    q: 'Can I inspect results without API credentials?',
    a: 'Yes. The read-only FastAPI + React dashboard can be launched against pre-recorded `samples/runs/` artifacts without model API credentials or a live Docker daemon.',
  },
  {
    q: 'Does replay require new model inference?',
    a: 'No. Deterministic replay reuses recorded model responses (`provider_time_s: 0.0`) and reproduces all 7 non-timing artifacts with exact SHA-256 parity.',
  },
  {
    q: 'Which programming languages are currently supported?',
    a: 'Currently Python repositories are supported (using Python AST, pytest, and coverage contexts).',
  },
  {
    q: 'Is SWYRITH production-ready?',
    a: 'No. The current release is a working prototype built for Hackathon Track 1. Live runs were demonstrated on a single pinned repository (tinydb @ 811910c), and multi-repo stretch targets are deferred.',
  },
];

export function FaqSection() {
  const [openIndex, setOpenIndex] = React.useState<number | null>(0);

  return (
    <section
      id="faq"
      className="mx-auto max-w-4xl px-4 sm:px-6 py-20 border-t border-border/60"
    >
      <div className="space-y-3 mb-10">
        <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-muted-foreground">
          FAQ
        </p>
        <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground">
          Technical questions, answered directly.
        </h2>
      </div>

      <div className="divide-y divide-border/60 border-y border-border/60">
        {FAQS.map((item, idx) => {
          const isOpen = openIndex === idx;
          return (
            <div key={item.q} className="py-4">
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpenIndex(isOpen ? null : idx)}
                className="w-full flex items-center justify-between gap-4 text-left cursor-pointer"
              >
                <span className="text-sm sm:text-base font-medium text-foreground">
                  {item.q}
                </span>
                <ChevronDown
                  className={`h-4 w-4 text-muted-foreground shrink-0 transition-transform ${
                    isOpen ? 'rotate-180' : ''
                  }`}
                  aria-hidden="true"
                />
              </button>
              {isOpen && (
                <p className="mt-3 text-sm text-muted-foreground leading-relaxed pr-6">
                  {item.a}
                </p>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
