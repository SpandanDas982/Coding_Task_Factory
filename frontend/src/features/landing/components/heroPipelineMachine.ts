export type Scenario = 'accepted' | 'rejected';

export type StageId = 'repo' | 'factory' | 'sandbox' | 'gates' | 'passport' | 'harbor';

export type Phase =
  | 'repo'
  | 'factory'
  | 'sandbox'
  | 'gate'
  | 'passport'
  | 'harbor'
  | 'terminal_hold';

export interface HeroPipelineState {
  scenario: Scenario;
  phase: Phase;
  gateIndex: number; // -1 before gates, 0..6 for G1..G7
  failedGateIndex: number; // gate index where rejected scenario stops (default 0 = G1)
  holdTicks: number;
}

export const GATE_COUNT = 7;

export function createInitialPipelineState(
  scenario: Scenario = 'accepted',
  reducedMotion = false,
): HeroPipelineState {
  if (reducedMotion) {
    return {
      scenario: 'accepted',
      phase: 'terminal_hold',
      gateIndex: GATE_COUNT - 1,
      failedGateIndex: 0,
      holdTicks: 0,
    };
  }
  return {
    scenario,
    phase: 'repo',
    gateIndex: -1,
    failedGateIndex: 0,
    holdTicks: 0,
  };
}

export function nextPipelineState(state: HeroPipelineState): HeroPipelineState {
  switch (state.phase) {
    case 'repo':
      return { ...state, phase: 'factory', gateIndex: -1, holdTicks: 0 };
    case 'factory':
      return { ...state, phase: 'sandbox', gateIndex: -1, holdTicks: 0 };
    case 'sandbox':
      return { ...state, phase: 'gate', gateIndex: 0, holdTicks: 0 };
    case 'gate': {
      if (state.scenario === 'rejected' && state.gateIndex === state.failedGateIndex) {
        return { ...state, phase: 'terminal_hold', holdTicks: 0 };
      }
      if (state.gateIndex < GATE_COUNT - 1) {
        return { ...state, gateIndex: state.gateIndex + 1 };
      }
      return { ...state, phase: 'passport', holdTicks: 0 };
    }
    case 'passport':
      return { ...state, phase: 'harbor', holdTicks: 0 };
    case 'harbor':
      return { ...state, phase: 'terminal_hold', holdTicks: 0 };
    case 'terminal_hold': {
      if (state.holdTicks < 1) {
        return { ...state, holdTicks: state.holdTicks + 1 };
      }
      const nextScenario: Scenario = state.scenario === 'accepted' ? 'rejected' : 'accepted';
      return createInitialPipelineState(nextScenario, false);
    }
  }
}

export function selectPipelineStage(
  state: HeroPipelineState,
  stageId: StageId,
): HeroPipelineState {
  switch (stageId) {
    case 'repo':
      return { ...state, phase: 'repo', gateIndex: -1, holdTicks: 0 };
    case 'factory':
      return { ...state, phase: 'factory', gateIndex: -1, holdTicks: 0 };
    case 'sandbox':
      return { ...state, phase: 'sandbox', gateIndex: -1, holdTicks: 0 };
    case 'gates':
      return { ...state, phase: 'gate', gateIndex: 0, holdTicks: 0 };
    case 'passport':
      return { ...state, scenario: 'accepted', phase: 'passport', gateIndex: GATE_COUNT - 1, holdTicks: 0 };
    case 'harbor':
      return { ...state, scenario: 'accepted', phase: 'harbor', gateIndex: GATE_COUNT - 1, holdTicks: 0 };
  }
}

export type NodeVisualStatus = 'running' | 'verified' | 'failed' | 'skipped' | 'queued';

export function getNodeStatus(state: HeroPipelineState, stageId: StageId): NodeVisualStatus {
  const order: Record<StageId, number> = {
    repo: 0,
    factory: 1,
    sandbox: 2,
    gates: 3,
    passport: 4,
    harbor: 5,
  };
  const phaseOrder: Record<Phase, number> = {
    repo: 0,
    factory: 1,
    sandbox: 2,
    gate: 3,
    passport: 4,
    harbor: 5,
    terminal_hold: 6,
  };

  const cur = phaseOrder[state.phase];
  const target = order[stageId];

  if (state.scenario === 'rejected' && state.phase === 'terminal_hold') {
    if (target < 3) return 'verified';
    if (target === 3) return 'failed';
    return 'skipped';
  }

  if (cur === target) return 'running';
  if (cur > target) return 'verified';
  return 'queued';
}

export type GateVisualStatus = 'running' | 'passed' | 'failed' | 'queued';

export function getGateStatus(state: HeroPipelineState, idx: number): GateVisualStatus {
  if (state.phase === 'repo' || state.phase === 'factory' || state.phase === 'sandbox') {
    return 'queued';
  }
  if (state.phase === 'gate') {
    if (idx < state.gateIndex) return 'passed';
    if (idx === state.gateIndex) {
      return state.scenario === 'rejected' && idx === state.failedGateIndex ? 'failed' : 'running';
    }
    return 'queued';
  }
  // passport, harbor, or terminal_hold
  if (state.scenario === 'rejected') {
    if (idx < state.failedGateIndex) return 'passed';
    if (idx === state.failedGateIndex) return 'failed';
    return 'queued';
  }
  return 'passed';
}
