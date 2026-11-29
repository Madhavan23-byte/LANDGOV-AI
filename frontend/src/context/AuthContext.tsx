/**
 * LandGov AI — Authentication & Role-Based Access Control Context.
 *
 * Provides institutional role switching and client-side authorization checks.
 * Synchronizes selected identity with api.setUserId() to populate X-User-Id header.
 * Backend authorization remains strictly authoritative.
 */

import React, { createContext, useContext, useEffect, useState } from 'react';
import { api } from '../services/api';
import { User, UserRole } from '../types/api';

// Canonical institutional users matching backend database seeds
export interface InstitutionalUser extends User {
  password?: string;
}

export const INSTITUTIONAL_USERS: InstitutionalUser[] = [
  {
    id: '11111111-1111-1111-1111-111111111111',
    username: 'admin',
    password: 'Admin@LandGov2026!',
    email: 'admin@landgov.internal',
    full_name: 'Dr. R. Ramanathan, IAS (Admin)',
    role: 'ADMIN',
    department: 'Central Land Governance Directorate',
    is_active: true,
  },
  {
    id: '22222222-2222-2222-2222-222222222222',
    username: 'revenue_officer',
    password: 'Officer@LandGov2026!',
    email: 'officer@landgov.internal',
    full_name: 'S. Vijayalakshmi, DRO',
    role: 'REVENUE_OFFICER',
    department: 'District Revenue Office, Tambaram',
    is_active: true,
  },
  {
    id: '33333333-3333-3333-3333-333333333333',
    username: 'reviewer',
    password: 'Reviewer@LandGov2026!',
    email: 'reviewer@landgov.internal',
    full_name: 'M. Senthil Kumar (Certified Reviewer)',
    role: 'REVIEWER',
    department: 'Survey and Land Settlement Wing',
    is_active: true,
  },
  {
    id: '44444444-4444-4444-4444-444444444444',
    username: 'auditor',
    password: 'Auditor@LandGov2026!',
    email: 'auditor@landgov.internal',
    full_name: 'K. Anjali (State Land Auditor)',
    role: 'AUDITOR',
    department: 'Statutory Vigilance & Audit Bureau',
    is_active: true,
  },
];

interface AuthContextType {
  currentUser: User;
  switchUser: (user: User) => void;
  availableUsers: User[];
  canUpload: boolean;
  canReview: boolean;
  canManageTags: boolean;
  isAuditor: boolean;
}

export const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [currentUser, setCurrentUser] = useState<User>(() => {
    const saved = localStorage.getItem('landgov_active_user');
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        const match = INSTITUTIONAL_USERS.find((u) => u.id === parsed.id);
        if (match) return match;
      } catch {
        // fallback
      }
    }
    return INSTITUTIONAL_USERS[0]; // default ADMIN
  });

  useEffect(() => {
    api.setUserId(currentUser.id);
    localStorage.setItem('landgov_active_user', JSON.stringify(currentUser));

    // Attempt cryptographic token acquisition from backend if login method is available
    const match = INSTITUTIONAL_USERS.find((u) => u.id === currentUser.id);
    if (match && match.password && typeof api.login === 'function') {
      api.login(match.username, match.password).catch(() => {
        // In offline/test mocked mode, keep local user state
      });
    }
  }, [currentUser]);

  const switchUser = (user: User) => {
    setCurrentUser(user);
  };

  const role: UserRole = currentUser.role;
  const canUpload = role === 'ADMIN' || role === 'REVENUE_OFFICER';
  const canReview = role === 'ADMIN' || role === 'REVENUE_OFFICER' || role === 'REVIEWER';
  const canManageTags = role === 'ADMIN' || role === 'REVENUE_OFFICER' || role === 'REVIEWER';
  const isAuditor = role === 'AUDITOR';

  return (
    <AuthContext.Provider
      value={{
        currentUser,
        switchUser,
        availableUsers: INSTITUTIONAL_USERS,
        canUpload,
        canReview,
        canManageTags,
        isAuditor,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
