import * as React from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { createRun, getHarborTasks, type RunResponse, type TaskType } from '../index';
import { isLocalDemoMode } from '../auth';
import { useTaskFactoryStore } from '../store';
import { Link } from '../router';
import { useRouter } from '../router-utils';
import { Card } from '@/components/ui/card';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert';
import { Skeleton } from '@/components/ui/skeleton';
import {
  PlayCircle,
  Search,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  Zap,
  Layers,
  ChevronRight,
  Plus,
} from 'lucide-react';
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from '@/components/ui/select';

function isHarborTaskQualified(ht: Record<string, unknown>): boolean {
  return (
    ht.nop_reward === 0 &&
    ht.oracle_reward === 1 &&
    ht.nop_exceptions === 0 &&
    ht.oracle_exceptions === 0 &&
    ht.nop_regression_failed === 0 &&
    ht.oracle_regression_failed === 0 &&
    typeof ht.nop_feature_total === 'number' &&
    ht.nop_feature_total > 0 &&
    ht.nop_feature_passed === 0 &&
    typeof ht.oracle_feature_total === 'number' &&
    ht.oracle_feature_total > 0 &&
    ht.oracle_feature_passed === ht.oracle_feature_total
  );
}

interface RunItem {
  id: string;
  data: RunResponse | null;
  loading: boolean;
  error?: string;
}

export function RunsPage() {
  const { navigate } = useRouter();
  const demoMode = isLocalDemoMode();
  const [runs, setRuns] = React.useState<RunItem[]>([]);
  const [harborTasks, setHarborTasks] = React.useState<Array<Record<string, unknown>>>([]);
  const [searchQuery, setSearchQuery] = React.useState<string>('');
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const [globalError, setGlobalError] = React.useState<string | null>(null);
  const [reloadKey, setReloadKey] = React.useState<number>(0);

  // New Run form state
  const [showNewRun, setShowNewRun] = React.useState<boolean>(false);
  const [repoUrl, setRepoUrl] = React.useState<string>('https://github.com/pallets/itsdangerous.git');
  const [repoSha, setRepoSha] = React.useState<string>('096c8d42545d3b68ea21a4f890fb2b2d8979c0bd');
  const [taskType, setTaskType] = React.useState<TaskType>('B');
  const [taskCount, setTaskCount] = React.useState<number>(1);
  const [runToken, setRunToken] = React.useState<string>('');
  const [submitError, setSubmitError] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState<boolean>(false);
  const idempotencyKeyRef = React.useRef<string>('');

  const openNewRunForm = React.useCallback(() => {
    idempotencyKeyRef.current =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `run-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    setSubmitError(null);
    setShowNewRun((prev) => !prev);
  }, []);

  const handleCreateRun = React.useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      if (isSubmitting) return;
      setSubmitError(null);
      setIsSubmitting(true);
      try {
        const token = runToken.trim();
        const res = await createRun(
          {
            repo_url: repoUrl.trim(),
            repo_sha: repoSha.trim(),
            task_type: taskType,
            tasks: Math.min(5, Math.max(1, Number(taskCount) || 1)),
            idempotency_key: idempotencyKeyRef.current || undefined,
          },
          token ? { headers: { Authorization: `Bearer ${token}` } } : undefined
        );
        setShowNewRun(false);
        clearCache();
        navigate(`/dashboard/runs/${encodeURIComponent(res.run_id)}`);
      } catch (err: unknown) {
        setSubmitError(err instanceof Error ? err.message : 'Failed to start run');
      } finally {
        setIsSubmitting(false);
      }
    },
    [isSubmitting, navigate, repoSha, repoUrl, runToken, taskCount, taskType]
  );

  const fetchRuns = useTaskFactoryStore((s) => s.fetchRuns);
  const fetchRunSummary = useTaskFactoryStore((s) => s.fetchRunSummary);
  const clearCache = useTaskFactoryStore((s) => s.clearCache);

  React.useEffect(() => {
    let ignore = false;
    const force = reloadKey > 0;

    getHarborTasks()
      .then((res) => {
        if (!ignore) setHarborTasks(res.tasks ?? []);
      })
      .catch(() => {
        if (!ignore) setHarborTasks([]);
      });

    fetchRuns(force)
      .then((runIds) => {
        if (ignore) return;
        const runList: RunItem[] = runIds.map((id) => ({
          id,
          data: useTaskFactoryStore.getState().runSummaries[id] ?? null,
          loading: !useTaskFactoryStore.getState().runSummaries[id],
        }));
        setRuns(runList);
        setIsLoading(false);

        Promise.all(
          runList.map(async (item) => {
            try {
              const detail = await fetchRunSummary(item.id, force);
              if (ignore) return;
              setRuns((prev) =>
                prev.map((r) => (r.id === item.id ? { ...r, data: detail, loading: false } : r))
              );
            } catch (err: unknown) {
              if (ignore) return;
              const message = err instanceof Error ? err.message : 'Failed to load details';
              setRuns((prev) =>
                prev.map((r) => (r.id === item.id ? { ...r, error: message, loading: false } : r))
              );
            }
          })
        );
      })
      .catch((err: unknown) => {
        if (ignore) return;
        setGlobalError(err instanceof Error ? err.message : 'Failed to load runs');
        setIsLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [reloadKey]);

  const handleRefresh = React.useCallback(() => {
    setIsLoading(true);
    setGlobalError(null);
    setReloadKey((prev) => prev + 1);
  }, []);

  const filteredRuns = React.useMemo(() => {
    if (!searchQuery.trim()) return runs;
    const q = searchQuery.toLowerCase();
    return runs.filter((r) => {
      if (r.id.toLowerCase().includes(q)) return true;
      if (r.data?.manifest?.repo_sha?.toLowerCase().includes(q)) return true;
      if (r.data?.manifest?.mode?.toLowerCase().includes(q)) return true;
      return false;
    });
  }, [runs, searchQuery]);

  // Aggregate metrics
  const totalRuns = runs.length;
  const completedRuns = runs.filter((r) => r.data && !r.data.summary.blocked).length;
  const blockedRuns = runs.filter((r) => r.data?.summary.blocked).length;

  return (
    <DashboardLayout
      title="Runs"
      headerActions={
        <Button
          size="sm"
          onClick={openNewRunForm}
          disabled={demoMode}
          title={demoMode ? 'Disabled in read-only demo mode' : 'Start a new generation run'}
          className="text-xs gap-1.5"
        >
          <Plus className="size-3.5" /> New Run
        </Button>
      }
    >
      <div className="flex flex-col gap-6 max-w-7xl mx-auto">
        {showNewRun && (
          <Card className="bg-card border border-border/60 p-5 rounded-md">
            <form onSubmit={handleCreateRun} className="flex flex-col gap-4">
              <div className="flex items-center justify-between border-b border-border/20 pb-3">
                <div>
                  <h2 className="font-heading text-base font-semibold text-foreground">
                    Start New Generation Run
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Public GitHub repository and full 40-character commit SHA. Sandbox, budgets, and credentials remain server-controlled.
                  </p>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowNewRun(false)}
                  className="text-xs"
                >
                  Cancel
                </Button>
              </div>

              {submitError && (
                <Alert variant="destructive">
                  <AlertTriangle className="size-4" />
                  <AlertTitle>Run submission rejected</AlertTitle>
                  <AlertDescription className="text-xs">{submitError}</AlertDescription>
                </Alert>
              )}

              <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
                <div className="md:col-span-5 flex flex-col gap-1.5">
                  <label htmlFor="new-run-repo-url" className="text-xs font-medium text-foreground">
                    Public GitHub Repository URL
                  </label>
                  <Input
                    id="new-run-repo-url"
                    type="url"
                    required
                    value={repoUrl}
                    onChange={(e) => setRepoUrl(e.target.value)}
                    placeholder="https://github.com/owner/repo.git"
                    className="bg-muted/30 border-border/40 text-xs font-mono"
                  />
                </div>

                <div className="md:col-span-4 flex flex-col gap-1.5">
                  <label htmlFor="new-run-repo-sha" className="text-xs font-medium text-foreground">
                    Commit SHA (40 hex)
                  </label>
                  <Input
                    id="new-run-repo-sha"
                    type="text"
                    required
                    pattern="[0-9a-fA-F]{40}"
                    value={repoSha}
                    onChange={(e) => setRepoSha(e.target.value)}
                    placeholder="096c8d42545d3b68ea21a4f890fb2b2d8979c0bd"
                    className="bg-muted/30 border-border/40 text-xs font-mono"
                  />
                </div>

                <div className="md:col-span-2 flex flex-col gap-1.5">
                  <label htmlFor="new-run-task-type" className="text-xs font-medium text-foreground">
                    Task Type
                  </label>

                  <Select value={taskType} onValueChange={(e) => setTaskType(e as TaskType)}>
                    <SelectTrigger className="w-full max-w-48">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        <SelectLabel>Tasks</SelectLabel>
                        <SelectItem value={"A"}>Type A (Restore)</SelectItem>
                        <SelectItem value={"B"}>Type B ((Feature))</SelectItem>

                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </div>

                <div className="md:col-span-1 flex flex-col gap-1.5">
                  <label htmlFor="new-run-tasks" className="text-xs font-medium text-foreground">
                    Tasks
                  </label>
                  <Input
                    id="new-run-tasks"
                    type="number"
                    min={1}
                    max={5}
                    required
                    value={taskCount}
                    onChange={(e) => setTaskCount(Number(e.target.value))}
                    className="bg-muted/30 border-border/40 text-xs font-mono"
                  />
                </div>
              </div>

              <div className="flex flex-col gap-1.5">
                <label htmlFor="new-run-token" className="text-xs font-medium text-foreground">
                  Run Token (optional, required if <code className="font-mono">CTF_RUN_TOKEN</code> is set)
                </label>
                <Input
                  id="new-run-token"
                  type="password"
                  value={runToken}
                  onChange={(e) => setRunToken(e.target.value)}
                  placeholder="Bearer token"
                  autoComplete="off"
                  className="bg-muted/30 border-border/40 text-xs font-mono"
                />
              </div>

              <div className="flex justify-end gap-2 pt-1">
                <Button type="submit" size="sm" disabled={isSubmitting} className="text-xs">
                  {isSubmitting ? 'Starting...' : 'Start Run'}
                </Button>
              </div>
            </form>
          </Card>
        )}
        {/* Metric Cards Row */}
        <section aria-label="Run summary metrics" className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <Card className="bg-card border border-border/40 p-5 rounded-md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                Total Runs
              </span>
              <Layers className="size-4 text-secondary" />
            </div>
            <div className="mt-3 flex items-baseline gap-2">
              <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                {isLoading ? <Skeleton className="h-8 w-12" /> : totalRuns}
              </span>
              <span className="text-xs text-muted-foreground">recorded in store</span>
            </div>
          </Card>

          <Card className="bg-card border border-border/40 p-5 rounded-md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                Active / Completed
              </span>
              <CheckCircle2 className="size-4 text-success" />
            </div>
            <div className="mt-3 flex items-baseline gap-2">
              <span className="font-heading text-2xl font-bold tabular-nums text-success">
                {isLoading ? <Skeleton className="h-8 w-12" /> : completedRuns}
              </span>
              <span className="text-xs text-muted-foreground">passed pipeline</span>
            </div>
          </Card>

          <Card className="bg-card border border-border/40 p-5 rounded-md">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                Blocked Runs
              </span>
              <AlertTriangle className="size-4 text-warning" />
            </div>
            <div className="mt-3 flex items-baseline gap-2">
              <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                {isLoading ? <Skeleton className="h-8 w-12" /> : blockedRuns}
              </span>
              <span className="text-xs text-muted-foreground">stopped by gates</span>
            </div>
          </Card>
        </section>

        {/* Global Error Banner */}
        {globalError && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Failed to load runs</AlertTitle>
            <AlertDescription className="flex items-center justify-between">
              <span>{globalError}</span>
              <button
                onClick={handleRefresh}
                className="inline-flex items-center gap-1.5 underline hover:text-foreground text-xs"
              >
                <RotateCcw className="size-3" /> Retry
              </button>
            </AlertDescription>
          </Alert>
        )}

        {/* Search & Actions Bar */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-4">
          <div className="relative flex-1 max-w-md">
            <Search className="size-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <Input
              type="search"
              placeholder="Filter by run ID, repository, or mode..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-9 bg-card border-border/40 text-sm"
            />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-mono text-muted-foreground">
              {filteredRuns.length} of {totalRuns} runs
            </span>
          </div>
        </div>

        {/* Runs Table Card */}
        <Card className="bg-card border border-border/40 rounded-md overflow-hidden">
          <div className="w-full overflow-x-auto">
            <Table>
              <TableHeader className="bg-muted/30 border-b border-border/40">
                <TableRow>
                  <TableHead className="font-label text-xs text-muted-foreground">Run ID</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Repo SHA</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Mode</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground text-right">Accepted / Proposed</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground">Yield</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground text-right">Tokens</TableHead>
                  <TableHead className="font-label text-xs text-muted-foreground text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody className="divide-y divide-border/20">
                {isLoading ? (
                  Array.from({ length: 4 }).map((_, i) => (
                    <TableRow key={i}>
                      <TableCell><Skeleton className="h-4 w-32" /></TableCell>
                      <TableCell><Skeleton className="h-4 w-24" /></TableCell>
                      <TableCell><Skeleton className="h-5 w-16" /></TableCell>
                      <TableCell className="text-right"><Skeleton className="h-4 w-16 ml-auto" /></TableCell>
                      <TableCell><Skeleton className="h-3 w-28" /></TableCell>
                      <TableCell className="text-right"><Skeleton className="h-4 w-16 ml-auto" /></TableCell>
                      <TableCell className="text-right"><Skeleton className="h-4 w-12 ml-auto" /></TableCell>
                    </TableRow>
                  ))
                ) : filteredRuns.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-12 text-muted-foreground text-sm">
                      {searchQuery ? `No runs matching "${searchQuery}"` : 'No runs found in artifact directory'}
                    </TableCell>
                  </TableRow>
                ) : (
                  filteredRuns.map((r) => {
                    const sum = r.data?.summary;
                    const manifest = r.data?.manifest;
                    const jobStatus = r.data?.job?.status;
                    const proposed = sum?.proposed ?? 0;
                    const accepted = sum?.accepted ?? 0;
                    const yieldRate = proposed > 0 ? (accepted / proposed) * 100 : 0;
                    const mode = manifest?.mode ?? (r.id.includes('replay') ? 'replay' : 'live');

                    return (
                      <TableRow
                        key={r.id}
                        className="hover:bg-muted/30 transition-colors group cursor-pointer"
                      >
                        <TableCell className="font-mono text-xs font-semibold text-secondary hover:underline">
                          <Link href={`/dashboard/runs/${encodeURIComponent(r.id)}`} className="flex items-center gap-1.5">
                            <PlayCircle className="size-3.5 shrink-0 opacity-70 group-hover:opacity-100" />
                            <span>{r.id}</span>
                          </Link>
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          {manifest?.repo_sha ? (
                            <span title={manifest.repo_sha}>
                              {manifest.repo_sha.slice(0, 10)}
                            </span>
                          ) : (
                            <span className="text-muted-foreground/60">—</span>
                          )}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-1.5">
                            {mode === 'replay' ? (
                              <Badge variant="outline" className="text-[11px] font-mono border-secondary/40 text-secondary gap-1">
                                <RotateCcw className="size-3" /> replay
                              </Badge>
                            ) : (
                              <Badge variant="outline" className="text-[11px] font-mono border-success/40 text-success gap-1">
                                <Zap className="size-3" /> live
                              </Badge>
                            )}
                            {jobStatus && (
                              <Badge variant="outline" className="text-[10px] font-mono border-border/60 text-muted-foreground">
                                {jobStatus}
                              </Badge>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs tabular-nums">
                          {r.loading ? (
                            <Skeleton className="h-4 w-12 ml-auto" />
                          ) : (
                            <span>
                              <strong className="text-foreground">{accepted}</strong>{' '}
                              <span className="text-muted-foreground">/ {proposed}</span>
                            </span>
                          )}
                        </TableCell>
                        <TableCell>
                          {r.loading ? (
                            <Skeleton className="h-3 w-24" />
                          ) : (
                            <div className="flex items-center gap-2">
                              <div className="w-16 bg-muted/50 rounded-none h-1.5 overflow-hidden">
                                <div
                                  className="bg-secondary h-full transition-all"
                                  style={{ width: `${Math.min(100, Math.max(0, yieldRate))}%` }}
                                />
                              </div>
                              <span className="font-mono text-xs tabular-nums text-muted-foreground">
                                {yieldRate.toFixed(1)}%
                              </span>
                            </div>
                          )}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs tabular-nums text-muted-foreground">
                          {r.loading ? (
                            <Skeleton className="h-4 w-12 ml-auto" />
                          ) : sum?.tokens_used ? (
                            sum.tokens_used.toLocaleString()
                          ) : (
                            '0'
                          )}
                        </TableCell>
                        <TableCell className="text-right">
                          <Link
                            href={`/dashboard/runs/${encodeURIComponent(r.id)}`}
                            className="inline-flex items-center gap-1 text-xs text-secondary hover:underline font-medium"
                          >
                            Details <ChevronRight className="size-3" />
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

        {/* Consolidated Harbor 0.25.x Qualification Results */}
        {(() => {
          const qualifiedHarborCount = harborTasks.filter(isHarborTaskQualified).length;
          const completedTrials = harborTasks.reduce((acc, ht) => {
            const nopDone = typeof ht.nop_reward === 'number' && typeof ht.nop_exceptions === 'number' ? 1 : 0;
            const oraDone = typeof ht.oracle_reward === 'number' && typeof ht.oracle_exceptions === 'number' ? 1 : 0;
            return acc + nopDone + oraDone;
          }, 0);
          const totalExceptions = harborTasks.reduce((acc, ht) => {
            const ne = typeof ht.nop_exceptions === 'number' ? ht.nop_exceptions : 0;
            const oe = typeof ht.oracle_exceptions === 'number' ? ht.oracle_exceptions : 0;
            return acc + ne + oe;
          }, 0);

          return (
            <div className="flex flex-col gap-4">
              <section aria-label="Harbor qualification metrics" className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <Card className="bg-card border border-border/40 p-5 rounded-md">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                      Task Packages
                    </span>
                    <Layers className="size-4 text-secondary" />
                  </div>
                  <div className="mt-3 flex items-baseline gap-2">
                    <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                      {harborTasks.length}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {qualifiedHarborCount} verified
                    </span>
                  </div>
                </Card>

                <Card className="bg-card border border-border/40 p-5 rounded-md">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                      Completed Trials
                    </span>
                    <CheckCircle2 className="size-4 text-success" />
                  </div>
                  <div className="mt-3 flex items-baseline gap-2">
                    <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                      {completedTrials}
                    </span>
                    <span className="text-xs text-muted-foreground">NOP + Oracle runs</span>
                  </div>
                </Card>

                <Card className="bg-card border border-border/40 p-5 rounded-md">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-muted-foreground uppercase tracking-wider">
                      Execution Exceptions
                    </span>
                    <AlertTriangle className="size-4 text-muted-foreground" />
                  </div>
                  <div className="mt-3 flex items-baseline gap-2">
                    <span className="font-heading text-2xl font-bold tabular-nums text-foreground">
                      {totalExceptions}
                    </span>
                    <span className="text-xs text-muted-foreground">across recorded trials</span>
                  </div>
                </Card>
              </section>

              <Card className="bg-card border border-border/40 rounded-md overflow-hidden">
                <div className="flex items-center justify-between px-5 py-4 border-b border-border/30">
                  <div className="flex flex-col gap-0.5">
                    <h2 className="font-heading text-sm font-semibold text-foreground">
                      Harbor 0.25.x Qualification Results
                    </h2>
                    <p className="text-xs text-muted-foreground">
                      Dynamically loaded from validated Harbor packages and raw NOP/Oracle verifier verdicts.
                    </p>
                  </div>
                  <Badge variant="outline" className="font-mono text-[11px] border-border/60">
                    {qualifiedHarborCount} qualified
                  </Badge>
                </div>
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow className="border-border/30 hover:bg-transparent">
                        <TableHead className="px-5 py-3 text-xs font-medium text-muted-foreground">Package</TableHead>
                        <TableHead className="px-5 py-3 text-xs font-medium text-muted-foreground">Feature</TableHead>
                        <TableHead className="px-5 py-3 text-xs font-medium text-muted-foreground">NOP</TableHead>
                        <TableHead className="px-5 py-3 text-xs font-medium text-muted-foreground">Oracle</TableHead>
                        <TableHead className="px-5 py-3 text-xs font-medium text-muted-foreground">Regression</TableHead>
                        <TableHead className="px-5 py-3 text-xs font-medium text-muted-foreground text-right">Details</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {harborTasks.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={6} className="px-5 py-6 text-center text-xs text-muted-foreground">
                            No validated Harbor packages found in store.
                          </TableCell>
                        </TableRow>
                      ) : (
                        harborTasks.map((ht) => {
                          const pkg = String(ht.package ?? '');
                          const title = String(ht.title ?? pkg);
                          const rid = String(ht.run_id ?? '');
                          const tid = String(ht.task_id ?? '');
                          const nopR = typeof ht.nop_reward === 'number' ? String(ht.nop_reward) : '—';
                          const oraR = typeof ht.oracle_reward === 'number' ? String(ht.oracle_reward) : '—';
                          const nopErr = typeof ht.nop_exceptions === 'number' ? String(ht.nop_exceptions) : '—';
                          const oraErr = typeof ht.oracle_exceptions === 'number' ? String(ht.oracle_exceptions) : '—';
                          const nopFeat =
                            typeof ht.nop_feature_passed === 'number' && typeof ht.nop_feature_total === 'number'
                              ? `${ht.nop_feature_passed}/${ht.nop_feature_total}`
                              : '—';
                          const oraFeat =
                            typeof ht.oracle_feature_passed === 'number' && typeof ht.oracle_feature_total === 'number'
                              ? `${ht.oracle_feature_passed}/${ht.oracle_feature_total}`
                              : '—';
                          const hasReg =
                            typeof ht.nop_regression_failed === 'number' &&
                            typeof ht.oracle_regression_failed === 'number';
                          const regFail = hasReg
                            ? Number(ht.nop_regression_failed) + Number(ht.oracle_regression_failed)
                            : null;
                          return (
                            <TableRow key={pkg} className="border-border/20 hover:bg-muted/30">
                              <TableCell className="px-5 py-3.5 font-mono text-xs text-foreground whitespace-nowrap">
                                {pkg}
                              </TableCell>
                              <TableCell className="px-5 py-3.5 text-xs text-muted-foreground min-w-[240px] whitespace-normal leading-snug">
                                {title}
                              </TableCell>
                              <TableCell className="px-5 py-3.5 font-mono text-xs text-foreground whitespace-nowrap tabular-nums">
                                {nopR} ({nopFeat}) · err={nopErr}
                              </TableCell>
                              <TableCell className="px-5 py-3.5 font-mono text-xs text-success whitespace-nowrap tabular-nums">
                                {oraR} ({oraFeat}) · err={oraErr}
                              </TableCell>
                              <TableCell className="px-5 py-3.5 font-mono text-xs text-muted-foreground whitespace-nowrap tabular-nums">
                                {regFail === null ? '—' : regFail === 0 ? '0 failures' : `${regFail} failures`}
                              </TableCell>
                              <TableCell className="px-5 py-3.5 text-right whitespace-nowrap">
                                {rid && tid ? (
                                  <Link
                                    href={`/dashboard/runs/${encodeURIComponent(rid)}/tasks/${encodeURIComponent(tid)}`}
                                    className="inline-flex items-center gap-1 text-xs text-secondary hover:underline font-medium"
                                  >
                                    Task <ChevronRight className="size-3" />
                                  </Link>
                                ) : (
                                  '—'
                                )}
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
          );
        })()}
      </div>
    </DashboardLayout>
  );
}
