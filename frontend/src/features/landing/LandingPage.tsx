import { Navbar } from './components/Navbar';
import { HeroSection } from './components/HeroSection';
import { ProblemSection } from './components/ProblemSection';
import { CapabilitiesBento } from './components/CapabilitiesBento';
import { ArchitectureSection } from './components/ArchitectureSection';
import { HowItWorksSection } from './components/HowItWorksSection';
import { ShowcaseSection } from './components/ShowcaseSection';
import { FaqSection } from './components/FaqSection';
import { FinalCtaAndFooter } from './components/FinalCtaAndFooter';

interface LandingPageProps {
  onOpenDashboard: () => void;
}

export function LandingPage({ onOpenDashboard }: LandingPageProps) {
  return (
    <div className="min-h-dvh w-full overflow-x-clip bg-background text-foreground antialiased">
      <Navbar onOpenDashboard={onOpenDashboard} />
      <main>
        <HeroSection onOpenDashboard={onOpenDashboard} />
        <ProblemSection />
        <CapabilitiesBento />
        <ArchitectureSection />
        <HowItWorksSection />
        <ShowcaseSection onOpenDashboard={onOpenDashboard} />
        <FaqSection />
      </main>
      <FinalCtaAndFooter onOpenDashboard={onOpenDashboard} />
    </div>
  );
}
