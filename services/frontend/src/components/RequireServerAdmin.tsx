/**
 * Route guard for pages only a server admin may open. Goes inside
 * ProtectedRoute, which waits until the user is known.
 */
import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

export const RequireServerAdmin: React.FC<{ children: React.ReactNode }> = ({ children }) =>
  useAuth().user?.is_superuser ? <>{children}</> : <Navigate to="/projects" replace />;
