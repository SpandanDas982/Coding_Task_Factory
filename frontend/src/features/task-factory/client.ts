/**
 * Typed API Client for Coding Task Factory (B13).
 * Connects to the read-only FastAPI service under /api.
 */

import type {
  AuthorizedReposResponse,
  AcceptanceCriterion,
  CreateRunRequest,
  CreateRunResponse,
  DiffResponse,
  DiversityResponse,
  DraftPRResult,
  GitHubSessionInfo,
  IssuePRRunState,
  RunsResponse,
  RunResponse,
  SelectedRepoInfo,
  TaskResponse,
  TasksResponse,
} from './types';

export class ApiClientError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly url: string;

  constructor(status: number, detail: string, url: string) {
    super(`API Error ${status} (${url}): ${detail}`);
    this.name = 'ApiClientError';
    this.status = status;
    this.detail = detail;
    this.url = url;
  }
}

export interface RequestOptions {
  signal?: AbortSignal;
  headers?: Record<string, string>;
}

export interface ClientConfig {
  baseUrl?: string;
}

const DEFAULT_BASE_URL = '/api';

async function request<T>(
  baseUrl: string,
  path: string,
  options?: RequestOptions & { method?: 'GET' | 'POST'; body?: unknown }
): Promise<T> {
  const url = `${baseUrl.replace(/\/+$/, '')}${path}`;
  const method = options?.method ?? 'GET';
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...options?.headers,
  };
  let body: string | undefined;
  if (options?.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }
  const response = await fetch(url, {
    method,
    headers,
    body,
    signal: options?.signal,
  });

  if (!response.ok) {
    let detail = response.statusText || `HTTP ${response.status}`;
    try {
      const errJson = await response.json();
      if (errJson && typeof errJson === 'object') {
        if (typeof errJson.detail === 'string') {
          detail = errJson.detail;
        } else if (Array.isArray(errJson.detail) && errJson.detail.length > 0) {
          detail = errJson.detail
            .map((e: { loc?: unknown[]; msg?: string }) =>
              e?.msg ? `${Array.isArray(e.loc) ? e.loc.slice(1).join('.') + ': ' : ''}${e.msg}` : JSON.stringify(e),
            )
            .join('; ');
        }
      }
    } catch {
      // Fallback to text or statusText if not valid JSON
      try {
        const text = await response.text();
        if (text) {
          detail = text;
        }
      } catch {
        // Keep fallback detail
      }
    }
    throw new ApiClientError(response.status, detail, url);
  }

  return response.json() as Promise<T>;
}

export class TaskFactoryClient {
  private readonly baseUrl: string;

  constructor(config?: ClientConfig) {
    this.baseUrl = config?.baseUrl ?? DEFAULT_BASE_URL;
  }

  /**
   * List all run identifiers in the store.
   * GET /api/runs
   */
  async listRuns(options?: RequestOptions): Promise<RunsResponse> {
    return request<RunsResponse>(this.baseUrl, '/runs', options);
  }

  async getHarborTasks(
    options?: RequestOptions
  ): Promise<{ tasks: Array<Record<string, unknown>> }> {
    return request<{ tasks: Array<Record<string, unknown>> }>(
      this.baseUrl,
      '/harbor-tasks',
      options
    );
  }

  /**
   * Submit a new generation run.
   * POST /api/runs
   */
  async createRun(
    payload: CreateRunRequest,
    options?: RequestOptions
  ): Promise<CreateRunResponse> {
    return request<CreateRunResponse>(this.baseUrl, '/runs', {
      ...options,
      method: 'POST',
      body: payload,
    });
  }

  /**
   * Fetch run summary and manifest metadata.
   * GET /api/runs/{runId}
   */
  async getRun(runId: string, options?: RequestOptions): Promise<RunResponse> {
    return request<RunResponse>(
      this.baseUrl,
      `/runs/${encodeURIComponent(runId)}`,
      options
    );
  }

  /**
   * List tasks for a given run with status and gate summaries.
   * GET /api/runs/{runId}/tasks
   */
  async listTasks(runId: string, options?: RequestOptions): Promise<TasksResponse> {
    return request<TasksResponse>(
      this.baseUrl,
      `/runs/${encodeURIComponent(runId)}/tasks`,
      options
    );
  }

  /**
   * Fetch complete public task details and Passport verification.
   * Redacts grading tests, reference patches, and solver internals.
   * GET /api/runs/{runId}/tasks/{taskId}
   */
  async getTask(
    runId: string,
    taskId: string,
    options?: RequestOptions
  ): Promise<TaskResponse> {
    return request<TaskResponse>(
      this.baseUrl,
      `/runs/${encodeURIComponent(runId)}/tasks/${encodeURIComponent(taskId)}`,
      options
    );
  }

  /**
   * Compare two runs with task hash pairs and replay parity verification.
   * GET /api/runs/{runA}/diff/{runB}
   */
  async compareRuns(
    runA: string,
    runB: string,
    options?: RequestOptions
  ): Promise<DiffResponse> {
    return request<DiffResponse>(
      this.baseUrl,
      `/runs/${encodeURIComponent(runA)}/diff/${encodeURIComponent(runB)}`,
      options
    );
  }

  /**
   * Fetch recorded G5 deduplication evidence for the run.
   * Returns unavailable when structured evidence was not recorded.
   * GET /api/runs/{runId}/diversity
   */
  async getDiversity(
    runId: string,
    options?: RequestOptions
  ): Promise<DiversityResponse> {
    return request<DiversityResponse>(
      this.baseUrl,
      `/runs/${encodeURIComponent(runId)}/diversity`,
      options
    );
  }

  async getGitHubSession(options?: RequestOptions): Promise<GitHubSessionInfo> {
    return request<GitHubSessionInfo>(this.baseUrl, '/github/session', options);
  }

  async logoutGitHub(options?: RequestOptions): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>(this.baseUrl, '/github/logout', { ...options, method: 'POST' });
  }

  async listGitHubRepos(options?: RequestOptions): Promise<AuthorizedReposResponse> {
    return request<AuthorizedReposResponse>(this.baseUrl, '/github/repos', options);
  }

  async selectGitHubRepo(
    payload: { owner: string; repo: string; branch?: string; installation_id?: number },
    options?: RequestOptions
  ): Promise<SelectedRepoInfo> {
    return request<SelectedRepoInfo>(this.baseUrl, '/github/repos/select', {
      ...options,
      method: 'POST',
      body: payload,
    });
  }

  async deriveIssueCriteria(
    payload: {
      owner: string;
      repo: string;
      base_branch: string;
      base_sha: string;
      request_text: string;
      additional_context?: string;
      title?: string;
    },
    options?: RequestOptions
  ): Promise<{ title: string; acceptance_criteria: AcceptanceCriterion[] }> {
    return request<{ title: string; acceptance_criteria: AcceptanceCriterion[] }>(
      this.baseUrl,
      '/issue-pr/criteria',
      { ...options, method: 'POST', body: payload }
    );
  }

  async createIssuePrRun(
    payload: {
      owner: string;
      repo: string;
      base_branch: string;
      base_sha: string;
      installation_id?: number;
      request_text: string;
      additional_context?: string;
      title?: string;
      acceptance_criteria: AcceptanceCriterion[];
      idempotency_key?: string;
    },
    options?: RequestOptions
  ): Promise<{ run: IssuePRRunState; deduplicated: boolean }> {
    return request<{ run: IssuePRRunState; deduplicated: boolean }>(this.baseUrl, '/issue-pr/runs', {
      ...options,
      method: 'POST',
      body: payload,
    });
  }

  async getIssuePrRun(runId: string, options?: RequestOptions): Promise<IssuePRRunState> {
    return request<IssuePRRunState>(
      this.baseUrl,
      `/issue-pr/runs/${encodeURIComponent(runId)}`,
      options
    );
  }

  async publishIssuePr(runId: string, options?: RequestOptions): Promise<DraftPRResult> {
    return request<DraftPRResult>(
      this.baseUrl,
      `/issue-pr/runs/${encodeURIComponent(runId)}/publish`,
      { ...options, method: 'POST' }
    );
  }

  async getIssuePrChecks(
    runId: string,
    options?: RequestOptions
  ): Promise<{ status: string; total_count: number; check_runs: Array<{ name: string; status: string; conclusion: string | null }> }> {
    return request(
      this.baseUrl,
      `/issue-pr/runs/${encodeURIComponent(runId)}/checks`,
      options
    );
  }
}

// Default client instance for standard usage
export const defaultClient = new TaskFactoryClient();

export const listRuns = (options?: RequestOptions): Promise<RunsResponse> =>
  defaultClient.listRuns(options);

export const createRun = (
  payload: CreateRunRequest,
  options?: RequestOptions
): Promise<CreateRunResponse> => defaultClient.createRun(payload, options);

export const getRun = (runId: string, options?: RequestOptions): Promise<RunResponse> =>
  defaultClient.getRun(runId, options);

export const getHarborTasks = (
  options?: RequestOptions
): Promise<{ tasks: Array<Record<string, unknown>> }> => defaultClient.getHarborTasks(options);

export const listTasks = (runId: string, options?: RequestOptions): Promise<TasksResponse> =>
  defaultClient.listTasks(runId, options);

export const getTask = (
  runId: string,
  taskId: string,
  options?: RequestOptions
): Promise<TaskResponse> => defaultClient.getTask(runId, taskId, options);

export const compareRuns = (
  runA: string,
  runB: string,
  options?: RequestOptions
): Promise<DiffResponse> => defaultClient.compareRuns(runA, runB, options);

export const getDiversity = (
  runId: string,
  options?: RequestOptions
): Promise<DiversityResponse> => defaultClient.getDiversity(runId, options);
