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
import {
  PlayCircle,
  Network,
  ArrowLeftRight,
  GitPullRequest,
  Sun,
  Moon,
  Home,
  CheckCircle2,
  Terminal,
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
  const [isDark, setIsDark] = React.useState<boolean>(() => {
    if (typeof window !== 'undefined') {
      return document.documentElement.classList.contains('dark') || true;
    }
    return true;
  });

  const toggleTheme = React.useCallback(() => {
    setIsDark((prev) => {
      const next = !prev;
      if (next) {
        document.documentElement.classList.add('dark');
      } else {
        document.documentElement.classList.remove('dark');
      }
      return next;
    });
  }, []);

  React.useEffect(() => {
    // Ensure dark class is present by default for precision dashboard theme
    if (isDark) {
      document.documentElement.classList.add('dark');
    }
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
        <Sidebar className="border-r border-border/40 bg-card">
          <SidebarHeader className="border-b border-border/40 px-4 py-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <span className="h-2.5 w-2.5 bg-secondary rounded-none" aria-hidden="true" />
                <span className="font-heading text-base font-semibold tracking-tight text-foreground">
                  Task Factory
                </span>
              </div>
            </div>
          </SidebarHeader>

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
                          className={`flex w-full items-center gap-2.5 px-3 py-2 text-sm font-medium rounded-md transition-colors ${
                            item.isActive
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

            <div className="mt-6 pt-4 border-t border-border/20 px-2">
              <SidebarMenu>
                <SidebarMenuItem>
                  <SidebarMenuButton
                    render={
                      <Link
                        href="/"
                        className="flex w-full items-center gap-2.5 px-3 py-2 text-xs text-muted-foreground hover:text-foreground rounded-md transition-colors"
                      />
                    }
                  >
                    <Home className="size-3.5 shrink-0" />
                    <span>Carousel Demo</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              </SidebarMenu>
            </div>
          </SidebarContent>

          <SidebarFooter className="border-t border-border/40 p-3">
            <div className="flex items-center justify-between rounded-md bg-muted/40 border border-border/40 px-3 py-2">
              <div className="flex items-center gap-2">
                <Terminal className="size-3.5 text-secondary" />
                <span className="font-mono text-xs text-muted-foreground">Mode: Read Only</span>
              </div>
              <CheckCircle2 className="size-3.5 text-success" />
            </div>
          </SidebarFooter>
        </Sidebar>

        <SidebarInset className="flex flex-col flex-1 min-w-0">
          <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border/40 bg-background/95 px-6 backdrop-blur">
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
