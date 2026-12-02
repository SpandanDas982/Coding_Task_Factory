import * as React from 'react';

export interface RouteMatch {
  name: 'runs' | 'run-detail' | 'task-detail' | 'compare' | 'diversity' | 'issue-pr' | 'not-found';
  params: Record<string, string>;
  pathname: string;
}

export interface RouterContextValue {
  pathname: string;
  match: RouteMatch;
  navigate: (to: string) => void;
}

export const RouterContext = React.createContext<RouterContextValue | null>(null);

export function matchPath(pathname: string): RouteMatch {
  const [rawPath, inlineQuery] = pathname.split('?', 2);
  const cleanPath = rawPath.replace(/\/+$/, '') || '/';
  const search =
    inlineQuery !== undefined
      ? `?${inlineQuery}`
      : typeof window !== 'undefined'
        ? window.location.search
        : '';

  // Task detail: /dashboard/runs/:runId/tasks/:taskId
  const taskDetailMatch = cleanPath.match(/^\/dashboard\/runs\/([^/]+)\/tasks\/([^/]+)$/);
  if (taskDetailMatch) {
    return {
      name: 'task-detail',
      params: { runId: decodeURIComponent(taskDetailMatch[1]), taskId: decodeURIComponent(taskDetailMatch[2]) },
      pathname: cleanPath,
    };
  }

  // Diversity: /dashboard/runs/:runId/diversity or /dashboard/diversity
  const diversityRunMatch = cleanPath.match(/^\/dashboard\/runs\/([^/]+)\/diversity$/);
  if (diversityRunMatch) {
    return {
      name: 'diversity',
      params: { runId: decodeURIComponent(diversityRunMatch[1]) },
      pathname: cleanPath,
    };
  }
  if (cleanPath === '/dashboard/diversity') {
    return {
      name: 'diversity',
      params: {},
      pathname: cleanPath,
    };
  }

  // Compare: /dashboard/compare or /dashboard/runs/:runA/diff/:runB
  const compareDiffMatch = cleanPath.match(/^\/dashboard\/runs\/([^/]+)\/diff\/([^/]+)$/);
  if (compareDiffMatch) {
    return {
      name: 'compare',
      params: { runA: decodeURIComponent(compareDiffMatch[1]), runB: decodeURIComponent(compareDiffMatch[2]) },
      pathname: cleanPath,
    };
  }
  if (cleanPath === '/dashboard/compare') {
    const query = new URLSearchParams(search);
    const params: Record<string, string> = {};
    const runA = query.get('runA');
    const runB = query.get('runB');
    if (runA) params.runA = runA;
    if (runB) params.runB = runB;
    return {
      name: 'compare',
      params,
      pathname: cleanPath,
    };
  }

  // Run detail: /dashboard/runs/:runId
  const runDetailMatch = cleanPath.match(/^\/dashboard\/runs\/([^/]+)$/);
  if (runDetailMatch) {
    return {
      name: 'run-detail',
      params: { runId: decodeURIComponent(runDetailMatch[1]) },
      pathname: cleanPath,
    };
  }

  // Issue-to-PR: /dashboard/issue-pr
  if (cleanPath === '/dashboard/issue-pr') {
    return {
      name: 'issue-pr',
      params: {},
      pathname: cleanPath,
    };
  }

  // Runs list: /dashboard or /dashboard/runs
  if (cleanPath === '/dashboard' || cleanPath === '/dashboard/runs') {
    return {
      name: 'runs',
      params: {},
      pathname: cleanPath,
    };
  }

  return {
    name: 'not-found',
    params: {},
    pathname: cleanPath,
  };
}

export function useRouter() {
  const context = React.useContext(RouterContext);
  if (!context) {
    throw new Error('useRouter must be used within a RouterProvider');
  }
  return context;
}
