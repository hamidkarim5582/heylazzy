// Shows whether the desktop app is connected to the local agent.
import type { AgentStatus } from '../shared/agentStatus';
import { strings } from '../shared/strings';

export function StatusBadge({ status }: { status: AgentStatus }) {
  return (
    <div className={`status status-${status}`} role="status">
      <span className="status-dot" aria-hidden="true" />
      <span>{strings.agentStatus[status]}</span>
      {status === 'disconnected' && <p className="status-hint">{strings.agentStartHint}</p>}
    </div>
  );
}
