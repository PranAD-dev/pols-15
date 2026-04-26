import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import './index.css';
import Landing from './pages/Landing';
import Run from './pages/Run';
import Results from './pages/Results';
import Post from './pages/Post';
import Dashboard from './pages/Dashboard';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/run" element={<Run />} />
        <Route path="/results/:sessionId" element={<Results />} />
        <Route path="/post/:sessionId" element={<Post />} />
        <Route path="/dashboard/:sessionId" element={<Dashboard />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>
);
