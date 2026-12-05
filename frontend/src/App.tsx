import * as React from 'react';
import './App.css';
import { DashboardApp } from '@/features/task-factory/DashboardApp';
import { LandingPage } from '@/features/landing/LandingPage';

function App() {
  const [pathname, setPathname] = React.useState<string>(() =>
    typeof window !== 'undefined' ? window.location.pathname : '/'
  );

  React.useEffect(() => {
    const handlePopState = () => {
      setPathname(window.location.pathname);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  const openDashboard = React.useCallback(() => {
    window.history.pushState(null, '', '/dashboard/runs');
    setPathname('/dashboard/runs');
    window.scrollTo(0, 0);
  }, []);

  // If path is under /dashboard, render the Task Factory Dashboard application
  if (pathname.startsWith('/dashboard')) {
    return <DashboardApp />;
  }

  return <LandingPage onOpenDashboard={openDashboard} />;
}

export default App;
