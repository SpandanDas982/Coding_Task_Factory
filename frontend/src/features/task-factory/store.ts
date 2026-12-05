import { create } from 'zustand';
import {
  listRuns,
  getRun,
  listTasks,
  getTask,
  compareRuns,
  getDiversity,
  type RunResponse,
  type TasksResponse,
  type TaskResponse,
  type DiffResponse,
  type DiversityResponse,
} from './index';

interface RunDetailEntry {
  run: RunResponse;
  tasks: TasksResponse;
}

interface TaskFactoryStore {
  runs: string[] | null;
  runSummaries: Record<string, RunResponse>;
  runDetails: Record<string, RunDetailEntry>;
  taskDetails: Record<string, TaskResponse>;
  compareDiffs: Record<string, DiffResponse>;
  diversity: Record<string, DiversityResponse>;

  fetchRuns: (force?: boolean) => Promise<string[]>;
  fetchRunSummary: (runId: string, force?: boolean) => Promise<RunResponse>;
  fetchRunDetail: (runId: string, force?: boolean) => Promise<RunDetailEntry>;
  fetchTaskDetail: (runId: string, taskId: string, force?: boolean) => Promise<TaskResponse>;
  fetchCompare: (runA: string, runB: string, force?: boolean) => Promise<DiffResponse>;
  fetchDiversity: (runId: string, force?: boolean) => Promise<DiversityResponse>;
  clearCache: () => void;
}

export const useTaskFactoryStore = create<TaskFactoryStore>((set, get) => ({
  runs: null,
  runSummaries: {},
  runDetails: {},
  taskDetails: {},
  compareDiffs: {},
  diversity: {},

  fetchRuns: async (force = false) => {
    const cached = get().runs;
    if (!force && cached !== null) return cached;
    const res = await listRuns();
    set({ runs: res.runs });
    return res.runs;
  },

  fetchRunSummary: async (runId, force = false) => {
    const cached = get().runSummaries[runId];
    if (!force && cached) return cached;
    const data = await getRun(runId);
    set((state) => ({
      runSummaries: { ...state.runSummaries, [runId]: data },
    }));
    return data;
  },

  fetchRunDetail: async (runId, force = false) => {
    const cached = get().runDetails[runId];
    if (!force && cached) return cached;
    const [run, tasks] = await Promise.all([getRun(runId), listTasks(runId)]);
    const entry = { run, tasks };
    set((state) => ({
      runDetails: { ...state.runDetails, [runId]: entry },
    }));
    return entry;
  },

  fetchTaskDetail: async (runId, taskId, force = false) => {
    const key = `${runId}::${taskId}`;
    const cached = get().taskDetails[key];
    if (!force && cached) return cached;
    const data = await getTask(runId, taskId);
    set((state) => ({
      taskDetails: { ...state.taskDetails, [key]: data },
    }));
    return data;
  },

  fetchCompare: async (runA, runB, force = false) => {
    const key = `${runA}::${runB}`;
    const cached = get().compareDiffs[key];
    if (!force && cached) return cached;
    const data = await compareRuns(runA, runB);
    set((state) => ({
      compareDiffs: { ...state.compareDiffs, [key]: data },
    }));
    return data;
  },

  fetchDiversity: async (runId, force = false) => {
    const cached = get().diversity[runId];
    if (!force && cached) return cached;
    const data = await getDiversity(runId);
    set((state) => ({
      diversity: { ...state.diversity, [runId]: data },
    }));
    return data;
  },

  clearCache: () =>
    set({
      runs: null,
      runSummaries: {},
      runDetails: {},
      taskDetails: {},
      compareDiffs: {},
      diversity: {},
    }),
}));
