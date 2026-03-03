import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Layout from './components/Layout';
import BrandsPage from './pages/BrandsPage';
import BrandDetailPage from './pages/BrandDetailPage';
import ProjectPage from './pages/ProjectPage';
import VideoPage from './pages/VideoPage';
import CreditsPage from './pages/CreditsPage';
import SessionPage from './pages/SessionPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, retry: 1 },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Layout />}>
            <Route index element={<BrandsPage />} />
            <Route path="brands/:brandId" element={<BrandDetailPage />} />
            <Route path="projects/:projectId" element={<ProjectPage />} />
            <Route path="videos/:videoId" element={<VideoPage />} />
            <Route path="credits" element={<CreditsPage />} />
            <Route path="sessions/:sessionId" element={<SessionPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}