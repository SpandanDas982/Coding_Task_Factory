import * as React from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { listRuns, getDiversity, type DiversityResponse } from '../index';
import { Link } from '../router';
import { useRouter } from '../router-utils';
import { Card } from '@/components/ui/card';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  RotateCcw,
  CheckCircle2,
  Info,
  HelpCircle,
  AlertTriangle,
} from 'lucide-react';

export function DiversityPage({ initialRunId }: { initialRunId?: string }) {
  const { navigate } = useRouter();
  const [availableRuns, setAvailableRuns] = React.useState<string[]>([]);
  const [selectedRunId, setSelectedRunId] = React.useState<string>(initialRunId || '');
  const [diversityData, setDiversityData] = React.useState<DiversityResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState<boolean>(false);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadKey, setReloadKey] = React.useState<number>(0);

  // Load available runs
  React.useEffect(() => {
    let ignore = false;
    listRuns()
      .then((res) => {
        if (ignore) return;
        setAvailableRuns(res.runs);
        if (!initialRunId && res.runs.length > 0) {
          void (async () => {
            let fallbackNoCandidates: string | null = null;
            for (const r of [...res.runs].reverse()) {
              try {
                const div = await getDiversity(r);
                if (ignore) return;
                if (div.comparisons.length > 0 || div.evidence_status === 'recorded') {
                  setSelectedRunId(r);
                  return;
                }
                if (div.evidence_status === 'no_candidates' && !fallbackNoCandidates) {
                  fallbackNoCandidates = r;
                }
              } catch {
                // ignore probe errors
              }
            }
            if (!ignore) {
              setSelectedRunId(fallbackNoCandidates || res.runs[0]);
            }
          })();
        }
      })
      .catch((err) => {
        console.error('Failed to load runs list for diversity:', err);
      });
    return () => {
      ignore = true;
    };
  }, [initialRunId]);

  React.useEffect(() => {
    if (!selectedRunId) return;
    const controller = new AbortController();
    let ignore = false;

    getDiversity(selectedRunId, { signal: controller.signal })
      .then((res) => {
        if (ignore) return;
        setDiversityData(res);
        setIsLoading(false);
      })
      .catch((err: unknown) => {
        if (ignore || (err instanceof Error && err.name === 'AbortError')) return;
        setError(err instanceof Error ? err.message : 'Failed to fetch diversity evidence');
        setDiversityData(null);
        setIsLoading(false);
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [selectedRunId, reloadKey]);

  const handleRefresh = React.useCallback(() => {
    setIsLoading(true);
    setError(null);
    setReloadKey((prev) => prev + 1);
  }, []);

  const status = diversityData?.evidence_status;
  const comparisons = diversityData?.comparisons ?? [];

  return (
    <DashboardLayout
      title="Task Diversity Analysis"
      breadcrumbs={[
        { label: 'Runs', href: '/dashboard/runs' },
        ...(selectedRunId ? [{ label: selectedRunId, href: `/dashboard/runs/${encodeURIComponent(selectedRunId)}` }] : []),
        { label: 'Diversity' },
      ]}
    >
      <div className="flex flex-col gap-6 max-w-7xl mx-auto">
        {/* Run Selector Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 rounded-md bg-muted/40 border border-border/40">
          <div className="flex items-center gap-3">
            <span className="text-xs font-semibold text-muted-foreground uppercase">Target Run:</span>
            <Select
              value={selectedRunId}
              onValueChange={(v) => {
                if (v !== null) {
                  setSelectedRunId(v);
                  setIsLoading(true);
                  navigate(`/dashboard/runs/${encodeURIComponent(v)}/diversity`);
                }
              }}
            >
              <SelectTrigger
                size="sm"
                aria-label="Select target run for diversity inspection"
                className="min-w-[220px] font-mono text-xs bg-card"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {availableRuns.map((r) => (
                  <SelectItem key={r} value={r} className="font-mono text-xs">
                    {r}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={isLoading || !selectedRunId}
            className="text-xs border-border/40"
          >
            <RotateCcw className={`size-3.5 mr-1 ${isLoading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>

        {/* Error Alert */}
        {error && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Diversity Query Error</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {/* Evidence Status Card */}
        {status && (
          <div
            className={`flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-md border ${
              status === 'recorded'
                ? 'bg-success/10 border-success/30 text-foreground'
                : status === 'no_candidates'
                ? 'bg-secondary/10 border-secondary/30 text-foreground'
                : 'bg-muted/40 border-border/40 text-foreground'
            }`}
          >
            <div className="flex items-center gap-3">
              {status === 'recorded' ? (
                <CheckCircle2 className="size-5 text-success shrink-0" />
              ) : status === 'no_candidates' ? (
                <Info className="size-5 text-secondary shrink-0" />
              ) : (
                <HelpCircle className="size-5 text-muted-foreground shrink-0" />
              )}
              <div className="flex flex-col">
                <span className="font-heading text-sm font-semibold">
                  {status === 'recorded'
                    ? 'Recorded G5 Diversity Comparisons'
                    : status === 'no_candidates'
                    ? 'First Run: No Prior Specs'
                    : 'Diversity Evidence Unavailable'}
                </span>
                <span className="text-xs text-muted-foreground">
                  {status === 'recorded'
                    ? `Pairwise AST/semantic similarity scores recorded against previously accepted tasks.`
                    : status === 'no_candidates'
                    ? 'This was the first run for the repository. Gate 5 found no prior specs in the corpus to compare against.'
                    : 'This artifact was produced before structured G5 comparison logging was enabled.'}
                </span>
              </div>
            </div>

            <Badge
              variant="outline"
              className={`text-xs font-mono uppercase ${
                status === 'recorded'
                  ? 'border-success/40 text-success'
                  : status === 'no_candidates'
                  ? 'border-secondary/40 text-secondary'
                  : 'border-border/60 text-muted-foreground'
              }`}
            >
              {status}
            </Badge>
          </div>
        )}

        {/* Comparisons Table or Informational Display */}
        {status === 'recorded' && comparisons.length > 0 ? (
          <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
            <div className="flex items-center justify-between border-b border-border/20 pb-3">
              <h2 className="font-heading text-base font-semibold text-foreground">
                Task Similarity Comparisons
              </h2>
              <span className="font-mono text-xs text-muted-foreground">
                Method: <strong className="text-secondary">{comparisons[0]?.method || 'standard'}</strong>
              </span>
            </div>

            <div className="w-full overflow-x-auto">
              <Table>
                <TableHeader className="bg-muted/30 border-b border-border/40">
                  <TableRow>
                    <TableHead className="font-label text-xs text-muted-foreground">Proposed Task</TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground">Attempt</TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground">Compared Against</TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground">Compared Symbols</TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground text-right">Similarity Score</TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground text-right">Evaluation</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody className="divide-y divide-border/20">
                  {comparisons.map((c, i) => {
                    const isBelowCap = c.similarity < 0.8;
                    return (
                      <TableRow key={i} className="hover:bg-muted/30">
                        <TableCell className="font-mono text-xs font-semibold text-secondary">
                          <Link
                            href={`/dashboard/runs/${encodeURIComponent(selectedRunId)}/tasks/${encodeURIComponent(c.task_id)}`}
                            className="hover:underline"
                          >
                            {c.task_id}
                          </Link>
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          #{c.attempt_number}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          <span>{c.compared_run_id}</span>
                          <span className="text-muted-foreground/40"> / </span>
                          <strong className="text-foreground">{c.compared_task_id}</strong>
                        </TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          {c.compared_symbols.length > 0 ? c.compared_symbols.join(', ') : '—'}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs tabular-nums text-foreground">
                          {c.similarity.toFixed(3)}
                        </TableCell>
                        <TableCell className="text-right">
                          {isBelowCap ? (
                            <Badge variant="outline" className="text-[11px] border-success/40 text-success gap-1">
                              <CheckCircle2 className="size-3" /> &lt; 0.80 Cap
                            </Badge>
                          ) : (
                            <Badge variant="outline" className="text-[11px] border-destructive/40 text-destructive gap-1">
                              <AlertTriangle className="size-3" /> Duplicate
                            </Badge>
                          )}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          </Card>
        ) : status === 'recorded' && comparisons.length === 0 ? (
          <Card className="bg-card border border-border/40 rounded-md p-8 text-center text-sm text-muted-foreground">
            No pairwise comparisons were flagged or recorded for this run.
          </Card>
        ) : status === 'no_candidates' ? (
          <Card className="bg-card border border-border/40 rounded-md p-8 flex flex-col items-center justify-center gap-3 text-center">
            <Info className="size-8 text-secondary" />
            <h3 className="font-heading text-base font-semibold text-foreground">
              No Prior Candidate Tasks
            </h3>
            <p className="text-xs text-muted-foreground max-w-md leading-relaxed">
              Run <span className="font-mono font-medium text-foreground">{selectedRunId}</span> was executed as the initial seed run for this repository. Gate 5 passed automatically because there were no prior tasks to verify against.
            </p>
          </Card>
        ) : status === 'unavailable' ? (
          <Card className="bg-card border border-border/40 rounded-md p-8 flex flex-col items-center justify-center gap-3 text-center">
            <HelpCircle className="size-8 text-muted-foreground" />
            <h3 className="font-heading text-base font-semibold text-foreground">
              Evidence Unavailable
            </h3>
            <p className="text-xs text-muted-foreground max-w-md leading-relaxed">
              Structured diversity comparisons were not recorded for <span className="font-mono font-medium text-foreground">{selectedRunId}</span>. Run an active live generation to record structured Gate 5 comparisons.
            </p>
          </Card>
        ) : null}
      </div>
    </DashboardLayout>
  );
}
