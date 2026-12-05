const STEPS = [
  {
    num: '01',
    title: 'Connect a Repository',
    description: 'Select a repository and its pinned source revision.',
    meta: 'git checkout 811910ccf6ee',
  },
  {
    num: '02',
    title: 'Generate Coding Tasks',
    description: 'Create restoration or feature implementation challenges with specifications and tests.',
    meta: 'Type A (Restore) · Type B (Feature)',
  },
  {
    num: '03',
    title: 'Validate Everything',
    description: 'Execute solutions in isolated environments and apply the relevant validation gates and adversarial checks.',
    meta: 'Docker sandbox · G1–G7 + Arena',
  },
  {
    num: '04',
    title: 'Inspect the Evidence',
    description: 'Explore task passports, model evaluation results, artifacts and replay comparisons.',
    meta: 'passport.json · 0.0s replay',
  },
];

export function HowItWorksSection() {
  return (
    <section
      id="how-it-works"
      className="mx-auto max-w-6xl px-4 sm:px-6 py-20 border-t border-border/60"
    >
      <div className="max-w-2xl space-y-3 mb-12">
        <p className="font-mono text-[11px] tracking-[0.16em] uppercase text-muted-foreground">
          How It Works
        </p>
        <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground">
          From source code to verifiable evidence.
        </h2>
      </div>

      <div className="relative pl-6 sm:pl-8 border-l border-border space-y-10">
        {STEPS.map((step) => (
          <div key={step.num} className="relative">
            <span
              aria-hidden="true"
              className="absolute -left-[31px] sm:-left-[39px] top-1 flex h-4 w-4 items-center justify-center rounded-full border border-secondary/50 bg-background"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-secondary" />
            </span>

            <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2">
              <div className="space-y-1.5 max-w-xl">
                <div className="flex items-center gap-3">
                  <span className="font-mono text-xs text-secondary tabular-nums">
                    {step.num}
                  </span>
                  <h3 className="text-lg font-medium text-foreground">
                    {step.title}
                  </h3>
                </div>
                <p className="text-sm text-muted-foreground leading-relaxed">
                  {step.description}
                </p>
              </div>
              <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                {step.meta}
              </span>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
