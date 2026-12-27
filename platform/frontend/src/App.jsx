import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useParams } from 'react-router';

import { AuthProvider } from './auth/AuthContext';
import { AnonymousOnly, RequireRole, RequireSession } from './auth/routes';
import { AppLayout } from './components/AppLayout';
import { ConnectionLayer } from './components/ConnectionLayer';
import { HomePage } from './pages/HomePage';
import { LoginPage } from './pages/LoginPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { WelcomePage } from './pages/WelcomePage';
import { Providers } from './Providers';

// Pages most visits never open load on demand (their own chunks).
const ActivatePage = lazy(() =>
  import('./pages/ActivatePage').then((module) => ({ default: module.ActivatePage })),
);
const ProfilePage = lazy(() =>
  import('./pages/ProfilePage').then((module) => ({ default: module.ProfilePage })),
);
const AccessPage = lazy(() =>
  import('./pages/AccessPage').then((module) => ({ default: module.AccessPage })),
);
const UsersPage = lazy(() =>
  import('./pages/UsersPage').then((module) => ({ default: module.UsersPage })),
);
const DevicePage = lazy(() =>
  import('./pages/DevicePage').then((module) => ({ default: module.DevicePage })),
);
const HistoryPage = lazy(() =>
  import('./pages/HistoryPage').then((module) => ({ default: module.HistoryPage })),
);
const DevicesPage = lazy(() =>
  import('./pages/DevicesPage').then((module) => ({ default: module.DevicesPage })),
);
const FirmwarePage = lazy(() =>
  import('./pages/FirmwarePage').then((module) => ({ default: module.FirmwarePage })),
);
const SettingsPage = lazy(() =>
  import('./pages/SettingsPage').then((module) => ({ default: module.SettingsPage })),
);

// Old admin URL of a device (bookmarks, emails): its administration is now on the device page.
function ToDevicePage() {
  const { id } = useParams();
  return <Navigate to={`/devices/${id}`} replace />;
}

export function AppRoutes() {
  return (
    <AuthProvider>
      {/* Above every page, the sign-in and the cold start: the platform cannot be reached. */}
      <ConnectionLayer />
      <Routes>
        <Route element={<AnonymousOnly />}>
          <Route path="/login" element={<LoginPage />} />
        </Route>
        <Route
          path="/activate"
          element={
            <Suspense fallback={null}>
              <ActivatePage />
            </Suspense>
          }
        />
        <Route element={<RequireSession />}>
          <Route path="/welcome" element={<WelcomePage />} />
          <Route element={<AppLayout />}>
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/admin/users" element={<Navigate to="/settings/users" replace />} />
            <Route path="/admin/devices" element={<Navigate to="/devices" replace />} />
            <Route path="/admin/devices/:id" element={<ToDevicePage />} />
            <Route path="/admin/firmware" element={<Navigate to="/devices/firmware" replace />} />
            <Route element={<RequireRole min="admin" />}>
              <Route path="/settings/users" element={<UsersPage />} />
              <Route path="/settings/access" element={<AccessPage />} />
              <Route path="/devices/firmware" element={<FirmwarePage />} />
            </Route>
            <Route index element={<HomePage />} />
            <Route path="/devices" element={<DevicesPage />} />
            <Route path="/devices/:id" element={<DevicePage />} />
            <Route path="/devices/:id/history" element={<HistoryPage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </AuthProvider>
  );
}

export default function App() {
  return (
    <Providers>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </Providers>
  );
}
