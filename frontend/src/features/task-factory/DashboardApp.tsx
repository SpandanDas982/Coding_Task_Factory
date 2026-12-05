import { RouterProvider, Link } from './router';
import { useRouter } from './router-utils';
import { GitHubAuthProvider } from './auth';
import { RunsPage } from './pages/RunsPage';
import { RunDetailPage } from './pages/RunDetailPage';
import { TaskDetailPage } from './pages/TaskDetailPage';
import { CompareRunsPage } from './pages/CompareRunsPage';
import { DiversityPage } from './pages/DiversityPage';
import { IssuePrPage } from './pages/IssuePrPage';
import { DashboardLayout } from './components/DashboardLayout';
import { Button } from '@/components/ui/button';

function DashboardRoutes() {
  const { match } = useRouter();

  switch (match.name) {
    case 'runs':
      return <RunsPage />;
    case 'run-detail':
      return <RunDetailPage runId={match.params.runId} />;
    case 'task-detail':
      return <TaskDetailPage runId={match.params.runId} taskId={match.params.taskId} />;
    case 'compare':
      return (
        <CompareRunsPage
          initialRunA={match.params.runA}
          initialRunB={match.params.runB}
        />
      );
    case 'diversity':
      return <DiversityPage initialRunId={match.params.runId} />;
    case 'issue-pr':
      return <IssuePrPage />;
    default:
      return (
        <DashboardLayout title="Page Not Found">
          <div className="flex flex-col items-center justify-center py-16 gap-4 text-center">
            <h2 className="font-heading text-xl font-bold text-foreground">404 — Screen Not Found</h2>
            <p className="text-sm text-muted-foreground max-w-sm">
              The requested dashboard route <code className="font-mono text-xs">{match.pathname}</code> does not exist.
            </p>
            <Button
              render={
                <Link
                  href="/dashboard/runs"
                  className="px-4 py-2 bg-secondary text-secondary-foreground rounded-md text-sm font-medium hover:opacity-90"
                >
                  Back to Runs
                </Link>
              }
            >
              Back to Runs
            </Button>
          </div>
        </DashboardLayout>
      );
  }
}

export function DashboardApp() {
  return (
    <RouterProvider>
      <GitHubAuthProvider>
        <DashboardRoutes />
      </GitHubAuthProvider>
    </RouterProvider>
  );
}

export default DashboardApp;
