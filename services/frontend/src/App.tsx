/**
 * Main App component with routing
 */
import { BrowserRouter, Routes, Route, Navigate, Outlet } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import { ProjectProvider } from './contexts/ProjectContext';
import { ImageCacheProvider } from './contexts/ImageCacheContext';
import { ProtectedRoute } from './components/ProtectedRoute';
import { RequireProjectAdmin } from './components/RequireProjectAdmin';
import { RequireServerAdmin } from './components/RequireServerAdmin';
import ErrorBoundary from './components/ErrorBoundary';
import { AppLayout } from './components/layout/AppLayout';
import { Toaster } from './components/ui/Toaster';

// Pages
import { Login } from './pages/Login';
import { Register } from './pages/Register';
import { VerifyEmail } from './pages/VerifyEmail';
import { ForgotPassword } from './pages/ForgotPassword';
import { ResetPassword } from './pages/ResetPassword';
import { DashboardLayout } from './pages/dashboard/DashboardLayout';
import { DashboardOverview } from './pages/dashboard/DashboardOverview';
import { DashboardExplore } from './pages/dashboard/DashboardExplore';
import { CamerasPage } from './pages/CamerasPage';
import { ServicePage } from './pages/ServicePage';
import { DeploymentsPage } from './pages/DeploymentsPage';
import { SitesPage } from './pages/SitesPage';
import { ImagesPage } from './pages/ImagesPage';
import { LiveFeedPage } from './pages/LiveFeedPage';
import { NotificationsPage } from './pages/NotificationsPage';
import { ExportsPage } from './pages/ExportsPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { AboutPage } from './pages/AboutPage';
import { AccountPage } from './pages/AccountPage';
import { ProjectsPage } from './pages/ProjectsPage';
import { ServerAdminManagementPage } from './pages/server/ServerAdminManagementPage';
import { FileManagementPage } from './pages/server/FileManagementPage';
import { ServerSettingsPage } from './pages/server/ServerSettingsPage';
import { HealthPage } from './pages/server/HealthPage';
import { ServerApiKeysPage } from './pages/server/ServerApiKeysPage';
import { ServerActivityLogPage } from './pages/server/ServerActivityLogPage';
import { ActivityLogPage } from './pages/ActivityLogPage';
import { ApiKeysPage } from './pages/ApiKeysPage';
import { ProjectUsersPage } from './pages/ProjectUsersPage';
import { ProjectSettingsPage } from './pages/admin/ProjectSettingsPage';
import { ManageImagesPage } from './pages/admin/ManageImagesPage';
import { BulkUploadPage } from './pages/admin/BulkUploadPage';
import { EarthRangerPage } from './pages/integrations/EarthRangerPage';
import { SensingCluesPage } from './pages/integrations/SensingCluesPage';
import { WildlifeNLPage } from './pages/integrations/WildlifeNLPage';
import { NaiveOccupancyPage } from './pages/insights/NaiveOccupancyPage';
import { InsightsMapPage } from './pages/insights/MapPage';
import { ConfusionMatrixPage } from './pages/insights/ConfusionMatrixPage';
import { PerClassPerformancePage } from './pages/insights/PerClassPerformancePage';
import { ActivityOverlapPage } from './pages/insights/ActivityOverlapPage';
import { GroupSizePage } from './pages/insights/GroupSizePage';
import { DeploymentTimelinePage } from './pages/insights/DeploymentTimelinePage';
import { TrendPage } from './pages/insights/TrendPage';

function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <AuthProvider>
          <ProjectProvider>
            <ImageCacheProvider>
            <Toaster>
            <Routes>
              {/* Public routes */}
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
              <Route path="/verify-email" element={<VerifyEmail />} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              <Route path="/reset-password" element={<ResetPassword />} />

              {/* Projects overview */}
              <Route
                path="/projects"
                element={
                  <ProtectedRoute>
                    <ProjectsPage />
                  </ProtectedRoute>
                }
              />

              {/* Server administration pages (superuser only) */}
              <Route
                path="/server/server-admin-management"
                element={
                  <ProtectedRoute>
                    <RequireServerAdmin><ServerAdminManagementPage /></RequireServerAdmin>
                  </ProtectedRoute>
                }
              />
              {/* Aliases for backwards compatibility */}
              <Route
                path="/server/user-assignment"
                element={<Navigate to="/server/server-admin-management" replace />}
              />
              <Route
                path="/admin/users"
                element={<Navigate to="/server/server-admin-management" replace />}
              />
              <Route
                path="/server/file-management"
                element={
                  <ProtectedRoute>
                    <RequireServerAdmin><FileManagementPage /></RequireServerAdmin>
                  </ProtectedRoute>
                }
              />
              <Route
                path="/server/settings"
                element={
                  <ProtectedRoute>
                    <RequireServerAdmin><ServerSettingsPage /></RequireServerAdmin>
                  </ProtectedRoute>
                }
              />
              {/* Redirect old Telegram config URL */}
              <Route
                path="/server/telegram-config"
                element={<Navigate to="/server/settings" replace />}
              />
              <Route
                path="/server/health"
                element={
                  <ProtectedRoute>
                    <RequireServerAdmin><HealthPage /></RequireServerAdmin>
                  </ProtectedRoute>
                }
              />
              <Route
                path="/server/api-keys"
                element={
                  <ProtectedRoute>
                    <RequireServerAdmin><ServerApiKeysPage /></RequireServerAdmin>
                  </ProtectedRoute>
                }
              />
              <Route
                path="/server/activity"
                element={
                  <ProtectedRoute>
                    <RequireServerAdmin><ServerActivityLogPage /></RequireServerAdmin>
                  </ProtectedRoute>
                }
              />
<Route
                path="/account"
                element={
                  <ProtectedRoute>
                    <AccountPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/about"
                element={
                  <ProtectedRoute>
                    <AboutPage />
                  </ProtectedRoute>
                }
              />
              {/* Project-specific routes with sidebar */}
              <Route
                path="/projects/:projectId"
                element={
                  <ProtectedRoute>
                    <AppLayout>
                      <Outlet />
                    </AppLayout>
                  </ProtectedRoute>
                }
              >
                {/* Default redirect to dashboard */}
                <Route index element={<Navigate to="dashboard" replace />} />
                {/* Dashboard is two tabs sharing one header, so it is the one
                    nested route here. Overview keeps the plain /dashboard path
                    so existing links and bookmarks stay valid. */}
                <Route path="dashboard" element={<DashboardLayout />}>
                  <Route index element={<DashboardOverview />} />
                  <Route path="explore" element={<DashboardExplore />} />
                </Route>
                <Route path="cameras" element={<CamerasPage />} />
                <Route path="deployments" element={<DeploymentsPage />} />
                <Route path="moves" element={<Navigate to="../deployments" replace />} />
                <Route path="service" element={<ServicePage />} />
                <Route path="sites" element={<SitesPage />} />
                <Route path="images" element={<ImagesPage />} />
                <Route path="live-feed" element={<LiveFeedPage />} />
                {/* Legacy single-page routes redirect into Insights so old
                    bookmarks keep working. The old combined performance page
                    now lands on the confusion matrix. */}
                <Route path="map" element={<Navigate to="../insights/map" replace />} />
                <Route path="performance" element={<Navigate to="../insights/confusion-matrix" replace />} />
                {/* Insights section */}
                <Route path="insights" element={<Navigate to="insights/naive-occupancy" replace />} />
                <Route path="insights/naive-occupancy" element={<NaiveOccupancyPage />} />
                <Route path="insights/activity-overlap" element={<ActivityOverlapPage />} />
                <Route path="insights/group-size" element={<GroupSizePage />} />
                <Route path="insights/deployment-timeline" element={<DeploymentTimelinePage />} />
                <Route path="insights/trend" element={<TrendPage />} />
                <Route path="insights/map" element={<InsightsMapPage />} />
                <Route path="insights/confusion-matrix" element={<ConfusionMatrixPage />} />
                <Route path="insights/per-class-performance" element={<PerClassPerformancePage />} />
                <Route path="insights/performance" element={<Navigate to="../insights/confusion-matrix" replace />} />
                <Route path="notifications" element={<NotificationsPage />} />
                <Route path="exports" element={<ExportsPage />} />
                <Route path="documents" element={<DocumentsPage />} />
                <Route path="settings" element={<RequireProjectAdmin><ProjectSettingsPage /></RequireProjectAdmin>} />
                <Route path="users" element={<RequireProjectAdmin><ProjectUsersPage /></RequireProjectAdmin>} />
                <Route path="manage-images" element={<RequireProjectAdmin><ManageImagesPage /></RequireProjectAdmin>} />
                <Route path="bulk-upload" element={<RequireProjectAdmin><BulkUploadPage /></RequireProjectAdmin>} />
                <Route path="integrations/earthranger" element={<RequireProjectAdmin><EarthRangerPage /></RequireProjectAdmin>} />
                <Route path="integrations/sensingclues" element={<RequireProjectAdmin><SensingCluesPage /></RequireProjectAdmin>} />
                <Route path="integrations/wildlifenl" element={<RequireProjectAdmin><WildlifeNLPage /></RequireProjectAdmin>} />
                <Route path="api-keys" element={<RequireProjectAdmin><ApiKeysPage /></RequireProjectAdmin>} />
                <Route path="activity" element={<RequireProjectAdmin><ActivityLogPage /></RequireProjectAdmin>} />
              </Route>

              {/* Redirect root to projects */}
              <Route path="/" element={<Navigate to="/projects" replace />} />

              {/* 404 - redirect to projects */}
              <Route path="*" element={<Navigate to="/projects" replace />} />
            </Routes>
            </Toaster>
            </ImageCacheProvider>
          </ProjectProvider>
        </AuthProvider>
      </BrowserRouter>
    </ErrorBoundary>
  );
}

export default App;
