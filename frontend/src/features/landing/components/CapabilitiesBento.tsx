import * as React from 'react';
import {
  Code2,
  ShieldCheck,
  Swords,
  Box,
  FileBadge2,
  Repeat,
  Scale,
  GitPullRequest,
  ChevronDown,
  ChevronRight,
} from 'lucide-react';

const EDITOR_TABS = [
  {
    id: 'original',
    label: 'Original Code',
    code: `class QueryInstance:
    def __init__(self, test, hashval):
        self._test = test
        self._hash = hashval`,
  },
  {
    id: 'spec',
    label: 'Task Spec',
    code: `Type A: Restore QueryInstance.__init__
- Store test callable and hashval
- Preserve is_cacheable() semantics
- Reject unhashable hashval in witness`,
  },
  {
    id: 'stub',
    label: 'Implementation Stub',
    code: `class QueryInstance:
    def __init__(self, test, hashval):
        # TODO: restore initialization
        raise NotImplementedError`,
  },
];

const GATES_DATA = [
  { id: 'G1', name: 'Stub fails / Ref passes', status: 'passed' },
  { id: 'G2', name: 'Repo suite (Type A skip)', status: 'skipped' },
  { id: 'G3', name: 'Clean repeat stability', status: 'passed' },
  { id: 'G4', name: 'Adversarial Arena', status: 'passed' },
  { id: 'G5', name: 'Duplicate detection', status: 'passed' },
  { id: 'G6', name: 'Spec-test alignment', status: 'passed' },
  { id: 'G7', name: 'Independent solver', status: 'passed' },
];

export function CapabilitiesBento() {
  const [editorTab, setEditorTab] = React.useState(0);
  const [passportExpanded, setPassportExpanded] = React.useState(false);
  const [evalExpanded, setEvalExpanded] = React.useState(false);

  return (
    <section
      id="capabilities"
      className="mx-auto max-w-6xl px-4 sm:px-6 py-20 border-t border-white/8"
    >
      <div className="max-w-2xl space-y-3 mb-12">
        <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-[#8a8f9e]">
          Capabilities
        </p>
        <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#f4f4f6]">
          Every task must earn its place.
        </h2>
      </div>

      {/* Asymmetric Bento Grid */}
      <div className="grid grid-cols-1 md:grid-cols-6 gap-4">
        {/* 1. Repository-Native Task Generation (wide) */}
        <div className="md:col-span-4 rounded-2xl border border-white/10 bg-[#0d0f16] p-6 flex flex-col justify-between">
          <div className="space-y-2 mb-5">
            <div className="flex items-center gap-2 text-violet-300">
              <Code2 className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                01 · Repository-Native Task Generation
              </span>
            </div>
            <h3 className="text-lg font-medium text-[#f4f4f6]">
              Generate Type A restoration and Type B feature tasks from real Python repositories.
            </h3>
          </div>

          <div className="rounded-xl border border-white/8 bg-[#090a0f] overflow-hidden">
            <div className="flex border-b border-white/8 bg-[#11131c]">
              {EDITOR_TABS.map((tab, idx) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setEditorTab(idx)}
                  className={`px-3.5 py-2 font-mono text-[11px] transition-colors cursor-pointer ${
                    editorTab === idx
                      ? 'text-[#f4f4f6] bg-[#090a0f] border-b-2 border-violet-400'
                      : 'text-[#8a8f9e] hover:text-[#c4c8d4]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <pre className="p-4 font-mono text-xs text-[#d8dce6] overflow-x-auto leading-relaxed">
              <code>{EDITOR_TABS[editorTab].code}</code>
            </pre>
          </div>
        </div>

        {/* 2. Seven Validation Gates */}
        <div className="md:col-span-2 rounded-2xl border border-white/10 bg-[#0d0f16] p-6 flex flex-col justify-between">
          <div className="space-y-2 mb-4">
            <div className="flex items-center gap-2 text-violet-300">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                02 · Seven Validation Gates
              </span>
            </div>
            <h3 className="text-base font-medium text-[#f4f4f6]">
              Evaluate tasks against G1–G7 quality checks.
            </h3>
          </div>

          <div className="space-y-1.5">
            {GATES_DATA.map((gate) => (
              <div
                key={gate.id}
                className="flex items-center justify-between rounded-lg border border-white/8 bg-[#12141d] px-3 py-1.5"
              >
                <span className="font-mono text-[11px] text-[#c4c8d4]">
                  <span className="text-[#8a8f9e] mr-2">{gate.id}</span>
                  {gate.name}
                </span>
                <span
                  className={`font-mono text-[10px] uppercase ${
                    gate.status === 'passed'
                      ? 'text-emerald-400'
                      : gate.status === 'skipped'
                        ? 'text-amber-300'
                        : 'text-rose-400'
                  }`}
                >
                  {gate.status}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* 3. Adversarial Task Arena */}
        <div className="md:col-span-3 rounded-2xl border border-white/10 bg-[#0d0f16] p-6">
          <div className="space-y-2 mb-4">
            <div className="flex items-center gap-2 text-violet-300">
              <Swords className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                03 · Adversarial Task Arena
              </span>
            </div>
            <h3 className="text-base font-medium text-[#f4f4f6]">
              Challenge weak tests with intentionally incorrect implementations and requirement-linked counterexamples.
            </h3>
          </div>

          <div className="space-y-2 font-mono text-xs">
            <div className="flex items-center justify-between rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2">
              <span className="text-rose-200">2394b0c3 · wrong_hash_store</span>
              <span className="text-rose-300">KILLED (R3 witness)</span>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-white/8 bg-[#12141d] px-3 py-2">
              <span className="text-[#8a8f9e]">816715d2 · invalid_alt</span>
              <span className="text-[#8a8f9e]">INVALID (filtered)</span>
            </div>
          </div>
        </div>

        {/* 4. Isolated Execution */}
        <div className="md:col-span-3 rounded-2xl border border-white/10 bg-[#0d0f16] p-6">
          <div className="space-y-2 mb-4">
            <div className="flex items-center gap-2 text-violet-300">
              <Box className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                04 · Isolated Execution
              </span>
            </div>
            <h3 className="text-base font-medium text-[#f4f4f6]">
              Execute generated implementations inside configured sandbox environments.
            </h3>
          </div>

          <div className="rounded-xl border border-white/8 bg-[#090a0f] p-3.5 font-mono text-[11px] text-[#a1a6b5] space-y-1">
            <div>container: docker · network: disabled</div>
            <div>timeout: 120s · workdir: /workspace</div>
            <div className="text-emerald-400">pytest -q → 18 passed in 0.42s</div>
          </div>
        </div>

        {/* 5. Task Passport */}
        <div className="md:col-span-2 rounded-2xl border border-white/10 bg-[#0d0f16] p-6">
          <div className="space-y-2 mb-4">
            <div className="flex items-center gap-2 text-violet-300">
              <FileBadge2 className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                05 · Task Passport
              </span>
            </div>
            <h3 className="text-base font-medium text-[#f4f4f6]">
              Preserve repository revision, runtime identity, artifact hashes and validation evidence.
            </h3>
          </div>

          <button
            type="button"
            onClick={() => setPassportExpanded((p) => !p)}
            className="w-full flex items-center justify-between rounded-lg border border-white/10 bg-[#12141d] px-3 py-2 font-mono text-xs text-[#e4e6ed] cursor-pointer"
          >
            <span>passport.json · valid: true</span>
            {passportExpanded ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </button>

          {passportExpanded && (
            <div className="mt-2 rounded-lg border border-white/8 bg-[#090a0f] p-3 font-mono text-[11px] text-[#8a8f9e] space-y-1">
              <div>commit: 811910ccf6ee</div>
              <div>missing_paths: []</div>
              <div>mismatches: []</div>
            </div>
          )}
        </div>

        {/* 6. Deterministic Replay */}
        <div className="md:col-span-2 rounded-2xl border border-white/10 bg-[#0d0f16] p-6">
          <div className="space-y-2 mb-4">
            <div className="flex items-center gap-2 text-violet-300">
              <Repeat className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                06 · Deterministic Replay
              </span>
            </div>
            <h3 className="text-base font-medium text-[#f4f4f6]">
              Reproduce recorded task artifacts without new model inference calls.
            </h3>
          </div>

          <div className="space-y-2 font-mono text-[11px]">
            <div className="rounded-lg border border-white/8 bg-[#12141d] px-3 py-2 flex justify-between">
              <span className="text-[#8a8f9e]">Live Run</span>
              <span className="text-[#e4e6ed]">sha256: 9f4c...21a8</span>
            </div>
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 flex justify-between">
              <span className="text-emerald-300">Replay (0.0s LLM)</span>
              <span className="text-emerald-200">sha256: 9f4c...21a8</span>
            </div>
          </div>
        </div>

        {/* 7. Blind Model Evaluation */}
        <div className="md:col-span-2 rounded-2xl border border-white/10 bg-[#0d0f16] p-6">
          <div className="space-y-2 mb-4">
            <div className="flex items-center gap-2 text-violet-300">
              <Scale className="h-4 w-4" aria-hidden="true" />
              <span className="font-mono text-[11px] uppercase tracking-wider">
                07 · Blind Model Evaluation
              </span>
            </div>
            <h3 className="text-base font-medium text-[#f4f4f6]">
              Compare independent model attempts against the same validated task.
            </h3>
          </div>

          <button
            type="button"
            onClick={() => setEvalExpanded((p) => !p)}
            className="w-full flex items-center justify-between rounded-lg border border-white/10 bg-[#12141d] px-3 py-2 font-mono text-xs text-[#e4e6ed] cursor-pointer"
          >
            <span>Type B · task-001</span>
            {evalExpanded ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </button>

          {evalExpanded && (
            <div className="mt-2 space-y-1.5 font-mono text-[11px]">
              <div className="flex justify-between rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-emerald-200">
                <span>MiniMax M3.1 Flash</span>
                <span>resolved: true</span>
              </div>
              <div className="flex justify-between rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-rose-200">
                <span>Qwen3-30B-A3B</span>
                <span>resolved: false</span>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Post-Track 1 Extension note */}
      <div className="mt-6 rounded-xl border border-white/8 bg-[#0d0f16] px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <GitPullRequest className="h-4 w-4 text-violet-300 shrink-0" aria-hidden="true" />
          <p className="text-xs text-[#a1a6b5]">
            <span className="text-[#f4f4f6] font-medium">Post-Track 1 Extension — Issue-to-PR:</span>{' '}
            Uses the same sandbox and gate evidence pattern to turn bug reports into verified patches and authorized draft PRs.
          </p>
        </div>
        <span className="font-mono text-[11px] text-[#8a8f9e] shrink-0">
          Extension · /dashboard/issue-pr
        </span>
      </div>
    </section>
  );
}
