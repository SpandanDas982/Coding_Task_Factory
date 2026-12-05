import * as React from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { getRun, listTasks, type RunResponse, type TaskRow } from '../index';
import { Link } from '../router';
import { useRouter } from '../router-utils';
import { Card } from '@/components/ui/card';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert';
import { Skeleton } from '@/components/ui/skeleton';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RotateCcw,
  Zap,
  Layers,
  ArrowLeftRight,
  Network,
  Search,
  ExternalLink,
  GitBranch,
  Coins,
} from 'lucide-react';

export function RunDetailPage({ runId }: { runId: string }) {
  const { navigate } = useRouter();
  const [runData, setRunData] = React.useState<RunResponse | null>(null);
  const [tasks, setTasks] = React.useState<TaskRow[]>([]);
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadKey, setReloadKey] = React.useState<number>(0);

  // Filters
  const [typeFilter, setTypeFilter] = React.useState<string>('all');
  const [statusFilter, setStatusFilter] = React.useState<string>('all');
  const [searchQuery, setSearchQuery] = React.useState<string>('');

  React.useEffect(() => {
    const controller = new AbortController();
    let ignore = false;

    Promise.all([
      getRun(runId, { signal: controller.signal }),
      listTasks(runId, { signal: controller.signal }),
    ])
      .then(([runRes, tasksRes]) => {
        if (ignore) return;
        setRunData(runRes);
        setTasks(tasksRes.tasks);
        setIsLoading(false);
      })
      .catch((err: unknown) => {
        if (ignore || (err instanceof Error && err.name === 'AbortError')) return;
        setError(err instanceof Error ? err.message : 'Failed to load run details');
        setIsLoading(false);
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [runId, reloadKey]);

  const handleRefresh = React.useCallback(() => {
    setIsLoading(true);
    setError(null);
    setReloadKey((prev) => prev + 1);
  }, []);

  const jobStatus = runData?.job?.status ?? null;
  const [pollError, setPollError] = React.useState<string | null>(null);
  const [liveNowMs, setLiveNowMs] = React.useState<number>(() => Date.now());
  const inFlightRef = React.useRef<boolean>(false);

  React.useEffect(() => {
    if (jobStatus !== 'queued' && jobStatus !== 'running') return undefined;
    const tick = window.setInterval(() => setLiveNowMs(Date.now()), 1000);
    return () => window.clearInterval(tick);
  }, [jobStatus]);

  React.useEffect(() => {
    if (jobStatus !== 'queued' && jobStatus !== 'running') return undefined;
    let cancelled = false;
    let activeController: AbortController | null = null;

    const timer = window.setInterval(() => {
      if (inFlightRef.current || cancelled) return;
      inFlightRef.current = true;
      const controller = new AbortController();
      activeController = controller;

      Promise.all([
        getRun(runId, { signal: controller.signal }),
        listTasks(runId, { signal: controller.signal }),
      ])
        .then(([runRes, tasksRes]) => {
          if (cancelled || runRes.summary.run_id !== runId) return;
          setRunData(runRes);
          setTasks(tasksRes.tasks);
          setPollError(null);
        })
        .catch((err: unknown) => {
          if (cancelled || (err instanceof Error && err.name === 'AbortError')) return;
          setPollError(err instanceof Error ? err.message : 'Temporary polling error');
        })
        .finally(() => {
          inFlightRef.current = false;
        });
    }, 2500);

    return () => {
      cancelled = true;
      inFlightRef.current = false;
      activeController?.abort();
      window.clearInterval(timer);
    };
  }, [runId, jobStatus]);

  const isTelemetryStalled = React.useMemo(() => {
    if (jobStatus !== 'running' || !runData?.job?.heartbeat_at) return false;
    const hbMs = Date.parse(runData.job.heartbeat_at);
    if (Number.isNaN(hbMs)) return false;
    return liveNowMs - hbMs > 30_000;
  }, [jobStatus, runData?.job?.heartbeat_at, liveNowMs]);

  const displayElapsedS = React.useMemo(() => {
    const job = runData?.job;
    if (!job) return null;
    if ((job.status === 'queued' || job.status === 'running') && job.started_at) {
      const startMs = Date.parse(job.started_at);
      if (!Number.isNaN(startMs)) {
        return Math.max(job.elapsed_s ?? 0, (liveNowMs - startMs) / 1000);
      }
    }
    return job.elapsed_s ?? null;
  }, [runData?.job, liveNowMs]);

  const filteredTasks = React.useMemo(() => {
    return tasks.filter((t) => {
      if (typeFilter !== 'all' && t.task_type !== typeFilter) return false;
      if (statusFilter !== 'all' && t.outcome !== statusFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesId = t.task_id.toLowerCase().includes(q);
        const matchesTitle = t.title.toLowerCase().includes(q);
        const matchesFile = t.target_files.some((f) => f.toLowerCase().includes(q));
        if (!matchesId && !matchesTitle && !matchesFile) return false;
      }
      return true;
    });
  }, [tasks, typeFilter, statusFilter, searchQuery]);

  const summary = runData?.summary;
  const manifest = runData?.manifest;
  const job = runData?.job;
  const isJobActive = job?.status === 'queued' || job?.status === 'running';
  const proposed = isJobActive ? (job?.proposed ?? summary?.proposed ?? 0) : (summary?.proposed ?? job?.proposed ?? 0);
  const accepted = isJobActive ? (job?.accepted ?? summary?.accepted ?? 0) : (summary?.accepted ?? job?.accepted ?? 0);
  const rejected = isJobActive ? (job?.rejected ?? summary?.rejected ?? 0) : (summary?.rejected ?? job?.rejected ?? 0);
  const errored = isJobActive ? (job?.errored ?? summary?.errored ?? 0) : (summary?.errored ?? job?.errored ?? 0);
  const tokensUsed = isJobActive ? (job?.tokens_used ?? summary?.tokens_used ?? 0) : (summary?.tokens_used ?? job?.tokens_used ?? 0);
  const sandboxOpsUsed = isJobActive ? (job?.sandbox_ops ?? summary?.sandbox_ops_used ?? 0) : (summary?.sandbox_ops_used ?? job?.sandbox_ops ?? 0);
  const acceptanceRate = proposed > 0 ? ((accepted / proposed) * 100).toFixed(1) : '0.0';
  const mode = manifest?.mode ?? (runId.includes('replay') ? 'replay' : 'live');
  const failureReason = summary?.errors?.[0] ?? job?.error ?? null;

  return (
    <DashboardLayout
      breadcrumbs={[
        { label: 'Runs', href: '/dashboard/runs' },
        { label: runId },
      ]}
      headerActions={
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => navigate(`/dashboard/runs/${encodeURIComponent(runId)}/diversity`)}
            className="text-xs gap-1.5 border-border/40"
          >
            <Network className="size-3.5" /> Diversity
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => navigate(`/dashboard/compare?runA=${encodeURIComponent(runId)}`)}
            className="text-xs gap-1.5 border-border/40"
          >
            <ArrowLeftRight className="size-3.5" /> Compare
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-6 max-w-7xl mx-auto">
        {/* Error Alert */}
        {error && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Error loading run</AlertTitle>
            <AlertDescription className="flex items-center justify-between">
              <span>{error}</span>
              <button
                onClick={handleRefresh}
                className="inline-flex items-center gap-1.5 underline hover:text-foreground text-xs"
              >
                <RotateCcw className="size-3" /> Retry
              </button>
            </AlertDescription>
          </Alert>
        )}

        {/* Monospace Subheader Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-muted/40 border border-border/40 px-4 py-3">
          <div className="flex flex-wrap items-center gap-3 text-xs font-mono text-muted-foreground">
            <span className="flex items-center gap-1.5 text-foreground">
              <GitBranch className="size-3.5 text-secondary" />
              <span>repo SHA:</span>
              <span className="text-secondary font-semibold">
                {manifest?.repo_sha ? manifest.repo_sha.slice(0, 10) : 'unknown'}
              </span>
            </span>
            <span className="text-muted-foreground/40">•</span>
            <span>provider: {manifest?.provider_identity || 'standard'}</span>
            <span className="text-muted-foreground/40">•</span>
            <span>runtime: {manifest?.runtime_identity || 'isolated-sandbox'}</span>
          </div>

          <div className="flex items-center gap-2">
            {job?.status === 'queued' && (
              <Badge variant="outline" className="text-xs font-mono border-warning/40 text-warning">
                queued
              </Badge>
            )}
            {job?.status === 'running' && (
              <Badge variant="outline" className="text-xs font-mono border-secondary/40 text-secondary">
                running
              </Badge>
            )}
            {job?.status === 'completed' && (
              <Badge
                variant="outline"
                className={`text-xs font-mono ${
                  accepted > 0
                    ? 'border-success/40 text-success'
                    : proposed === 0
                    ? 'border-muted-foreground/40 text-muted-foreground'
                    : 'border-warning/40 text-warning'
                }`}
              >
                {accepted > 0
                  ? 'completed'
                  : proposed === 0
                  ? 'completed (0 proposals)'
                  : 'completed (0 accepted)'}
              </Badge>
            )}
            {job?.status === 'failed' && (
              <Badge variant="destructive" className="text-xs font-mono gap-1">
                <AlertTriangle className="size-3" /> failed
              </Badge>
            )}
            {mode === 'replay' ? (
              <Badge variant="outline" className="text-xs font-mono border-secondary/40 text-secondary gap-1">
                <RotateCcw className="size-3" /> replay run
              </Badge>
            ) : (
              <Badge variant="outline" className="text-xs font-mono border-success/40 text-success gap-1">
                <Zap className="size-3" /> live generation
              </Badge>
            )}
            {summary?.blocked && (
              <Badge variant="destructive" className="text-xs font-mono gap-1">
                <AlertTriangle className="size-3" /> blocked
              </Badge>
            )}
          </div>
        </div>

        {/* Run Failure Banner */}
        {!error && failureReason && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Generation Stopped</AlertTitle>
            <AlertDescription className="font-mono text-xs break-all">
              {failureReason}
            </AlertDescription>
          </Alert>
        )}

        {/* 4 Stat Cards */}
        <section aria-label="Run summary metrics" className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <Card className="bg-card border border-border/40 p-4 rounded-md">
            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Proposed</div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                {isLoading ? <Skeleton className="h-8 w-12" /> : proposed}
              </span>
              <span className="text-xs text-muted-foreground flex items-center gap-1">
                <Layers className="size-3.5 text-secondary" /> Total
              </span>
            </div>
          </Card>

          <Card className="bg-card border border-border/40 p-4 rounded-md">
            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Accepted</div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-heading text-2xl font-bold tabular-nums text-success">
                {isLoading ? <Skeleton className="h-8 w-12" /> : accepted}
              </span>
              <span className="text-xs text-success font-mono tabular-nums flex items-center gap-1">
                <CheckCircle2 className="size-3.5" /> {acceptanceRate}%
              </span>
            </div>
          </Card>

          <Card className="bg-card border border-border/40 p-4 rounded-md">
            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Rejected / Errored</div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-heading text-2xl font-bold tabular-nums text-destructive">
                {isLoading ? <Skeleton className="h-8 w-12" /> : `${rejected} / ${errored}`}
              </span>
              <span className="text-xs text-muted-foreground font-mono tabular-nums flex items-center gap-1">
                <XCircle className="size-3.5 text-destructive" /> {proposed > 0 ? ((rejected / proposed) * 100).toFixed(1) : 0}%
              </span>
            </div>
          </Card>

          <Card className="bg-card border border-border/40 p-4 rounded-md">
            <div className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Tokens Used</div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                {isLoading ? <Skeleton className="h-8 w-16" /> : tokensUsed.toLocaleString()}
              </span>
              <span className="text-xs text-muted-foreground flex items-center gap-1">
                <Coins className="size-3.5 text-muted-foreground" />
                {sandboxOpsUsed ? `${sandboxOpsUsed} ops` : ''}
              </span>
            </div>
          </Card>
        </section>

        {/* Tasks Section */}
        <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-4 border-b border-border/20 pb-4">
            <div className="flex items-baseline gap-2.5">
              <h2 className="font-heading text-base font-semibold text-foreground">Generated Tasks</h2>
              <span className="font-mono text-xs text-muted-foreground tabular-nums">
                {filteredTasks.length} of {tasks.length} tasks
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {/* Filter Type */}
              <Select value={typeFilter} onValueChange={(v) => v !== null && setTypeFilter(v)}>
                <SelectTrigger size="sm" aria-label="Filter task type" className="min-w-[140px] text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Types</SelectItem>
                  <SelectItem value="A">Type A (Restore)</SelectItem>
                  <SelectItem value="B">Type B (Feature)</SelectItem>
                </SelectContent>
              </Select>

              {/* Filter Status */}
              <Select value={statusFilter} onValueChange={(v) => v !== null && setStatusFilter(v)}>
                <SelectTrigger size="sm" aria-label="Filter task outcome" className="min-w-[130px] text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Statuses</SelectItem>
                  <SelectItem value="accepted">Accepted</SelectItem>
                  <SelectItem value="rejected">Rejected</SelectItem>
                  <SelectItem value="errored">Errored</SelectItem>
                </SelectContent>
              </Select>

              {/* Search */}
              <div className="relative">
                <Search className="size-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <Input
                  type="search"
                  placeholder="Search task or file..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="pl-8 h-8 w-44 sm:w-56 text-xs bg-muted/40 border-border/40"
                />
              </div>
            </div>
          </div>

        {/* Execution Telemetry & History */}
        {runData?.job && (
          <Card className="p-4 border-border/50 bg-card/80 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge
                  variant={
                    jobStatus === 'failed' || jobStatus === 'blocked'
                      ? 'destructive'
                      : 'secondary'
                  }
                  className="font-mono text-[11px] uppercase"
                >
                  {isTelemetryStalled
                    ? 'stalled'
                    : jobStatus === 'completed' && proposed === 0
                      ? 'completed (0 proposed)'
                      : jobStatus}
                </Badge>
                {runData.job.stage && (
                  <span className="font-mono text-xs text-foreground">
                    Stage: {runData.job.stage}
                  </span>
                )}
                {runData.job.current_operation && (
                  <span className="font-mono text-xs text-muted-foreground">
                    — {runData.job.current_operation}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-4 font-mono text-xs text-muted-foreground tabular-nums">
                {typeof displayElapsedS === 'number' && (
                  <span>Elapsed: {displayElapsedS.toFixed(1)}s</span>
                )}
                {(runData.job.total_tasks ?? 0) > 0 && (
                  <span>
                    Task: {runData.job.current_task_index ?? 0}/{runData.job.total_tasks}
                  </span>
                )}
                {runData.job.model_role && <span>Role: {runData.job.model_role}</span>}
                <span>Tokens: {(runData.job.tokens_used ?? 0).toLocaleString()}</span>
                <span>Sandbox ops: {runData.job.sandbox_ops ?? 0}</span>
                {runData.job.current_gate && <span>Gate: {runData.job.current_gate}</span>}
                {runData.job.arena_status && <span>Arena: {runData.job.arena_status}</span>}
                {(runData.job.retry_attempt ?? 0) > 0 && (
                  <span>Retry: {runData.job.retry_attempt}</span>
                )}
              </div>
            </div>

            {(runData.job.completed_stages?.length || runData.job.last_activity_at) && (
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-muted-foreground">
                {runData.job.completed_stages && runData.job.completed_stages.length > 0 && (
                  <span>Completed: {runData.job.completed_stages.join(' → ')}</span>
                )}
                {runData.job.last_activity_at && (
                  <span>
                    Last activity: {new Date(runData.job.last_activity_at).toLocaleTimeString()}
                  </span>
                )}
              </div>
            )}

            {pollError && (
              <div className="rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 font-mono text-[11px] text-amber-300">
                Telemetry poll warning (keeping last known state): {pollError}
              </div>
            )}

            {runData.job.error && (
              <div className="rounded border border-destructive/30 bg-destructive/10 px-2.5 py-1.5 font-mono text-[11px] text-destructive">
                Terminal error: {runData.job.error}
              </div>
            )}

            {runData.job.events && runData.job.events.length > 0 && (
              <div className="rounded-md border border-border/40 bg-muted/30 p-2.5 font-mono text-[11px] text-muted-foreground space-y-1 max-h-32 overflow-y-auto">
                {runData.job.events.slice(-8).map((ev, i) => (
                  <div key={i} className="truncate">
                    <span className="text-secondary mr-1.5">&gt;</span>
                    {ev}
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}

        {/* Tasks Table */}
          <div className="w-full overflow-x-auto">
            <Table>
              <TableHeader className="bg-muted/30 border-b border-border/40">
                <TableRow>
                  <TableHead className="font-label text-xs text-muted-foreground">Task ID</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Type</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Target File &amp; Symbol</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Status</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Gates (G1–G7)</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody className="divide-y divide-border/20">
                {isLoading ? (
                  Array.from({ length: 3 }).map((_, i) => (
                    <TableRow key={i}>
                      <TableCell><Skeleton className="h-4 w-24" /></TableCell>
                      <TableCell><Skeleton className="h-5 w-16" /></TableCell>
                      <TableCell><Skeleton className="h-4 w-48" /></TableCell>
                      <TableCell><Skeleton className="h-5 w-20" /></TableCell>
                      <TableCell><Skeleton className="h-5 w-40" /></TableCell>
                      <TableCell className="text-right"><Skeleton className="h-4 w-12 ml-auto" /></TableCell>
                    </TableRow>
                  ))
                ) : filteredTasks.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="text-center py-10 text-muted-foreground text-sm">
                      {tasks.length === 0
                        ? jobStatus === 'queued' || jobStatus === 'running'
                          ? 'Pipeline is currently running — tasks will appear here as they are generated and validated.'
                          : proposed === 0 && !isLoading
                            ? '0 tasks proposed (no proposals emitted; distinct from rejected tasks)'
                            : 'No tasks recorded for this run'
                        : 'No tasks match the active filters'}
                    </TableCell>
                  </TableRow>
                ) : (
                  filteredTasks.map((t) => {
                    const isAccepted = t.outcome === 'accepted';
                    const gateKeys: Array<'G1' | 'G2' | 'G3' | 'G4' | 'G5' | 'G6' | 'G7'> = [
                      'G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7'
                    ];

                    return (
                      <TableRow key={t.task_id} className="hover:bg-muted/30 transition-colors group">
                        <TableCell className="font-mono text-xs font-semibold text-secondary">
                          <Link
                            href={`/dashboard/runs/${encodeURIComponent(runId)}/tasks/${encodeURIComponent(t.task_id)}`}
                            className="hover:underline flex items-center gap-1"
                          >
                            <span>{t.task_id}</span>
                          </Link>
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline" className="text-[11px] font-mono border-border/60">
                            Type {t.task_type}
                          </Badge>
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          <div className="flex flex-col gap-0.5">
                            <span className="text-foreground truncate max-w-md">
                              {t.title || t.target_files[0] || 'Unknown task'}
                            </span>
                            {t.target_symbols.length > 0 && (
                              <span className="text-muted-foreground text-[11px]">
                                {t.target_symbols.join(', ')}
                              </span>
                            )}
                          </div>
                        </TableCell>
                        <TableCell>
                          {isAccepted ? (
                            <Badge variant="outline" className="text-[11px] border-success/40 text-success gap-1">
                              <CheckCircle2 className="size-3" /> Accepted
                            </Badge>
                          ) : t.outcome === 'rejected' ? (
                            <Badge variant="outline" className="text-[11px] border-destructive/40 text-destructive gap-1">
                              <XCircle className="size-3" /> Rejected
                            </Badge>
                          ) : (
                            <Badge variant="outline" className="text-[11px] border-warning/40 text-warning gap-1">
                              <AlertTriangle className="size-3" /> {t.outcome}
                            </Badge>
                          )}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-1">
                            {gateKeys.map((g) => {
                              const verdict = t.gate_verdicts[g];
                              const isPass = verdict === 'pass';
                              const isFail = verdict === 'fail';
                              return (
                                <span
                                  key={g}
                                  title={`${g}: ${verdict ?? 'unrun'}`}
                                  className={`inline-flex items-center justify-center size-5 text-[10px] font-mono rounded-xs border ${
                                    isPass
                                      ? 'bg-success/15 border-success/30 text-success'
                                      : isFail
                                      ? 'bg-destructive/15 border-destructive/30 text-destructive'
                                      : 'bg-muted/40 border-border/40 text-muted-foreground'
                                  }`}
                                >
                                  {g}
                                </span>
                              );
                            })}
                          </div>
                        </TableCell>
                        <TableCell className="text-right">
                          <Link
                            href={`/dashboard/runs/${encodeURIComponent(runId)}/tasks/${encodeURIComponent(t.task_id)}`}
                            className="inline-flex items-center gap-1 text-xs text-secondary hover:underline font-medium"
                          >
                            Inspect <ExternalLink className="size-3" />
                          </Link>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </div>
        </Card>
      </div>
    </DashboardLayout>
  );
}
