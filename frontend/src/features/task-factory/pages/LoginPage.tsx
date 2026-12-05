import { GitBranch, ArrowLeft } from 'lucide-react';

interface LoginPageProps {
  error?: string | null;
  onRetry?: () => void;
}

export function LoginPage({ error, onRetry }: LoginPageProps) {
  const loginUrl = '/api/github/login';

  return (
    <div className="min-h-dvh w-full bg-[#090a0f] text-[#f4f4f6] flex flex-col items-center justify-center px-4">
      <div className="w-full max-w-sm rounded-2xl border border-white/10 bg-[#0d0f16] p-7 shadow-2xl space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <img src="/swyra-micro-white.svg" alt="SWYRITH" className="h-6 w-6" />
            <div className="flex items-baseline gap-2">
              <span className="text-base font-semibold tracking-tight text-[#f4f4f6]">
                SWYRITH
              </span>
              <span className="font-mono text-[11px] text-[#8a8f9e]">By SWYRA</span>
            </div>
          </div>
        </div>

        <div className="space-y-2">
          <h1 className="text-xl font-semibold tracking-tight text-[#f4f4f6]">
            Sign in to Dashboard
          </h1>
          <p className="text-xs text-[#8a8f9e] leading-relaxed">
            GitHub authentication is required to access runs, task passports, and
            repository workflows.
          </p>
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200 flex items-center justify-between gap-2">
            <span>{error}</span>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="font-mono text-[11px] underline hover:text-white cursor-pointer shrink-0"
              >
                Retry
              </button>
            )}
          </div>
        )}

        <a
          href={loginUrl}
          className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-[#f4f4f6] px-4 py-2.5 text-sm font-semibold text-[#090a0f] hover:bg-white transition-colors"
        >
          <GitBranch className="h-4 w-4" aria-hidden="true" />
          Sign in with GitHub
        </a>

        <div className="pt-2 border-t border-white/8 flex items-center justify-between">
          <a
            href="/"
            className="inline-flex items-center gap-1.5 text-xs text-[#8a8f9e] hover:text-[#f4f4f6] transition-colors"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Home
          </a>
          <span className="font-mono text-[10px] text-[#64697a]">GitHub OAuth only</span>
        </div>
      </div>
    </div>
  );
}
