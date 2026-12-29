// Shows whether the desktop app is connected to the local agent.
import type { AgentStatus } from '../shared/agentStatus';
import { strings } from '../shared/strings';

const HINTS: Partial<Record<AgentStatus, string>> = strings.agentHint;

export function StatusBadge({ status }: { status: AgentStatus }) {
  const hint = HINTS[status];
  return (
    <div className={`status status-${status}`} role="status">
      <span className="status-dot" aria-hidden="true" />
      <span>{strings.agentStatus[status]}</span>
      {hint && <p className="status-hint">{hint}</p>}
    </div>
  );
}
