import * as React from 'react';
import {
  SidebarProvider,
  Sidebar,
  SidebarHeader,
  SidebarContent,
  SidebarMenu,
  SidebarMenuItem,
  SidebarMenuButton,
  SidebarFooter,
  SidebarTrigger,
  SidebarInset,
} from '@/components/ui/sidebar';
import { Button } from '@/components/ui/button';
import { Link } from '../router';
import { useRouter } from '../router-utils';
import { useGitHubAuth, isLocalDemoMode } from '../auth';
import {
  PlayCircle,
  Network,
  ArrowLeftRight,
  GitPullRequest,
  Sun,
  Moon,
  GitBranch,
  LogOut,
} from 'lucide-react';

interface DashboardLayoutProps {
  children: React.ReactNode;
  title?: string;
  breadcrumbs?: Array<{ label: string; href?: string }>;
  headerActions?: React.ReactNode;
}

export function DashboardLayout({
  children,
  title,
  breadcrumbs,
  headerActions,
}: DashboardLayoutProps) {
  const { pathname } = useRouter();
  const { session, signOut } = useGitHubAuth();
  const demoMode = isLocalDemoMode();
  const [isDark, setIsDark] = React.useState<boolean>(() => {
    if (typeof window !== 'undefined') {
      const saved = window.localStorage.getItem('swyrith-theme');
      if (saved === 'light') return false;
      if (saved === 'dark') return true;
      return document.documentElement.classList.contains('dark') || document.body.classList.contains('dark');
    }
    return true;
  });

  const toggleTheme = React.useCallback(() => {
    const switchTheme = () => {
      setIsDark((prev) => {
        const next = !prev;
        window.localStorage.setItem('swyrith-theme', next ? 'dark' : 'light');
        document.documentElement.classList.toggle('dark', next);
        document.body.classList.toggle('dark', next);
        return next;
      });
    };

    if (!document.startViewTransition) {
      switchTheme();
      return;
    }
    document.startViewTransition(switchTheme);
  }, []);

  React.useEffect(() => {
    document.documentElement.classList.toggle('dark', isDark);
    document.body.classList.toggle('dark', isDark);
  }, [isDark]);

  const navItems = [
    {
      title: 'Runs',
      href: '/dashboard/runs',
      icon: PlayCircle,
      isActive: pathname === '/dashboard' || pathname === '/dashboard/runs' || pathname.startsWith('/dashboard/runs/'),
    },
    {
      title: 'Diversity',
      href: '/dashboard/diversity',
      icon: Network,
      isActive: pathname.includes('/diversity'),
    },
    {
      title: 'Compare',
      href: '/dashboard/compare',
      icon: ArrowLeftRight,
      isActive: pathname.includes('/compare') || pathname.includes('/diff/'),
    },
    {
      title: 'Issue to PR',
      href: '/dashboard/issue-pr',
      icon: GitPullRequest,
      isActive: pathname === '/dashboard/issue-pr',
    },
  ];

  return (
    <SidebarProvider defaultOpen>
      <div className="flex min-h-screen w-full bg-background text-foreground">
        <Sidebar className="border-border/40 flex p-3">
          <div className="bg-sidebar h-full grow rounded-2xl flex size-full flex-col">
            <SidebarHeader className="px-4 py-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <img
                    src="/swyra-micro-white.svg"
                    alt="SWYRITH"
                    className="h-5 w-5 dark:invert-0 invert"
                  />
                  <span className="font-heading text-base font-semibold tracking-tight text-foreground">
                    SWYRITH
                  </span>
                </div>
              </div>
            </SidebarHeader>
              <div className="h-px bg-border/70 w-[90%] m-auto"></div>
            <SidebarContent className="px-2 py-3">
              <SidebarMenu>
                {navItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <SidebarMenuItem key={item.href}>
                      <SidebarMenuButton
                        isActive={item.isActive}
                        render={
                          <Link
                            href={item.href}
                            className={`flex w-full items-center gap-2.5 px-3 py-2 text-sm font-medium rounded-md transition-colors ${item.isActive
                                ? 'bg-secondary text-secondary-foreground font-semibold'
                                : 'text-muted-foreground hover:bg-muted/50 hover:text-foreground'
                              }`}
                          />
                        }
                      >
                        <Icon className="size-4 shrink-0" />
                        <span>{item.title}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  );
                })}
              </SidebarMenu>

           
            </SidebarContent>

            <SidebarFooter className="border-t border-border/40 p-3">
              <div className="flex items-center justify-between gap-2 rounded-md bg-muted/40 border border-border/40 px-3 py-2">
                <div className="flex items-center gap-2 min-w-0">
                  <GitBranch className="size-3.5 text-violet-400 shrink-0" />
                  <div className="min-w-0">
                    <div className="font-mono text-xs text-foreground truncate">
                      {session?.user?.login ? `@${session.user.login}` : 'GitHub User'}
                    </div>
                    <div className="font-mono text-[10px] text-muted-foreground truncate">
                      {demoMode ? 'read-only demo' : 'github'}
                    </div>
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => void signOut()}
                  title="Sign out"
                  className="h-7 w-7 px-0 text-muted-foreground hover:text-foreground shrink-0"
                >
                  <LogOut className="size-3.5" />
                  <span className="sr-only">Sign out</span>
                </Button>
              </div>
            </SidebarFooter>
          </div>
        </Sidebar>

        <SidebarInset className="flex flex-col flex-1 min-w-0 bg">
          <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border/40 bg-background/20 px-6 backdrop-blur-xl">
            <div className="flex items-center gap-3 min-w-0">
              <SidebarTrigger className="-ml-1" />
              {breadcrumbs && breadcrumbs.length > 0 ? (
                <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-sm">
                  {breadcrumbs.map((crumb, idx) => {
                    const isLast = idx === breadcrumbs.length - 1;
                    return (
                      <React.Fragment key={crumb.label}>
                        {idx > 0 && <span className="text-muted-foreground font-mono">/</span>}
                        {isLast || !crumb.href ? (
                          <span className={`font-mono text-sm truncate ${isLast ? 'text-foreground font-medium' : 'text-muted-foreground'}`}>
                            {crumb.label}
                          </span>
                        ) : (
                          <Link
                            href={crumb.href}
                            className="text-muted-foreground hover:text-foreground font-mono text-sm transition-colors"
                          >
                            {crumb.label}
                          </Link>
                        )}
                      </React.Fragment>
                    );
                  })}
                </nav>
              ) : title ? (
                <h1 className="font-heading text-lg font-semibold tracking-tight text-foreground">
                  {title}
                </h1>
              ) : null}
            </div>

            <div className="flex items-center gap-3">
              {demoMode && (
                <span className="inline-flex items-center rounded border border-secondary/40 bg-secondary/10 px-2 py-0.5 font-mono text-[11px] text-secondary">
                  Read-only Demo
                </span>
              )}
              {headerActions}
              <Button
                variant="ghost"
                size="sm"
                onClick={toggleTheme}
                title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
                className="h-8 w-8 px-0"
              >
                {isDark ? <Sun className="size-4" /> : <Moon className="size-4" />}
                <span className="sr-only">Toggle theme</span>
              </Button>
            </div>
          </header>

          <main className="flex-1 p-6 md:p-8 max-w-full overflow-x-hidden">
            {children}
          </main>
        </SidebarInset>
      </div>
    </SidebarProvider>
  );
}
