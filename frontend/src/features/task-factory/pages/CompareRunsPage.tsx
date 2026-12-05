import * as React from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { compareRuns, listRuns, type DiffResponse } from '../index';
import { Card } from '@/components/ui/card';
import { Table, TableHeader, TableBody, TableHead, TableRow, TableCell } from '@/components/ui/table';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Alert, AlertTitle, AlertDescription } from '@/components/ui/alert';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RotateCcw,
  ArrowLeftRight,
  ShieldCheck,
  ShieldAlert,
  HelpCircle,
} from 'lucide-react';

export function CompareRunsPage({ initialRunA, initialRunB }: { initialRunA?: string; initialRunB?: string }) {
  const [availableRuns, setAvailableRuns] = React.useState<string[]>([]);
  const [runA, setRunA] = React.useState<string>(initialRunA || '');
  const [runB, setRunB] = React.useState<string>(initialRunB || '');
  const [diffData, setDiffData] = React.useState<DiffResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState<boolean>(false);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadKey, setReloadKey] = React.useState<number>(0);

  // Load available run list
  React.useEffect(() => {
    let ignore = false;
    listRuns()
      .then((res) => {
        if (ignore) return;
        setAvailableRuns(res.runs);
        if (!initialRunA && !initialRunB && res.runs.length >= 2) {
          const found24 = res.runs.find((r) => r.includes('smoke-24') && !r.includes('replay'));
          const found24Replay = res.runs.find((r) => r.includes('smoke-24-replay'));
          setRunA(found24 || res.runs[0]);
          setRunB(found24Replay || res.runs[1]);
        } else if (res.runs.length > 0) {
          setRunA((prevA) => prevA || res.runs[0]);
          setRunB((prevB) => prevB || res.runs[0]);
        }
      })
      .catch((err) => {
        console.error('Failed to list runs:', err);
      });
    return () => {
      ignore = true;
    };
  }, [initialRunA, initialRunB]);

  // Fetch diff whenever runA and runB change
  React.useEffect(() => {
    if (!runA || !runB) return;
    const controller = new AbortController();
    let ignore = false;

    compareRuns(runA, runB, { signal: controller.signal })
      .then((res) => {
        if (ignore) return;
        setDiffData(res);
        setIsLoading(false);
      })
      .catch((err: unknown) => {
        if (ignore || (err instanceof Error && err.name === 'AbortError')) return;
        setError(err instanceof Error ? err.message : 'Failed to compare runs');
        setDiffData(null);
        setIsLoading(false);
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [runA, runB, reloadKey]);

  const handleRefresh = React.useCallback(() => {
    setIsLoading(true);
    setError(null);
    setReloadKey((prev) => prev + 1);
  }, []);

  const details = diffData?.details;
  const parity = details?.replay_parity;

  return (
    <DashboardLayout
      title="Compare Runs"
      breadcrumbs={[
        { label: 'Runs', href: '/dashboard/runs' },
        { label: 'Compare' },
      ]}
    >
      <div className="flex flex-col gap-6 max-w-7xl mx-auto">
        {/* Run Selector Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-4 rounded-md bg-muted/40 border border-border/40">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-muted-foreground uppercase">Run A:</span>
              <Select
                value={runA}
                onValueChange={(v) => {
                  if (v !== null) {
                    setRunA(v);
                    setIsLoading(true);
                  }
                }}
              >
                <SelectTrigger size="sm" aria-label="Select Run A" className="min-w-[200px] font-mono text-xs bg-card">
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

            <ArrowLeftRight className="size-4 text-muted-foreground hidden sm:block" />

            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-muted-foreground uppercase">Run B:</span>
              <Select
                value={runB}
                onValueChange={(v) => {
                  if (v !== null) {
                    setRunB(v);
                    setIsLoading(true);
                  }
                }}
              >
                <SelectTrigger size="sm" aria-label="Select Run B" className="min-w-[200px] font-mono text-xs bg-card">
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
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={isLoading || !runA || !runB}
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
            <AlertTitle>Comparison Error</AlertTitle>
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {/* Replay Parity Banner */}
        {parity && (
          <div
            className={`flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-md border ${
              parity === 'matched'
                ? 'bg-success/10 border-success/30 text-foreground'
                : parity === 'mismatch'
                ? 'bg-destructive/10 border-destructive/30 text-foreground'
                : 'bg-muted/40 border-border/40 text-foreground'
            }`}
          >
            <div className="flex items-center gap-3">
              {parity === 'matched' ? (
                <ShieldCheck className="size-5 text-success shrink-0" />
              ) : parity === 'mismatch' ? (
                <ShieldAlert className="size-5 text-destructive shrink-0" />
              ) : (
                <HelpCircle className="size-5 text-muted-foreground shrink-0" />
              )}
              <div className="flex flex-col">
                <span className="font-heading text-sm font-semibold">
                  {parity === 'matched'
                    ? 'Replay Parity: Matched'
                    : parity === 'mismatch'
                    ? 'Replay Parity: Hash Mismatch'
                    : 'Replay Parity: Unavailable'}
                </span>
                <span className="text-xs text-muted-foreground">
                  {parity === 'matched'
                    ? 'All task content hashes and accepted outcomes match bit-for-bit between runs.'
                    : parity === 'mismatch'
                    ? 'Discrepancy detected in task content hashes or acceptance sets.'
                    : 'Replay parity verification is only recorded for verifiable replay runs.'}
                </span>
              </div>
            </div>

            <Badge
              variant="outline"
              className={`text-xs font-mono uppercase ${
                parity === 'matched'
                  ? 'border-success/40 text-success'
                  : parity === 'mismatch'
                  ? 'border-destructive/40 text-destructive'
                  : 'border-border/60 text-muted-foreground'
              }`}
            >
              {parity}
            </Badge>
          </div>
        )}

        {/* Metrics Delta Table */}
        {details && (
          <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
            <h2 className="font-heading text-base font-semibold text-foreground">
              Run Summary Comparison
            </h2>
            <div className="w-full overflow-x-auto">
              <Table>
                <TableHeader className="bg-muted/30 border-b border-border/40">
                  <TableRow>
                    <TableHead className="font-label text-xs text-muted-foreground">Metric</TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground text-right">
                      Run A ({runA})
                    </TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground text-right">
                      Run B ({runB})
                    </TableHead>
                    <TableHead className="font-label text-xs text-muted-foreground text-right">
                      Delta (B − A)
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody className="divide-y divide-border/20">
                  <TableRow>
                    <TableCell className="text-xs font-medium text-foreground">Proposed Tasks</TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-foreground">
                      {details.summary_a.proposed}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-foreground">
                      {details.summary_b.proposed}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-muted-foreground">
                      {details.summary_b.proposed - details.summary_a.proposed}
                    </TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell className="text-xs font-medium text-foreground">Accepted Tasks</TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-success">
                      {details.summary_a.accepted}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-success">
                      {details.summary_b.accepted}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-muted-foreground">
                      {details.summary_b.accepted - details.summary_a.accepted}
                    </TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell className="text-xs font-medium text-foreground">Rejected Tasks</TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-destructive">
                      {details.summary_a.rejected}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-destructive">
                      {details.summary_b.rejected}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-muted-foreground">
                      {details.summary_b.rejected - details.summary_a.rejected}
                    </TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell className="text-xs font-medium text-foreground">Tokens Used</TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-foreground">
                      {details.summary_a.tokens_used.toLocaleString()}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-foreground">
                      {details.summary_b.tokens_used.toLocaleString()}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-muted-foreground">
                      {(details.summary_b.tokens_used - details.summary_a.tokens_used).toLocaleString()}
                    </TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell className="text-xs font-medium text-foreground">Sandbox Operations</TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-foreground">
                      {details.summary_a.sandbox_ops_used}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-foreground">
                      {details.summary_b.sandbox_ops_used}
                    </TableCell>
                    <TableCell className="text-xs text-right font-mono tabular-nums text-muted-foreground">
                      {details.summary_b.sandbox_ops_used - details.summary_a.sandbox_ops_used}
                    </TableCell>
                  </TableRow>
                </TableBody>
              </Table>
            </div>
          </Card>
        )}

        {/* Task Hashes Parity Table */}
        {details && (
          <Card className="bg-card border border-border/40 rounded-md p-5 flex flex-col gap-4">
            <div className="flex items-center justify-between border-b border-border/20 pb-3">
              <h2 className="font-heading text-base font-semibold text-foreground">
                Task Content Hash Parity
              </h2>
              <span className="font-mono text-xs text-muted-foreground">
                {details.task_hashes.length} common tasks evaluated
              </span>
            </div>

            {details.task_hashes.length === 0 ? (
              <div className="py-6 text-center text-xs text-muted-foreground">
                No overlapping tasks between {runA} and {runB}.
              </div>
            ) : (
              <div className="w-full overflow-x-auto">
                <Table>
                  <TableHeader className="bg-muted/30 border-b border-border/40">
                    <TableRow>
                      <TableHead className="font-label text-xs text-muted-foreground">Task ID</TableHead>
                      <TableHead className="font-label text-xs text-muted-foreground">Hash in Run A</TableHead>
                      <TableHead className="font-label text-xs text-muted-foreground">Hash in Run B</TableHead>
                      <TableHead className="font-label text-xs text-muted-foreground text-right">Parity</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody className="divide-y divide-border/20">
                    {details.task_hashes.map((pair) => {
                      const isMatch = pair.hash_a === pair.hash_b;
                      return (
                        <TableRow key={pair.task_id} className="hover:bg-muted/30">
                          <TableCell className="font-mono text-xs font-semibold text-foreground">
                            {pair.task_id}
                          </TableCell>
                          <TableCell className="font-mono text-xs text-muted-foreground" title={pair.hash_a}>
                            {pair.hash_a.slice(0, 16)}...
                          </TableCell>
                          <TableCell className="font-mono text-xs text-muted-foreground" title={pair.hash_b}>
                            {pair.hash_b.slice(0, 16)}...
                          </TableCell>
                          <TableCell className="text-right">
                            {isMatch ? (
                              <Badge variant="outline" className="text-[11px] border-success/40 text-success gap-1">
                                <CheckCircle2 className="size-3" /> Matched
                              </Badge>
                            ) : (
                              <Badge variant="outline" className="text-[11px] border-destructive/40 text-destructive gap-1">
                                <XCircle className="size-3" /> Mismatch
                              </Badge>
                            )}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </div>
            )}
          </Card>
        )}
      </div>
    </DashboardLayout>
  );
}
