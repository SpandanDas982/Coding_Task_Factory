import * as React from 'react';
import { Menu, X, ArrowUpRight } from 'lucide-react';

interface NavbarProps {
  onOpenDashboard: () => void;
}

const NAV_LINKS = [
  { label: 'Product', href: '#capabilities' },
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'Documentation', href: '#architecture' },
  {
    label: 'GitHub',
    href: 'https://github.com/SpandanDas982/Coding_Task_Factory',
    external: true,
  },
];

export function Navbar({ onOpenDashboard }: NavbarProps) {
  const [mobileOpen, setMobileOpen] = React.useState(false);

  return (
    <header className="sticky top-0 z-50 w-full px-4 sm:px-6 pt-4">
      <nav
        aria-label="Primary navigation"
        className="mx-auto max-w-6xl rounded-xl border border-border/60 bg-card/30 backdrop-blur-md px-4 sm:px-5 h-14 flex items-center justify-between"
      >
        <a
          href="#top"
          className="flex items-center gap-2.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-md"
        >
          <img src="/swyra-micro-white.svg" alt="SWYRITH" className="h-6 w-6 dark:invert-0 invert" />
          <span className="flex items-baseline gap-2">
            <span className="text-sm font-semibold tracking-tight text-foreground">
              SWYRITH
            </span>
            <span className="text-[11px] font-mono text-muted-foreground">
              By SWYRA
            </span>
          </span>
        </a>

        <div className="hidden md:flex items-center gap-6">
          {NAV_LINKS.map((item) => (
            <a
              key={item.label}
              href={item.href}
              target={item.external ? '_blank' : undefined}
              rel={item.external ? 'noreferrer noopener' : undefined}
              className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
            >
              {item.label}
              {item.external && (
                <ArrowUpRight className="h-3 w-3 opacity-70" aria-hidden="true" />
              )}
            </a>
          ))}
        </div>

        <div className="hidden md:flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenDashboard}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90 transition-opacity cursor-pointer"
          >
            Open Dashboard
          </button>
        </div>

        <button
          type="button"
          aria-expanded={mobileOpen}
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          onClick={() => setMobileOpen((prev) => !prev)}
          className="md:hidden inline-flex items-center justify-center rounded-lg border border-border p-2 text-muted-foreground hover:text-foreground"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </nav>

      {mobileOpen && (
        <div className="md:hidden mx-auto max-w-6xl mt-2 rounded-xl border border-border bg-card p-4 space-y-3">
          {NAV_LINKS.map((item) => (
            <a
              key={item.label}
              href={item.href}
              target={item.external ? '_blank' : undefined}
              rel={item.external ? 'noreferrer noopener' : undefined}
              onClick={() => setMobileOpen(false)}
              className="flex items-center justify-between py-2 text-sm text-muted-foreground hover:text-foreground border-b border-border/40 last:border-b-0"
            >
              <span>{item.label}</span>
              {item.external && <ArrowUpRight className="h-3.5 w-3.5 opacity-70" />}
            </a>
          ))}
          <button
            type="button"
            onClick={() => {
              setMobileOpen(false);
              onOpenDashboard();
            }}
            className="w-full rounded-lg bg-primary px-4 py-2.5 text-xs font-semibold text-primary-foreground hover:opacity-90 transition-opacity cursor-pointer"
          >
            Open Dashboard
          </button>
        </div>
      )}
    </header>
  );
}
