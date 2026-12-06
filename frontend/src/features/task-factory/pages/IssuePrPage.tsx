import * as React from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { isLocalDemoMode } from '../auth';
import { ApiClientError, defaultClient } from '../client';
import type {
  AcceptanceCriterion,
  AuthorizedRepo,
  DraftPRResult,
  GitHubSessionInfo,
  IssuePRRunState,
  SelectedRepoInfo,
  TestRunEvidence,
} from '../types';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  GitPullRequest,
  Play,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';

type RepoPickerStatus = 'idle' | 'loading' | 'loaded' | 'empty' | 'expired_session' | 'error';

function renderEvidenceRow(label: string, ev?: TestRunEvidence | null) {
  if (!ev) {
    return (
      <TableRow key={label}>
        <TableCell className="font-medium text-xs">{label}</TableCell>
        <TableCell className="text-xs text-muted-foreground">-</TableCell>
        <TableCell className="text-xs text-muted-foreground">not run</TableCell>
        <TableCell className="text-xs text-muted-foreground">-</TableCell>
        <TableCell className="text-xs text-muted-foreground text-right">-</TableCell>
      </TableRow>
    );
  }
  const ok = ev.actual === ev.expected;
  return (
    <TableRow key={label}>
      <TableCell className="font-medium text-xs">{label}</TableCell>
      <TableCell className="text-xs uppercase">{ev.expected}</TableCell>
      <TableCell className="text-xs">
        <Badge variant={ok ? 'default' : 'destructive'} className="text-[10px]">
          {ev.actual}
        </Badge>
      </TableCell>
      <TableCell className="text-xs font-mono">
        {ev.passed}/{ev.failed}/{ev.skipped}/{ev.errors}
      </TableCell>
      <TableCell className="text-xs font-mono text-right">{ev.duration_s.toFixed(2)}s</TableCell>
    </TableRow>
  );
}

export function IssuePrPage() {
  const demoMode = isLocalDemoMode();
  const [session, setSession] = React.useState<GitHubSessionInfo | null>(null);
  const [repos, setRepos] = React.useState<AuthorizedRepo[]>([]);
  const [repoStatus, setRepoStatus] = React.useState<RepoPickerStatus>('idle');
  const [repoDiagnostic, setRepoDiagnostic] = React.useState<string | null>(null);
  const [repoError, setRepoError] = React.useState<string | null>(null);
  const [selectedKey, setSelectedKey] = React.useState<string>('');
  const [selectedRepo, setSelectedRepo] = React.useState<SelectedRepoInfo | null>(null);

  const [title, setTitle] = React.useState<string>('');
  const [requestText, setRequestText] = React.useState<string>('');
  const [additionalContext, setAdditionalContext] = React.useState<string>('');
  const [criteria, setCriteria] = React.useState<AcceptanceCriterion[]>([]);
  const [runState, setRunState] = React.useState<IssuePRRunState | null>(null);
  const [prResult, setPrResult] = React.useState<DraftPRResult | null>(null);
  const [ciChecks, setCiChecks] = React.useState<{ status: string; total_count: number } | null>(null);

  const [busyAction, setBusyAction] = React.useState<string | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(() => {
    if (typeof window === 'undefined') return null;
    const ghErr = new URLSearchParams(window.location.search).get('gh_error');
    if (!ghErr) return null;
    return `GitHub authentication failed: ${ghErr}`;
  });
  const idempotencyKeyRef = React.useRef<string>('');
  const fetchGenerationRef = React.useRef<number>(0);
  const repoAbortRef = React.useRef<AbortController | null>(null);

  const rotateIdempotencyKey = React.useCallback(() => {
    idempotencyKeyRef.current = '';
  }, []);

  const fetchRepositories = React.useCallback(async () => {
    repoAbortRef.current?.abort();
    const controller = new AbortController();
    repoAbortRef.current = controller;
    const gen = ++fetchGenerationRef.current;

    setRepoStatus('loading');
    setRepoError(null);
    setRepoDiagnostic(null);

    try {
      const res = await defaultClient.listGitHubRepos({ signal: controller.signal });
      if (gen !== fetchGenerationRef.current) return;
      setRepos(res.repos);
      if (res.repos.length === 0) {
        setRepoStatus('empty');
        setRepoDiagnostic(
          res.diagnostic ?? 'No eligible repositories found for your GitHub App installation.'
        );
      } else {
        setRepoStatus('loaded');
        setRepoDiagnostic(res.diagnostic ?? null);
      }
    } catch (err: unknown) {
      if (gen !== fetchGenerationRef.current) return;
      if (err instanceof Error && err.name === 'AbortError') return;
      if (err instanceof ApiClientError && err.status === 401) {
        setRepos([]);
        setSelectedKey('');
        setSelectedRepo(null);
        setRepoStatus('expired_session');
        setSession((prev) => (prev ? { ...prev, authenticated: false, user: null } : prev));
        return;
      }
      setRepos([]);
      setRepoStatus('error');
      setRepoError(err instanceof Error ? err.message : 'Failed to load authorized repositories');
    }
  }, []);

  React.useEffect(() => {
    const controller = new AbortController();
    let ignore = false;
    defaultClient
      .getGitHubSession({ signal: controller.signal })
      .then((s) => {
        if (ignore) return;
        setSession(s);
      })
      .catch((err: unknown) => {
        if (ignore || (err instanceof Error && err.name === 'AbortError')) return;
        setErrorMsg(err instanceof Error ? err.message : 'Failed to load GitHub session');
      });
    return () => {
      ignore = true;
      controller.abort();
    };
  }, []);

  const authenticatedLogin = session?.authenticated ? (session.user?.login ?? '__auth__') : null;
  React.useEffect(() => {
    if (!authenticatedLogin) {
      repoAbortRef.current?.abort();
      fetchGenerationRef.current += 1;
      return;
    }
    const timer = window.setTimeout(() => {
      void fetchRepositories();
    }, 0);
    return () => {
      window.clearTimeout(timer);
      repoAbortRef.current?.abort();
    };
  }, [authenticatedLogin, fetchRepositories]);

  const activeRunId = runState?.run_id;
  const activeRunStatus = runState?.status;
  React.useEffect(() => {
    if (!activeRunId || (activeRunStatus !== 'queued' && activeRunStatus !== 'running')) {
      return;
    }
    const controller = new AbortController();
    let ignore = false;
    const timer = window.setInterval(() => {
      defaultClient
        .getIssuePrRun(activeRunId, { signal: controller.signal })
        .then((next) => {
          if (!ignore) {
            setRunState(next);
          }
        })
        .catch(() => {
          // Keep polling on transient errors unless aborted
        });
    }, 2000);
    return () => {
      ignore = true;
      controller.abort();
      window.clearInterval(timer);
    };
  }, [activeRunId, activeRunStatus]);

  const handleSelectRepo = async (fullName: string) => {
    rotateIdempotencyKey();
    setSelectedKey(fullName);
    setSelectedRepo(null);
    setCriteria([]);
    setRunState(null);
    setPrResult(null);
    setErrorMsg(null);
    const match = repos.find((r) => r.full_name === fullName);
    if (!match) return;
    setBusyAction('select');
    try {
      const info = await defaultClient.selectGitHubRepo({
        owner: match.owner,
        repo: match.name,
        installation_id: match.installation_id,
      });
      setSelectedRepo(info);
    } catch (err: unknown) {
      if (err instanceof ApiClientError && err.status === 401) {
        setRepoStatus('expired_session');
        setSession((prev) => (prev ? { ...prev, authenticated: false, user: null } : prev));
      } else {
        setErrorMsg(err instanceof Error ? err.message : 'Repository selection failed');
      }
    } finally {
      setBusyAction(null);
    }
  };

  const isEligibleSelected = Boolean(
    selectedRepo && selectedRepo.repo.can_push && selectedRepo.test_setup_status !== 'missing'
  );

  const handleDeriveCriteria = async () => {
    if (!selectedRepo || !isEligibleSelected || !requestText.trim() || busyAction) return;
    setErrorMsg(null);
    setBusyAction('criteria');
    try {
      const res = await defaultClient.deriveIssueCriteria({
        owner: selectedRepo.repo.owner,
        repo: selectedRepo.repo.name,
        base_branch: selectedRepo.base_branch,
        base_sha: selectedRepo.base_sha,
        request_text: requestText.trim(),
        additional_context: additionalContext.trim() || undefined,
        title: title.trim() || undefined,
      });
      setTitle(res.title);
      setCriteria(res.acceptance_criteria);
      idempotencyKeyRef.current =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `issue-${Date.now()}`;
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to derive acceptance criteria');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunVerification = async () => {
    if (!selectedRepo || !isEligibleSelected || criteria.length === 0 || busyAction) return;
    setErrorMsg(null);
    setPrResult(null);
    setBusyAction('run');
    if (!idempotencyKeyRef.current) {
      idempotencyKeyRef.current =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `issue-${Date.now()}`;
    }
    try {
      const res = await defaultClient.createIssuePrRun({
        owner: selectedRepo.repo.owner,
        repo: selectedRepo.repo.name,
        base_branch: selectedRepo.base_branch,
        base_sha: selectedRepo.base_sha,
        installation_id: selectedRepo.repo.installation_id,
        request_text: requestText.trim(),
        additional_context: additionalContext.trim() || undefined,
        title: title.trim() || undefined,
        acceptance_criteria: criteria,
        idempotency_key: idempotencyKeyRef.current,
      });
      setRunState(res.run);
      rotateIdempotencyKey();
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start verification run');
    } finally {
      setBusyAction(null);
    }
  };

  const handlePublishDraftPr = async () => {
    if (!runState || !runState.publish_eligible || busyAction) return;
    setErrorMsg(null);
    setBusyAction('publish');
    try {
      const res = await defaultClient.publishIssuePr(runState.run_id);
      setPrResult(res);
      const updated = await defaultClient.getIssuePrRun(runState.run_id);
      setRunState(updated);
      try {
        const chk = await defaultClient.getIssuePrChecks(runState.run_id);
        setCiChecks({ status: chk.status, total_count: chk.total_count });
      } catch {
        // Checks optional
      }
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to open draft PR');
      try {
        const refreshed = await defaultClient.getIssuePrRun(runState.run_id);
        setRunState(refreshed);
      } catch {
        // Keep existing runState if refresh fails
      }
    } finally {
      setBusyAction(null);
    }
  };

  const handleLogout = async () => {
    repoAbortRef.current?.abort();
    fetchGenerationRef.current += 1;
    rotateIdempotencyKey();
    setRepos([]);
    setRepoStatus('idle');
    setRepoDiagnostic(null);
    setRepoError(null);
    setSelectedKey('');
    setSelectedRepo(null);
    setTitle('');
    setRequestText('');
    setAdditionalContext('');
    setCriteria([]);
    setRunState(null);
    setPrResult(null);
    setCiChecks(null);
    setErrorMsg(null);
    try {
      await defaultClient.logoutGitHub();
      const s = await defaultClient.getGitHubSession();
      setSession(s);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to sign out');
      setSession((prev) => (prev ? { ...prev, authenticated: false, user: null } : prev));
    }
  };

  return (
    <DashboardLayout
      title="Issue to Draft PR"
      breadcrumbs={[{ label: 'Dashboard', href: '/dashboard/runs' }, { label: 'Issue to Draft PR' }]}
    >
      <div className="flex flex-col gap-6 max-w-6xl mx-auto">
        {errorMsg && (
          <Alert variant="destructive">
            <AlertTriangle className="size-4" />
            <AlertTitle>Action blocked</AlertTitle>
            <AlertDescription className="text-xs">{errorMsg}</AlertDescription>
          </Alert>
        )}

        {/* 1. GitHub Connection & Repository Selection */}
        <Card className="p-5 flex flex-col gap-4">
          <div className="flex items-center justify-between border-b border-border/30 pb-3">
            <div>
              <h2 className="font-heading text-base font-semibold">1. Authorized Repository</h2>
              <p className="text-xs text-muted-foreground">
                Select an authorized Python repository and pin its base commit.
              </p>
            </div>
            {session?.authenticated && (
              <div className="flex items-center gap-2">
                <Badge variant="outline" className="text-xs font-mono">
                  @{session.user?.login}
                </Badge>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void fetchRepositories()}
                  disabled={repoStatus === 'loading'}
                  className="text-xs gap-1"
                >
                  <RefreshCw className={`size-3 ${repoStatus === 'loading' ? 'animate-spin' : ''}`} />
                  Refresh repositories
                </Button>
                <Button size="sm" variant="outline" onClick={() => void handleLogout()} className="text-xs">
                  Sign out
                </Button>
              </div>
            )}
          </div>

          {session && !session.configured && (
            <Alert>
              <AlertTriangle className="size-4" />
              <AlertTitle>GitHub App setup required</AlertTitle>
              <AlertDescription className="text-xs font-mono">{session.config_error}</AlertDescription>
            </Alert>
          )}

          {repoStatus === 'expired_session' && (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle>GitHub session expired</AlertTitle>
              <AlertDescription className="text-xs">
                Your GitHub session expired or was reset. Click Sign in with GitHub to reconnect.
              </AlertDescription>
            </Alert>
          )}

          {session?.authenticated && (
            <div className="flex flex-col gap-3">
              {repoStatus === 'loading' && (
                <div className="text-xs text-muted-foreground py-2">
                  Loading authorized repositories from your GitHub App installations...
                </div>
              )}

              {repoStatus === 'error' && (
                <Alert variant="destructive">
                  <AlertTriangle className="size-4" />
                  <AlertTitle>Failed to load repositories</AlertTitle>
                  <AlertDescription className="text-xs flex items-center justify-between gap-2">
                    <span>{repoError}</span>
                    <Button size="sm" variant="outline" onClick={() => void fetchRepositories()} className="text-xs">
                      Retry
                    </Button>
                  </AlertDescription>
                </Alert>
              )}

              {repoStatus === 'empty' && (
                <Alert>
                  <AlertTriangle className="size-4" />
                  <AlertTitle>No authorized repositories available</AlertTitle>
                  <AlertDescription className="text-xs flex items-center justify-between gap-2">
                    <span>{repoDiagnostic}</span>
                    <Button size="sm" variant="outline" onClick={() => void fetchRepositories()} className="text-xs">
                      Refresh repositories
                    </Button>
                  </AlertDescription>
                </Alert>
              )}

              {repoStatus === 'loaded' && (
                <div className="space-y-1">
                  <span className="text-xs font-medium text-foreground block">
                    Authorized Repository ({repos.length} eligible)
                  </span>
                  <Select
                    value={selectedKey}
                    onValueChange={(v) => {
                      if (v !== null) void handleSelectRepo(v);
                    }}
                  >
                    <SelectTrigger aria-label="Authorized Repository" className="w-full font-mono text-xs">
                      <SelectValue placeholder="Select an authorized repository..." />
                    </SelectTrigger>
                    <SelectContent>
                      {repos.map((r) => (
                        <SelectItem key={r.id} value={r.full_name} className="font-mono text-xs">
                          {r.full_name} ({r.default_branch})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              )}

              {selectedRepo && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs bg-muted/30 p-3 rounded-md border border-border/40">
                  <div>
                    <span className="text-muted-foreground">Base Branch:</span>{' '}
                    <code className="font-mono">{selectedRepo.base_branch}</code>
                  </div>
                  <div className="truncate">
                    <span className="text-muted-foreground">Pinned Base SHA:</span>{' '}
                    <code className="font-mono">{selectedRepo.base_sha}</code>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Test Setup:</span>{' '}
                    <Badge
                      variant={selectedRepo.test_setup_status === 'missing' ? 'destructive' : 'outline'}
                      className="text-[10px]"
                    >
                      {selectedRepo.test_setup_status === 'missing'
                        ? 'Missing'
                        : selectedRepo.test_setup_status === 'ready' || selectedRepo.test_setup_ok
                          ? 'Verified'
                          : 'Unverified (checked on run)'}
                    </Badge>
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>

        {/* 2. Request & Acceptance Criteria */}
        <Card className="p-5 flex flex-col gap-4">
          <div className="border-b border-border/30 pb-3">
            <h2 className="font-heading text-base font-semibold">2. Bug Report or Feature Request</h2>
            <p className="text-xs text-muted-foreground">
              Derive explicit acceptance criteria before running pinned before-and-after sandbox verification.
            </p>
          </div>

          <Input
            placeholder="Optional short title (e.g., Fix empty delimiter handling in serializer)"
            value={title}
            onChange={(e) => {
              rotateIdempotencyKey();
              setTitle(e.target.value);
            }}
            disabled={!isEligibleSelected}
            className="text-xs"
          />

          <textarea
            rows={4}
            placeholder="Describe the bug report or feature request..."
            value={requestText}
            onChange={(e) => {
              rotateIdempotencyKey();
              setRequestText(e.target.value);
            }}
            disabled={!isEligibleSelected}
            className="w-full rounded-md border border-border bg-background px-3 py-2 text-xs"
          />

          <Input
            placeholder="Additional context or missing detail (e.g., deployed backend URL) if requested"
            value={additionalContext}
            onChange={(e) => {
              rotateIdempotencyKey();
              setAdditionalContext(e.target.value);
            }}
            disabled={!isEligibleSelected}
            className="text-xs"
          />

          <div className="flex items-center gap-3">
            <Button
              size="sm"
              variant="outline"
              onClick={() => void handleDeriveCriteria()}
              disabled={demoMode || !isEligibleSelected || !requestText.trim() || busyAction !== null}
              className="text-xs"
            >
              {busyAction === 'criteria' ? 'Deriving...' : 'Derive Acceptance Criteria'}
            </Button>

            <Button
              size="sm"
              onClick={() => void handleRunVerification()}
              disabled={demoMode || !isEligibleSelected || criteria.length === 0 || busyAction !== null}
              className="text-xs gap-1.5"
            >
              <Play className="size-3.5" />
              {busyAction === 'run' ? 'Starting...' : 'Run Verification'}
            </Button>
          </div>

          {criteria.length > 0 && (
            <div className="flex flex-col gap-2 bg-muted/20 p-3 rounded-md border border-border/40">
              <div className="text-xs font-semibold">Derived Acceptance Criteria (Pre-Run)</div>
              <ul className="list-disc pl-5 text-xs space-y-1">
                {criteria.map((c) => (
                  <li key={c.id}>
                    <code className="font-mono font-semibold">{c.id}</code>: {c.text}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        {/* 3. Verification Evidence, Diff & Draft PR */}
        {runState && (
          <Card className="p-5 flex flex-col gap-4">
            <div className="flex items-center justify-between border-b border-border/30 pb-3">
              <div>
                <h2 className="font-heading text-base font-semibold">3. Verification Evidence & Draft PR</h2>
                <p className="text-xs text-muted-foreground font-mono">
                  Run {runState.run_id} · Base {runState.base_sha.slice(0, 10)}
                  {runState.tested_commit_sha ? ` · Tested ${runState.tested_commit_sha.slice(0, 10)}` : ''}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={runState.status === 'passed' ? 'default' : 'destructive'} className="text-xs">
                  {runState.status}
                </Badge>
                {runState.status !== 'queued' && runState.status !== 'running' && (
                  <a
                    href={`/api/issue-pr/runs/${encodeURIComponent(runState.run_id)}/evidence.md`}
                    download="EVIDENCE.md"
                    className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1 text-xs hover:bg-muted"
                  >
                    <Download className="size-3.5" /> EVIDENCE.md
                  </a>
                )}
              </div>
            </div>

            {runState.investigation && (
              <div className="flex flex-col gap-1.5 bg-muted/20 p-3 rounded-md border border-border/40 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">Investigation</span>
                  <Badge variant="outline" className="text-[10px] font-mono">
                    {runState.investigation.classification}
                  </Badge>
                </div>
                <p className="text-muted-foreground">{runState.investigation.summary}</p>
                {runState.investigation.evidence_files.length > 0 && (
                  <div className="text-[11px] font-mono text-muted-foreground">
                    Traced: {runState.investigation.evidence_files.join(', ')}
                  </div>
                )}
              </div>
            )}

            {runState.error && (
              <Alert variant="destructive">
                <AlertTriangle className="size-4" />
                <AlertTitle>Verification blocked</AlertTitle>
                <AlertDescription className="text-xs">{runState.error}</AlertDescription>
              </Alert>
            )}

            {runState.unrelated_baseline_failures && runState.unrelated_baseline_failures.length > 0 && (
              <div className="text-xs text-muted-foreground">
                Pre-existing unrelated baseline failures recorded separately:{' '}
                <code className="font-mono">{runState.unrelated_baseline_failures.length}</code>
              </div>
            )}

            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="text-xs">Stage</TableHead>
                  <TableHead className="text-xs">Expected</TableHead>
                  <TableHead className="text-xs">Actual</TableHead>
                  <TableHead className="text-xs">P / F / S / E</TableHead>
                  <TableHead className="text-xs text-right">Duration</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {renderEvidenceRow('Existing suite (original)', runState.before_suite)}
                {renderEvidenceRow('Acceptance tests (original)', runState.before_acceptance)}
                {renderEvidenceRow('Acceptance tests (patch)', runState.after_acceptance)}
                {renderEvidenceRow('Existing suite (patch)', runState.after_suite)}
              </TableBody>
            </Table>

            {runState.gate_results.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {runState.gate_results.map((g) => (
                  <Badge
                    key={`${g.gate}-${g.attempt_number}`}
                    variant={g.verdict === 'pass' ? 'outline' : 'destructive'}
                    className="text-xs font-mono"
                  >
                    <ShieldCheck className="size-3 mr-1" />
                    {g.gate}: {g.verdict}
                  </Badge>
                ))}
              </div>
            )}

            {runState.diff_text && (
              <div className="flex flex-col gap-1.5">
                <div className="text-xs font-semibold">Tested Patch Diff</div>
                <pre className="max-h-72 overflow-auto rounded-md border border-border bg-muted/40 p-3 text-[11px] font-mono">
                  {runState.diff_text}
                </pre>
              </div>
            )}

            {runState.before_suite?.diagnostic && (
              <div className="flex flex-col gap-1.5">
                <div className="text-xs font-semibold">Baseline Stage Diagnostic</div>
                <pre className="max-h-48 overflow-auto rounded-md border border-border bg-muted/40 p-3 text-[11px] font-mono">
                  {runState.before_suite.diagnostic}
                </pre>
              </div>
            )}

            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-t border-border/30 pt-3">
              <div className="text-xs text-muted-foreground">
                Destination:{' '}
                <code className="font-mono text-foreground">
                  {runState.owner}/{runState.repo} ({runState.base_branch})
                </code>{' '}
                · Draft PR only
              </div>
              <Button
                size="sm"
                onClick={() => void handlePublishDraftPr()}
                disabled={demoMode || !runState.publish_eligible || busyAction === 'publish' || Boolean(prResult || runState.publish_state.pr_url)}
                className="text-xs gap-1.5"
              >
                <GitPullRequest className="size-3.5" />
                {busyAction === 'publish' ? 'Opening draft PR...' : 'Open draft PR'}
              </Button>
            </div>

            {(prResult || runState.publish_state.pr_url) && (
              <Alert>
                <CheckCircle2 className="size-4" />
                <AlertTitle className="text-xs font-semibold">
                  Draft PR #{prResult?.number ?? runState.publish_state.pr_number} ready
                </AlertTitle>
                <AlertDescription className="text-xs flex items-center gap-3">
                  <a
                    href={prResult?.url ?? runState.publish_state.pr_url ?? '#'}
                    target="_blank"
                    rel="noreferrer"
                    className="underline inline-flex items-center gap-1 font-mono"
                  >
                    {prResult?.url ?? runState.publish_state.pr_url} <ExternalLink className="size-3" />
                  </a>
                  {ciChecks && (
                    <Badge variant="outline" className="text-[10px] font-mono">
                      CI checks: {ciChecks.status} ({ciChecks.total_count})
                    </Badge>
                  )}
                </AlertDescription>
              </Alert>
            )}
          </Card>
        )}
      </div>
    </DashboardLayout>
  );
}
