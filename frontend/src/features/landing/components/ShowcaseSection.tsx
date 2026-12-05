import * as React from 'react';
import { ArrowRight } from 'lucide-react';

interface ShowcaseSectionProps {
  onOpenDashboard: () => void;
}

const TABS = [
  { id: 'runs', label: 'Run history' },
  { id: 'tasks', label: 'Task-level results' },
  { id: 'gates', label: 'G1–G7 validation' },
  { id: 'arena', label: 'Adversarial Arena' },
  { id: 'models', label: 'Model comparisons' },
  { id: 'passport', label: 'Task Passport' },
  { id: 'replay', label: 'Replay comparison' },
] as const;

type TabId = (typeof TABS)[number]['id'];

export function ShowcaseSection({ onOpenDashboard }: ShowcaseSectionProps) {
  const [activeTab, setActiveTab] = React.useState<TabId>('runs');

  return (
    <section className="mx-auto max-w-6xl px-4 sm:px-6 py-20 border-t border-white/8">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-6 mb-10">
        <div className="max-w-2xl space-y-3">
          <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-[#8a8f9e]">
            Recorded Evidence
          </p>
          <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#f4f4f6]">
            Don&apos;t take our word for it. Inspect the evidence.
          </h2>
        </div>

        <button
          type="button"
          onClick={onOpenDashboard}
          className="inline-flex items-center gap-2 rounded-lg border border-white/15 bg-[#12141d] px-4 py-2 text-xs font-medium text-[#f4f4f6] hover:border-white/25 hover:bg-[#171925] transition-colors cursor-pointer shrink-0"
        >
          Open Live Dashboard
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      <div className="rounded-2xl border border-white/10 bg-[#0d0f16] overflow-hidden shadow-2xl">
        {/* Tab bar */}
        <div className="flex overflow-x-auto border-b border-white/8 bg-[#11131c] px-2">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`px-3.5 py-3 font-mono text-xs whitespace-nowrap transition-colors cursor-pointer ${
                activeTab === tab.id
                  ? 'text-[#f4f4f6] border-b-2 border-violet-400'
                  : 'text-[#8a8f9e] hover:text-[#c4c8d4]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Content */}
        <div className="p-6 font-mono text-xs text-[#d8dce6]">
          {activeTab === 'runs' && (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse tabular-nums">
                <thead>
                  <tr className="border-b border-white/8 text-[#8a8f9e]">
                    <th className="py-2 pr-4 font-normal">Run ID</th>
                    <th className="py-2 pr-4 font-normal">Type</th>
                    <th className="py-2 pr-4 font-normal">Accepted</th>
                    <th className="py-2 pr-4 font-normal">Tokens</th>
                    <th className="py-2 font-normal">Wall Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  <tr>
                    <td className="py-2.5 pr-4 text-[#f4f4f6]">final-track1-type-a-v9</td>
                    <td className="py-2.5 pr-4">Type A</td>
                    <td className="py-2.5 pr-4 text-emerald-400">2 / 2</td>
                    <td className="py-2.5 pr-4">161,725</td>
                    <td className="py-2.5">17m 25s</td>
                  </tr>
                  <tr>
                    <td className="py-2.5 pr-4 text-[#f4f4f6]">final-track1-type-b-v2</td>
                    <td className="py-2.5 pr-4">Type B</td>
                    <td className="py-2.5 pr-4 text-emerald-400">1 / 1</td>
                    <td className="py-2.5 pr-4">49,424</td>
                    <td className="py-2.5">16m 44s</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'tasks' && (
            <div className="space-y-2">
              <div className="flex justify-between rounded-lg border border-white/8 bg-[#12141d] px-4 py-2.5">
                <span>final-track1-type-a-v9 / task-001 (QueryInstance.__init__)</span>
                <span className="text-emerald-400">ACCEPTED</span>
              </div>
              <div className="flex justify-between rounded-lg border border-white/8 bg-[#12141d] px-4 py-2.5">
                <span>final-track1-type-a-v9 / task-002 (LRUCache)</span>
                <span className="text-emerald-400">ACCEPTED</span>
              </div>
              <div className="flex justify-between rounded-lg border border-white/8 bg-[#12141d] px-4 py-2.5">
                <span>final-track1-type-b-v2 / task-001 (Type B feature)</span>
                <span className="text-emerald-400">ACCEPTED</span>
              </div>
            </div>
          )}

          {activeTab === 'gates' && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {['G1: PASS', 'G2: SKIP (Type A)', 'G3: PASS', 'G4: PASS', 'G5: PASS', 'G6: PASS', 'G7: PASS'].map(
                (g) => (
                  <div
                    key={g}
                    className="rounded-lg border border-white/8 bg-[#12141d] px-3 py-2 text-center"
                  >
                    {g}
                  </div>
                )
              )}
            </div>
          )}

          {activeTab === 'arena' && (
            <div className="space-y-2 text-[#a1a6b5]">
              <div>Run: final-track1-type-a-v9 / task-001</div>
              <div className="text-rose-300">
                2394b0c388799356 → KILLED directly (R3 unhashable hashval witness, repair_attempt: 0)
              </div>
              <div>816715d245618d76, a188750888790c12 → invalid (filtered)</div>
            </div>
          )}

          {activeTab === 'models' && (
            <div className="space-y-2">
              <div className="text-[#8a8f9e] mb-2">
                Recorded on final-track1-type-b-v2 / task-001 (task-level observation):
              </div>
              <div className="flex justify-between rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-emerald-200">
                <span>MiniMaxAI/MiniMax-M3.1-Flash</span>
                <span>resolved: true</span>
              </div>
              <div className="flex justify-between rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-rose-200">
                <span>Qwen/Qwen3-30B-A3B-Instruct-2507</span>
                <span>resolved: false</span>
              </div>
            </div>
          )}

          {activeTab === 'passport' && (
            <div className="space-y-1.5 text-[#a1a6b5]">
              <div className="text-emerald-400">6 / 6 packaged sample passports verified</div>
              <div>factory verify-passport → valid: true, missing_paths: [], mismatches: []</div>
              <div>Pinned repo: tinydb @ 811910ccf6eeb84a76bf5fdd8ce36800737edf22</div>
            </div>
          )}

          {activeTab === 'replay' && (
            <div className="space-y-1.5 text-[#a1a6b5]">
              <div className="text-emerald-400">
                final-track1-type-a-v9-replay &amp; final-track1-type-b-v2-replay
              </div>
              <div>provider_time_s: 0.0 (zero new model inference)</div>
              <div>Exact SHA-256 parity across all 7 non-timing artifacts</div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
