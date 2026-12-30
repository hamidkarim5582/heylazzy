// The main menu, with the connection status below it.
import type { AgentStatus } from '../shared/agentStatus';
import { APP_NAME } from '../shared/appInfo';
import { strings } from '../shared/strings';
import { StatusBadge } from './StatusBadge';

const ICONS = {
  home: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z',
  history: 'M12 7v5l3 2M21 12a9 9 0 1 1-18 0a9 9 0 0 1 18 0',
  settings:
    'M4 7h9M19 7h1M4 17h1M11 17h9M13 7a3 3 0 1 0 6 0a3 3 0 1 0-6 0M5 17a3 3 0 1 0 6 0a3 3 0 1 0-6 0',
  developer: 'M8 8l-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14',
} as const;

export type Page = keyof typeof ICONS;
const PAGES: readonly Page[] = ['home', 'history', 'settings', 'developer'];

interface SidebarProps {
  page: Page;
  onPage: (page: Page) => void;
  status: AgentStatus;
  developer: boolean;
}

export function Sidebar({ page, onPage, status, developer }: SidebarProps) {
  return (
    <nav className="glass sidebar" aria-label={strings.nav.label}>
      <div className="brand">
        <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">
          <rect width="32" height="32" rx="10" fill="#38a3e8" />
          <path d="M11 8 L11 23 L15 19.5 L18 25.5 L20.8 24.2 L18 18.3 L23 18 Z" fill="#fff" />
        </svg>
        <span>{APP_NAME}</span>
      </div>
      {PAGES.filter((name) => developer || name !== 'developer').map((name) => (
        <button
          key={name}
          type="button"
          className="nav"
          aria-current={page === name ? 'page' : undefined}
          onClick={() => {
            onPage(name);
          }}
        >
          <svg className="line-icon" width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            <path d={ICONS[name]} />
          </svg>
          <span>{strings.nav[name]}</span>
        </button>
      ))}
      <StatusBadge status={status} />
    </nav>
  );
}
