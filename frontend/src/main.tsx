import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';

import { AppRoutes } from './app/routes';
import { PageMetaProvider } from './app/pageMeta';
import { ToastProvider } from './components/ui/Toast';
import './styles/global.css';

const container = document.getElementById('root');
if (!container) {
  throw new Error('Root element #root was not found in index.html.');
}

createRoot(container).render(
  <StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <PageMetaProvider>
          <AppRoutes />
        </PageMetaProvider>
      </ToastProvider>
    </BrowserRouter>
  </StrictMode>,
);
