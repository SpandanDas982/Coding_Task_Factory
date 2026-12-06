import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createInitialPipelineState,
  getGateStatus,
  getNodeStatus,
  nextPipelineState,
  selectPipelineStage,
} from './heroPipelineMachine.ts';

test('accepted scenario advances sequentially through G1-G7, Passport, Harbor, and terminal_hold', () => {
  let s = createInitialPipelineState('accepted', false);
  assert.equal(s.phase, 'repo');
  assert.equal(getNodeStatus(s, 'repo'), 'running');
  assert.equal(getGateStatus(s, 0), 'queued');

  s = nextPipelineState(s); // factory
  assert.equal(s.phase, 'factory');
  assert.equal(getNodeStatus(s, 'repo'), 'verified');
  assert.equal(getNodeStatus(s, 'factory'), 'running');

  s = nextPipelineState(s); // sandbox
  assert.equal(s.phase, 'sandbox');

  s = nextPipelineState(s); // gate G1
  assert.equal(s.phase, 'gate');
  assert.equal(s.gateIndex, 0);
  assert.equal(getNodeStatus(s, 'gates'), 'running');
  assert.equal(getGateStatus(s, 0), 'running');
  assert.equal(getGateStatus(s, 1), 'queued');

  for (let i = 1; i < 7; i++) {
    s = nextPipelineState(s);
    assert.equal(s.phase, 'gate');
    assert.equal(s.gateIndex, i);
    assert.equal(getNodeStatus(s, 'gates'), 'running');
    assert.equal(getGateStatus(s, i - 1), 'passed');
    assert.equal(getGateStatus(s, i), 'running');
  }

  s = nextPipelineState(s); // passport
  assert.equal(s.phase, 'passport');
  assert.equal(getNodeStatus(s, 'gates'), 'verified');
  assert.equal(getNodeStatus(s, 'passport'), 'running');
  assert.equal(getGateStatus(s, 6), 'passed');

  s = nextPipelineState(s); // harbor
  assert.equal(s.phase, 'harbor');
  assert.equal(getNodeStatus(s, 'passport'), 'verified');
  assert.equal(getNodeStatus(s, 'harbor'), 'running');

  s = nextPipelineState(s); // terminal_hold (tick 0)
  assert.equal(s.phase, 'terminal_hold');
  assert.equal(getNodeStatus(s, 'harbor'), 'verified');

  s = nextPipelineState(s); // terminal_hold (tick 1)
  assert.equal(s.phase, 'terminal_hold');
  assert.equal(s.holdTicks, 1);

  s = nextPipelineState(s); // resets to rejected
  assert.equal(s.scenario, 'rejected');
  assert.equal(s.phase, 'repo');
});

test('rejected scenario stops at failed gate, leaves subsequent gates queued, and skips Passport & Harbor', () => {
  let s = { ...createInitialPipelineState('rejected', false), failedGateIndex: 2 };
  s = nextPipelineState(s); // factory
  s = nextPipelineState(s); // sandbox
  s = nextPipelineState(s); // G1
  s = nextPipelineState(s); // G2
  s = nextPipelineState(s); // G3 (failedGateIndex=2)
  assert.equal(s.phase, 'gate');
  assert.equal(getGateStatus(s, 0), 'passed');
  assert.equal(getGateStatus(s, 1), 'passed');
  assert.equal(getGateStatus(s, 2), 'failed');
  assert.equal(getGateStatus(s, 3), 'queued');

  s = nextPipelineState(s); // stops directly at terminal_hold
  assert.equal(s.phase, 'terminal_hold');
  assert.equal(getNodeStatus(s, 'gates'), 'failed');
  assert.equal(getNodeStatus(s, 'passport'), 'skipped');
  assert.equal(getNodeStatus(s, 'harbor'), 'skipped');
  assert.equal(getGateStatus(s, 3), 'queued');

  s = nextPipelineState(s); // hold
  assert.equal(s.phase, 'terminal_hold');
  s = nextPipelineState(s); // resets to accepted
  assert.equal(s.scenario, 'accepted');
  assert.equal(s.phase, 'repo');
});

test('manual stage click and reduced-motion initial state behave deterministically', () => {
  const reduced = createInitialPipelineState('accepted', true);
  assert.equal(reduced.phase, 'terminal_hold');
  assert.equal(getNodeStatus(reduced, 'harbor'), 'verified');

  const jumped = selectPipelineStage(reduced, 'harbor');
  assert.equal(jumped.phase, 'harbor');
  assert.equal(getNodeStatus(jumped, 'harbor'), 'running');
});
