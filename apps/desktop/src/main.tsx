// Renderer entry point.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { Overlay } from './components/Overlay';
import { APP_NAME } from './shared/appInfo';
import './styles.css';

const container = document.getElementById('root');
if (!container) throw new Error('missing #root element');

// The same page serves both windows; the main process opens the overlay with #overlay.
const isOverlay = window.location.hash === '#overlay';
if (isOverlay) document.body.classList.add('overlay-body');

document.title = APP_NAME;
createRoot(container).render(
  <StrictMode>
    {isOverlay ? <Overlay api={window.heylazzy} /> : <App api={window.heylazzy} />}
  </StrictMode>,
);
