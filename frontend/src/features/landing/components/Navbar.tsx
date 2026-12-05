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
    href: 'https://github.com/SGOD-pro/Coding_Task_Factory',
    external: true,
  },
];

export function Navbar({ onOpenDashboard }: NavbarProps) {
  const [mobileOpen, setMobileOpen] = React.useState(false);

  return (
    <header className="sticky top-0 z-50 w-full px-4 sm:px-6 pt-4">
      <nav
        aria-label="Primary navigation"
        className="mx-auto max-w-6xl rounded-xl border border-white/10 bg-[#0d0e14]/90 backdrop-blur-md px-4 sm:px-5 h-14 flex items-center justify-between"
      >
        <a
          href="#top"
          className="flex items-center gap-2.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 rounded-md"
        >
          <img src="/swyra-micro-white.svg" alt="SWYRITH" className="h-6 w-6" />
          <span className="flex items-baseline gap-2">
            <span className="text-sm font-semibold tracking-tight text-[#f4f4f6]">
              SWYRITH
            </span>
            <span className="text-[11px] font-mono text-[#8a8f9e]">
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
              className="inline-flex items-center gap-1 text-xs font-medium text-[#a1a6b5] hover:text-[#f4f4f6] transition-colors"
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
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#f4f4f6] px-3.5 py-1.5 text-xs font-semibold text-[#090a0f] hover:bg-white transition-colors cursor-pointer"
          >
            Open Dashboard
          </button>
        </div>

        <button
          type="button"
          aria-expanded={mobileOpen}
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          onClick={() => setMobileOpen((prev) => !prev)}
          className="md:hidden inline-flex items-center justify-center rounded-lg border border-white/10 p-2 text-[#a1a6b5] hover:text-[#f4f4f6]"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </nav>

      {mobileOpen && (
        <div className="md:hidden mx-auto max-w-6xl mt-2 rounded-xl border border-white/10 bg-[#0d0e14] p-4 space-y-3">
          {NAV_LINKS.map((item) => (
            <a
              key={item.label}
              href={item.href}
              target={item.external ? '_blank' : undefined}
              rel={item.external ? 'noreferrer noopener' : undefined}
              onClick={() => setMobileOpen(false)}
              className="flex items-center justify-between py-2 text-sm text-[#c4c8d4] hover:text-white border-b border-white/5 last:border-b-0"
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
            className="w-full rounded-lg bg-[#f4f4f6] px-4 py-2.5 text-xs font-semibold text-[#090a0f] hover:bg-white transition-colors cursor-pointer"
          >
            Open Dashboard
          </button>
        </div>
      )}
    </header>
  );
}
