import * as React from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { getRun, getTask, type GateId, type RunResponse, type TaskResponse } from '../index';
import { Link } from '../router';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert';
import { Skeleton } from '@/components/ui/skeleton';
import {
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RotateCcw,
  ShieldCheck,
  ShieldAlert,
  FileCode,
  Lock,
  Layers,
} from 'lucide-react';

const GATE_NAMES: Record<GateId, string> = {
  G1: 'Baseline failure check',
  G2: 'Reference patch pass',
  G3: 'Determinism & flakiness',
  G4: 'Wrong solution rejection',
  G5: 'Corpus diversity & deduplication',
  G6: 'Spec-to-test alignment',
  G7: 'Second solution verification',
};

const ORDERED_GATES: GateId[] = ['G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7'];

export function TaskDetailPage({ runId, taskId }: { runId: string; taskId: string }) {
  const [data, setData] = React.useState<TaskResponse | null>(null);
  const [runData, setRunData] = React.useState<RunResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadKey, setReloadKey] = React.useState<number>(0);

  React.useEffect(() => {
    const controller = new AbortController();
    let ignore = false;

    Promise.all([
      getTask(runId, taskId, { signal: controller.signal }),
      getRun(runId, { signal: controller.signal }).catch(() => null),
    ])
      .then(([taskRes, runRes]) => {
        if (ignore) return;
        setData(taskRes);
        setRunData(runRes);
        setIsLoading(false);
      })
      .catch((err: unknown) => {
        if (ignore || (err instanceof Error && err.name === 'AbortError')) return;
        setError(err instanceof Error ? err.message : 'Failed to load task details');
        setIsLoading(false);
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [runId, taskId, reloadKey]);

  const handleRefresh = React.useCallback(() => {
    setIsLoading(true);
    setError(null);
    setReloadKey((prev) => prev + 1);
  }, []);

  const task = data?.task;
  const passport = data?.passport_verification;
  const spec = task?.spec;

  const passedGatesCount = task?.gate_results.filter((g) => g.verdict === 'pass').length ?? 0;
  const totalGatesCount = ORDERED_GATES.length;
  const recordedGateMap = React.useMemo(() => {
    const map = new Map<GateId, NonNullable<TaskResponse['task']>['gate_results'][number]>();
    for (const g of task?.gate_results ?? []) {
      map.set(g.gate, g);
    }
    return map;
  }, [task?.gate_results]);

  const runFailureReason =
    runData?.summary?.errors?.[0] ??
    runData?.job?.error ??
    null;

  const passportMissing = Boolean(
    passport && !passport.valid && passport.missing_paths.includes('passport.json')
  );

  return (
    <DashboardLayout
      breadcrumbs={[
        { label: 'Runs', href: '/dashboard/runs' },
        { label: runId, href: `/dashboard/runs/${encodeURIComponent(runId)}` },
        { label: taskId },
      ]}
    >
      <div className="flex flex-col gap-6 max-w-7xl mx-auto">
        {/* Error Alert */}
        {error && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Error loading task</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>{error}</span>
              <div className="flex items-center gap-3">
                <Link
                  href={`/dashboard/runs/${encodeURIComponent(runId)}`}
                  className="underline hover:text-foreground text-xs"
                >
                  Back to Run
                </Link>
                <button
                  onClick={handleRefresh}
                  className="inline-flex items-center gap-1.5 underline hover:text-foreground text-xs"
                >
                  <RotateCcw className="size-3" /> Retry
                </button>
              </div>
            </AlertDescription>
          </Alert>
        )}

        {/* Saved Run Failure Banner when generation stops */}
        {!error && runFailureReason && (task?.outcome !== 'accepted' || runData?.summary?.blocked) && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Generation Stopped</AlertTitle>
            <AlertDescription className="font-mono text-xs break-all">
              {runFailureReason}
            </AlertDescription>
          </Alert>
        )}

        {/* Task Title & Status Row */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/40 pb-5">
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="font-heading text-xl font-bold text-foreground">
                {isLoading ? <Skeleton className="h-7 w-64" /> : task?.idea?.title || spec?.title || taskId}
              </h1>

              {task && (
                <>
                  <Badge variant="outline" className="text-xs font-mono border-border/60">
                    Type {task.idea.task_type}
                  </Badge>

                  {task.outcome === 'accepted' ? (
                    <Badge variant="outline" className="text-xs border-success/40 text-success gap-1">
                      <CheckCircle2 className="size-3" /> Accepted
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-xs border-destructive/40 text-destructive gap-1">
                      <XCircle className="size-3" /> {task.outcome}
                    </Badge>
                  )}
                </>
              )}
            </div>

            <div className="flex items-center gap-2 text-xs font-mono text-muted-foreground">
              <span>Task ID: <strong className="text-foreground">{taskId}</strong></span>
              {task?.content_hash && (
                <>
                  <span>•</span>
                  <span>hash: <span className="text-secondary" title={task.content_hash}>{task.content_hash.slice(0, 16)}...</span></span>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Passport Verification Banner */}
        {passport && (
          <div
            className={`flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-md border ${
              passport.valid
                ? 'bg-success/10 border-success/30 text-foreground'
                : 'bg-destructive/10 border-destructive/30 text-foreground'
            }`}
          >
            <div className="flex items-center gap-3">
              {passport.valid ? (
                <ShieldCheck className="size-5 text-success shrink-0" />
              ) : (
                <ShieldAlert className="size-5 text-destructive shrink-0" />
              )}
              <div className="flex flex-col">
                <span className="font-heading text-sm font-semibold">
                  {passport.valid
                    ? 'Task Passport Verified'
                    : passportMissing
                    ? 'Task Passport Not Generated'
                    : 'Task Passport Mismatch'}
                </span>
                <span className="text-xs text-muted-foreground">
                  {passport.valid
                    ? 'All bundle artifacts, content hashes, and gate verdicts cryptographically verified.'
                    : passportMissing
                    ? 'No passport.json was recorded for this task (pipeline stopped or did not emit a Passport).'
                    : `Verification failed: ${passport.mismatches.join(', ') || 'missing required files'}`}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span className="font-mono text-xs text-muted-foreground">
                Status: <strong className={passport.valid ? 'text-success' : 'text-destructive'}>
                  {passport.valid ? 'VERIFIED' : passportMissing ? 'MISSING' : 'INVALID'}
                </strong>
              </span>
            </div>
          </div>
        )}

        {/* Redaction Notice */}
        <div className="flex items-center gap-2.5 px-4 py-2.5 rounded-md bg-muted/40 border border-border/40 text-xs text-muted-foreground">
          <Lock className="size-3.5 text-secondary shrink-0" />
          <span>
            Security Policy: Hidden grading tests, reference patches, and solver conversation journals are redacted in dashboard view.
          </span>
        </div>

        {/* Main Grid: Gate Results (Left) + Spec & Target (Right) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left Column: Gate Stepper (7 cols) */}
          <div className="lg:col-span-7 flex flex-col gap-4">
            <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
              <div className="flex items-center justify-between border-b border-border/20 pb-3">
                <div className="flex items-center gap-2">
                  <Layers className="size-4 text-secondary" />
                  <h2 className="font-heading text-base font-semibold text-foreground">
                    Gate Results (G1–G7)
                  </h2>
                </div>
                <span className="font-mono text-xs text-success tabular-nums">
                  {passedGatesCount} / {totalGatesCount} passed
                </span>
              </div>

              {isLoading ? (
                <div className="space-y-4">
                  {Array.from({ length: 4 }).map((_, i) => (
                    <Skeleton key={i} className="h-16 w-full" />
                  ))}
                </div>
              ) : !task ? (
                <div className="py-8 text-center text-sm text-muted-foreground">
                  Task details unavailable.
                </div>
              ) : (
                <ol className="divide-y divide-border/20 border border-border/40 rounded-md bg-muted/10 overflow-hidden">
                  {ORDERED_GATES.map((gateId) => {
                    const g = recordedGateMap.get(gateId);
                    const gateName = GATE_NAMES[gateId] || gateId;

                    if (!g) {
                      return (
                        <li key={gateId} className="p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3 bg-muted/5">
                          <div className="flex items-start gap-3">
                            <span className="flex items-center justify-center size-7 shrink-0 rounded-xs bg-muted/40 border border-border/40 font-mono text-xs font-bold text-muted-foreground">
                              {gateId}
                            </span>
                            <div className="flex flex-col gap-1">
                              <span className="font-heading text-sm font-semibold text-muted-foreground">
                                {gateName}
                              </span>
                              <span className="text-xs text-muted-foreground leading-relaxed">
                                Not reached (pipeline stopped before reaching this gate).
                              </span>
                            </div>
                          </div>
                          <div className="shrink-0 sm:self-center">
                            <Badge variant="outline" className="text-xs text-muted-foreground border-border/50">
                              Not reached
                            </Badge>
                          </div>
                        </li>
                      );
                    }

                    const isPass = g.verdict === 'pass';
                    const isFail = g.verdict === 'fail';

                    return (
                      <li key={gateId} className="p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3 hover:bg-muted/20 transition-colors">
                        <div className="flex items-start gap-3">
                          <span className="flex items-center justify-center size-7 shrink-0 rounded-xs bg-muted/50 border border-border/40 font-mono text-xs font-bold text-foreground">
                            {g.gate}
                          </span>
                          <div className="flex flex-col gap-1">
                            <span className="font-heading text-sm font-semibold text-foreground">
                              {gateName}
                            </span>
                            <span className="text-xs text-muted-foreground leading-relaxed">
                              {(() => {
                                if (g.gate === 'G4' && isPass) {
                                  const arena = (task?.arena_result ?? null) as { outcomes?: Record<string, string> } | null;
                                  const vals = arena?.outcomes ? Object.values(arena.outcomes) : [];
                                  const killed = vals.filter((v) => v === 'killed').length;
                                  if (vals.length > 0 && killed === 0) {
                                    return `No qualified wrong alternatives were killed (${vals.length} invalid/unresolved).`;
                                  }
                                }
                                return g.detail || 'No detailed evidence recorded.';
                              })()}
                            </span>
                            {g.reason_code && (
                              <div className="mt-1">
                                <span className="inline-flex font-mono text-[11px] text-destructive bg-destructive/10 px-2 py-0.5 rounded-xs border border-destructive/30">
                                  {g.reason_code}
                                </span>
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="shrink-0 sm:self-center">
                          {isPass ? (
                            <Badge variant="outline" className="text-xs border-success/40 text-success gap-1">
                              <CheckCircle2 className="size-3" /> Passed
                            </Badge>
                          ) : isFail ? (
                            <Badge variant="outline" className="text-xs border-destructive/40 text-destructive gap-1">
                              <XCircle className="size-3" /> Failed
                            </Badge>
                          ) : (
                            <Badge variant="outline" className="text-xs text-muted-foreground gap-1">
                              {g.verdict}
                            </Badge>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
            </Card>
          </div>

          {/* Right Column: Spec & Target Interface (5 cols) */}
          <div className="lg:col-span-5 flex flex-col gap-6">
            {/* Spec Card */}
            <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
              <div className="flex items-center justify-between border-b border-border/20 pb-3">
                <div className="flex items-center gap-2">
                  <FileCode className="size-4 text-secondary" />
                  <h2 className="font-heading text-base font-semibold text-foreground">
                    Frozen Specification
                  </h2>
                </div>
                {spec?.allowed_paths?.[0] && (
                  <span className="font-mono text-xs text-muted-foreground truncate max-w-45">
                    {spec.allowed_paths[0]}
                  </span>
                )}
              </div>

              {isLoading ? (
                <div className="space-y-3">
                  <Skeleton className="h-4 w-full" />
                  <Skeleton className="h-4 w-5/6" />
                  <Skeleton className="h-4 w-4/6" />
                </div>
              ) : spec ? (
                <div className="flex flex-col gap-4 text-xs">
                  {spec.description && (
                    <div className="text-muted-foreground leading-relaxed">
                      {spec.description}
                    </div>
                  )}

                  {spec.requirements && spec.requirements.length > 0 && (
                    <div className="flex flex-col gap-1.5">
                      <span className="font-heading font-semibold text-foreground">
                        Requirements:
                      </span>
                      <ul className="list-disc pl-4 space-y-1 text-muted-foreground">
                        {spec.requirements.map((req, i) => (
                          <li key={i}>{req.text || req.id}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {spec.edge_cases && spec.edge_cases.length > 0 && (
                    <div className="flex flex-col gap-1.5">
                      <span className="font-heading font-semibold text-foreground">
                        Edge Cases:
                      </span>
                      <ul className="list-disc pl-4 space-y-1 text-muted-foreground">
                        {spec.edge_cases.map((ec, i) => (
                          <li key={i}>{ec}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {spec.allowed_paths && spec.allowed_paths.length > 0 && (
                    <div className="flex flex-col gap-1.5">
                      <span className="font-heading font-semibold text-foreground">
                        Allowed Edit Paths:
                      </span>
                      <div className="flex flex-wrap gap-1">
                        {spec.allowed_paths.map((p, i) => (
                          <span
                            key={i}
                            className="font-mono text-[11px] bg-muted/40 border border-border/40 px-2 py-0.5 rounded-xs text-secondary"
                          >
                            {p}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-xs text-muted-foreground">
                  Specification was not generated (pipeline stopped before spec creation).
                </div>
              )}
            </Card>

            {/* Target Interface Card */}
            {spec?.interface && spec.interface.length > 0 && (
              <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-3">
                <h3 className="font-heading text-sm font-semibold text-foreground">
                  Target Interface Signatures
                </h3>
                <div className="space-y-2">
                  {spec.interface.map((iface, i) => (
                    <div
                      key={i}
                      className="p-3 bg-muted/30 border border-border/40 rounded-md flex flex-col gap-1 overflow-x-auto"
                    >
                      <div className="flex items-center justify-between text-xs font-mono text-muted-foreground">
                        <span>{iface.file}</span>
                        <strong className="text-secondary">{iface.name}</strong>
                      </div>
                      <pre className="font-mono text-xs text-foreground mt-1 whitespace-pre-wrap">
                        {iface.signature}
                      </pre>
                    </div>
                  ))}
                </div>
              </Card>
            )}
          </div>
        </div>

        {/* Recorded Arena, Model Evaluation, and Harbor Evidence Panels */}
        {task && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-stretch">
            {/* Arena Adversarial Outcomes */}
            <Card className="h-full bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
              <div className="flex items-center justify-between border-b border-border/20 pb-2.5">
                <h3 className="font-heading text-sm font-semibold text-foreground">
                  Arena Adversarial Outcomes
                </h3>
                <span className="font-mono text-[11px] text-muted-foreground">G4</span>
              </div>
              {(() => {
                const arena = (task.arena_result ?? null) as {
                  outcomes?: Record<string, string>;
                  repair_attempt?: number;
                } | null;
                const outcomes = arena?.outcomes ? Object.entries(arena.outcomes) : [];
                if (outcomes.length === 0) {
                  return (
                    <p className="text-xs text-muted-foreground">
                      No Arena alternative outcomes recorded for this task.
                    </p>
                  );
                }
                const counts = { killed: 0, survived: 0, invalid: 0, unresolved: 0 };
                for (const [, v] of outcomes) {
                  if (v === 'killed') counts.killed += 1;
                  else if (v === 'survived') counts.survived += 1;
                  else if (v === 'invalid') counts.invalid += 1;
                  else counts.unresolved += 1;
                }
                return (
                  <div className="flex flex-col gap-3 text-xs">
                    <div className="grid grid-cols-4 gap-1.5 font-mono text-[11px]">
                      <div className="rounded border border-border/40 bg-muted/30 p-2 text-center">
                        <div className="text-foreground font-semibold tabular-nums">{counts.killed}</div>
                        <div className="text-muted-foreground">killed</div>
                      </div>
                      <div className="rounded border border-border/40 bg-muted/30 p-2 text-center">
                        <div className="text-foreground font-semibold tabular-nums">{counts.survived}</div>
                        <div className="text-muted-foreground">survived</div>
                      </div>
                      <div className="rounded border border-border/40 bg-muted/30 p-2 text-center">
                        <div className="text-foreground font-semibold tabular-nums">{counts.invalid}</div>
                        <div className="text-muted-foreground">invalid</div>
                      </div>
                      <div className="rounded border border-border/40 bg-muted/30 p-2 text-center">
                        <div className="text-foreground font-semibold tabular-nums">{counts.unresolved}</div>
                        <div className="text-muted-foreground">unresolved</div>
                      </div>
                    </div>
                    {counts.killed === 0 && (
                      <p className="text-[11px] text-muted-foreground">
                        Zero qualified alternatives were killed ({counts.invalid} invalid, {counts.unresolved} unresolved).
                      </p>
                    )}
                    <ul className="space-y-1.5">
                      {outcomes.map(([hash, status]) => (
                        <li
                          key={hash}
                          className="flex items-center justify-between font-mono text-[11px] bg-muted/20 border border-border/30 rounded px-2.5 py-1.5"
                        >
                          <span className="text-muted-foreground truncate max-w-[160px]" title={hash}>
                            {hash}
                          </span>
                          <Badge
                            variant="outline"
                            className={`text-[10px] font-mono ${
                              status === 'killed'
                                ? 'border-success/40 text-success'
                                : status === 'survived'
                                ? 'border-destructive/40 text-destructive'
                                : 'border-border/60 text-muted-foreground'
                            }`}
                          >
                            {status}
                          </Badge>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })()}
            </Card>

            {/* WEAK / STRONG Model Evaluations */}
            <Card className="h-full bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
              <div className="flex items-center justify-between border-b border-border/20 pb-2.5">
                <h3 className="font-heading text-sm font-semibold text-foreground">
                  WEAK / STRONG Evaluations
                </h3>
                <span className="font-mono text-[11px] text-muted-foreground">
                  {task.eval_results?.length ?? 0} runs
                </span>
              </div>
              {task.eval_results && task.eval_results.length > 0 ? (
                <div className="space-y-2">
                  {task.eval_results.map((ev, idx) => {
                    const role = String(ev.role ?? `EVAL_${idx + 1}`);
                    const model = String(ev.model ?? 'unknown');
                    const resolved = Boolean(ev.resolved);
                    const tokens = typeof ev.tokens === 'number' ? ev.tokens : null;
                    const timeS = typeof ev.time_s === 'number' ? ev.time_s : null;
                    return (
                      <div
                        key={`${role}-${idx}`}
                        className="p-2.5 rounded border border-border/40 bg-muted/20 flex flex-col gap-1 text-xs"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-semibold text-foreground">{role}</span>
                          <Badge
                            variant="outline"
                            className={`text-[10px] font-mono ${
                              resolved
                                ? 'border-success/40 text-success'
                                : 'border-destructive/40 text-destructive'
                            }`}
                          >
                            {resolved ? 'resolved' : 'unresolved'}
                          </Badge>
                        </div>
                        <div className="font-mono text-[11px] text-muted-foreground truncate" title={model}>
                          {model}
                        </div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {tokens !== null ? `${tokens.toLocaleString()} tok` : '—'}
                          {timeS !== null ? ` · ${timeS.toFixed(1)}s` : ''}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">
                  No WEAK / STRONG model evaluations recorded for this task.
                </p>
              )}
            </Card>

            {/* Harbor 0.25.x Qualification Evidence */}
            <Card className="h-full bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
              <div className="flex items-center justify-between border-b border-border/20 pb-2.5">
                <h3 className="font-heading text-sm font-semibold text-foreground">
                  Harbor Qualification Evidence
                </h3>
                <span className="font-mono text-[11px] text-muted-foreground">0.25.x</span>
              </div>
              {data?.harbor_evidence ? (
                <div className="flex flex-col gap-2.5 text-xs font-mono">
                  <div className="flex flex-col gap-1 p-2.5 rounded border border-border/40 bg-muted/20">
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">NOP Reward</span>
                      <span className="text-foreground">
                        {String(data.harbor_evidence.nop_reward)} (err={String(data.harbor_evidence.nop_exceptions ?? 0)})
                      </span>
                    </div>
                    {data.harbor_evidence.nop_feature_total !== undefined && (
                      <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                        <span>Feature tests: {String(data.harbor_evidence.nop_feature_passed)}/{String(data.harbor_evidence.nop_feature_total)}</span>
                        <span>Reg failures: {String(data.harbor_evidence.nop_regression_failed ?? 0)}</span>
                      </div>
                    )}
                  </div>
                  <div className="flex flex-col gap-1 p-2.5 rounded border border-border/40 bg-muted/20">
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">Oracle Reward</span>
                      <span className="text-success">
                        {String(data.harbor_evidence.oracle_reward)} (err={String(data.harbor_evidence.oracle_exceptions ?? 0)})
                      </span>
                    </div>
                    {data.harbor_evidence.oracle_feature_total !== undefined && (
                      <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                        <span>Feature tests: {String(data.harbor_evidence.oracle_feature_passed)}/{String(data.harbor_evidence.oracle_feature_total)}</span>
                        <span>Reg failures: {String(data.harbor_evidence.oracle_regression_failed ?? 0)}</span>
                      </div>
                    )}
                  </div>
                  {Boolean(data.harbor_evidence.nop_raw_check) && (
                    <div className="text-[11px] text-muted-foreground">
                      NOP check: <span className="text-foreground">{String(data.harbor_evidence.nop_raw_check)}</span>
                    </div>
                  )}
                  {Boolean(data.harbor_evidence.oracle_raw_check) && (
                    <div className="text-[11px] text-muted-foreground">
                      Oracle check: <span className="text-foreground">{String(data.harbor_evidence.oracle_raw_check)}</span>
                    </div>
                  )}
                  {Boolean(data.harbor_evidence.package_sha256) && (
                    <div className="text-[11px] text-muted-foreground truncate" title={String(data.harbor_evidence.package_sha256)}>
                      pkg sha256: <span className="text-secondary">{String(data.harbor_evidence.package_sha256).slice(0, 16)}...</span>
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">
                  No Harbor qualification evidence recorded for this task.
                </p>
              )}
            </Card>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
