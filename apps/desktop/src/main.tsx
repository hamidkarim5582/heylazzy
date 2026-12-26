// Renderer entry point.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { APP_NAME } from './shared/appInfo';
import './styles.css';

const container = document.getElementById('root');
if (!container) throw new Error('missing #root element');

document.title = APP_NAME;
createRoot(container).render(
  <StrictMode>
    <App api={window.heylazzy} />
  </StrictMode>,
);
