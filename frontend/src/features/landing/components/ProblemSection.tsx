import * as React from 'react';
import { AlertTriangle, FileWarning, GitBranch, Terminal } from 'lucide-react';

const PROBLEMS = [
  {
    id: 'weak-tests',
    title: 'Weak Tests',
    summary:
      'Incorrect implementations can pass poorly designed test suites when edge cases and requirement boundaries are not exercised.',
    icon: AlertTriangle,
    label: 'pytest · arena_witness',
    code: `- if coupon.expired: raise ValueError("expired")
+ return order.total * (1 - coupon.discount)  # skips expiry check`,
    output: 'Initial suite: 4 passed  |  Arena witness: FAILED (expired coupon accepted)',
    status: 'Caught by G4 Arena',
  },
  {
    id: 'ambiguous-tasks',
    title: 'Ambiguous Tasks',
    summary:
      'Specifications and expected behavior can contradict each other, causing valid solutions to fail hidden assertions.',
    icon: FileWarning,
    label: 'spec.md vs hidden_tests.py',
    code: `Spec:   "Return None when hashval is unhashable"
Test:   assert QueryInstance(..., hashval=[1, 2]) raises TypeError`,
    output: 'G6 Spec-Test Judge: CONTRADICTION DETECTED → Candidate rejected',
    status: 'Caught by G6 Judge',
  },
  {
    id: 'contamination',
    title: 'Benchmark Contamination',
    summary:
      'Familiar static benchmarks can distort model evaluation when models have memorized public problem sets.',
    icon: GitBranch,
    label: 'tinydb @ 811910c',
    code: `Static benchmark:  memorized solution from training corpus
Pinned repo task:  fresh Type B feature + hidden tests`,
    output: 'Freshly generated from pinned commit 811910ccf6ee',
    status: 'Pinned Revision',
  },
  {
    id: 'unverifiable',
    title: 'Unverifiable Results',
    summary:
      'Missing execution evidence makes results difficult to reproduce across machines, containers, or model versions.',
    icon: Terminal,
    label: 'passport.json',
    code: `"commit": "811910ccf6eeb84a76bf5fdd8ce36800737edf22",
"runtime": "docker:python-3.11-slim",
"sha256_parity": true`,
    output: 'factory verify-passport → valid: true, mismatches: []',
    status: 'Sealed Evidence',
  },
];

export function ProblemSection() {
  const [selected, setSelected] = React.useState(0);
  const current = PROBLEMS[selected];

  return (
    <section className="mx-auto max-w-6xl px-4 sm:px-6 py-20 border-t border-white/8">
      <div className="max-w-2xl space-y-3 mb-12">
        <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-[#8a8f9e]">
          The Problem
        </p>
        <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#f4f4f6]">
          Generating coding tasks is easy. Proving they&apos;re reliable isn&apos;t.
        </h2>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-5 space-y-2.5">
          {PROBLEMS.map((item, idx) => {
            const Icon = item.icon;
            const active = idx === selected;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSelected(idx)}
                className={`w-full text-left rounded-xl border p-4 transition-colors cursor-pointer ${
                  active
                    ? 'border-violet-400/45 bg-[#131520]'
                    : 'border-white/8 bg-[#0d0f16] hover:border-white/15'
                }`}
              >
                <div className="flex items-center gap-2.5 mb-1.5">
                  <Icon
                    className={`h-4 w-4 ${active ? 'text-violet-300' : 'text-[#8a8f9e]'}`}
                    aria-hidden="true"
                  />
                  <span className="text-sm font-medium text-[#f4f4f6]">
                    {item.title}
                  </span>
                </div>
                <p className="text-xs text-[#8a8f9e] leading-relaxed">
                  {item.summary}
                </p>
              </button>
            );
          })}
        </div>

        <div className="lg:col-span-7 rounded-2xl border border-white/10 bg-[#0d0f16] overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/8 px-4 py-3 bg-[#11131c]">
            <span className="font-mono text-xs text-[#c4c8d4]">{current.label}</span>
            <span className="font-mono text-[11px] text-violet-300">
              {current.status}
            </span>
          </div>

          <div className="p-5 space-y-4">
            <pre className="overflow-x-auto rounded-xl border border-white/8 bg-[#090a0f] p-4 font-mono text-xs text-[#d8dce6] leading-relaxed">
              <code>{current.code}</code>
            </pre>

            <div className="rounded-xl border border-white/8 bg-[#12141d] px-4 py-3 font-mono text-xs text-[#a1a6b5]">
              <span className="text-violet-300 mr-2">$</span>
              {current.output}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
