import * as React from 'react';
import { defaultClient } from './client';
import type { GitHubSessionInfo } from './types';
import { LoginPage } from './pages/LoginPage';

interface GitHubAuthContextValue {
  session: GitHubSessionInfo | null;
  loading: boolean;
  error: string | null;
  refreshSession: () => Promise<void>;
  signOut: () => Promise<void>;
}

const GitHubAuthContext = React.createContext<GitHubAuthContextValue | null>(null);

export function useGitHubAuth() {
  const ctx = React.useContext(GitHubAuthContext);
  if (!ctx) {
    throw new Error('useGitHubAuth must be used within GitHubAuthProvider');
  }
  return ctx;
}

export const isLocalDemoMode = () =>
  import.meta.env.VITE_DEMO_MODE === '1' &&
  typeof window !== 'undefined' &&
  (window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost');

export function GitHubAuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = React.useState<GitHubSessionInfo | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const refreshSession = React.useCallback(async () => {
    if (isLocalDemoMode()) {
      setSession({
        authenticated: true,
        configured: false,
        user: { id: 0, login: 'local-demo', avatar_url: '' },
      });
      setError(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const s = await defaultClient.getGitHubSession();
      setSession(s);
    } catch (err) {
      setSession(null);
      setError(err instanceof Error ? err.message : 'Failed to verify GitHub session');
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const signOut = React.useCallback(async () => {
    try {
      await defaultClient.logoutGitHub();
    } catch {
      // Clear local session state even if backend logout fails
    } finally {
      setSession({ authenticated: false, configured: session?.configured ?? true, user: null });
    }
  }, []);

  const value = React.useMemo(
    () => ({ session, loading, error, refreshSession, signOut }),
    [session, loading, error, refreshSession, signOut]
  );

  if (loading) {
    return (
      <div className="min-h-dvh w-full bg-[#090a0f] text-[#f4f4f6] flex flex-col items-center justify-center gap-4">
        <img src="/swyra-micro-white.svg" alt="SWYRITH" className="h-7 w-7 opacity-90" />
        <p className="font-mono text-xs text-[#8a8f9e]">Verifying GitHub session...</p>
      </div>
    );
  }

  if (!session?.authenticated) {
    return (
      <GitHubAuthContext.Provider value={value}>
        <LoginPage error={error} onRetry={() => void refreshSession()} />
      </GitHubAuthContext.Provider>
    );
  }

  return (
    <GitHubAuthContext.Provider value={value}>
      {children}
    </GitHubAuthContext.Provider>
  );
}
