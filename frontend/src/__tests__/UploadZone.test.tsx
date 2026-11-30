import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import React from 'react';
import { UploadZone } from '../components/upload/UploadZone';
import { AuthContext } from '../context/AuthContext';
import { INSTITUTIONAL_USERS } from '../context/AuthContext';

describe('UploadZone Component', () => {
  const mockSuccess = vi.fn();

  it('renders upload form for authorized Admin role', () => {
    const adminUser = INSTITUTIONAL_USERS[0];
    render(
      <AuthContext.Provider
        value={{
          currentUser: adminUser,
          switchUser: vi.fn(),
          availableUsers: INSTITUTIONAL_USERS,
          canUpload: true,
          canReview: true,
          canManageTags: true,
          isAuditor: false,
          canManageProperties: true,
          canEditLineageAndEncumbrance: true,
          canResolveReconciliation: true,
          canGenerateReport: true,
          canApproveReport: true,
        }}
      >
        <UploadZone onUploadSuccess={mockSuccess} />
      </AuthContext.Provider>
    );

    expect(screen.getByText('Ingest Land Record Document')).toBeInTheDocument();
    expect(screen.getByText(/Drag & drop original land record scan/i)).toBeInTheDocument();
    expect(screen.getByText(/Patta Chitta/i)).toBeInTheDocument();
  });

  it('shows policy restriction banner for unauthorized Auditor role', () => {
    const auditorUser = INSTITUTIONAL_USERS[3];
    render(
      <AuthContext.Provider
        value={{
          currentUser: auditorUser,
          switchUser: vi.fn(),
          availableUsers: INSTITUTIONAL_USERS,
          canUpload: false,
          canReview: false,
          canManageTags: false,
          isAuditor: true,
          canManageProperties: false,
          canEditLineageAndEncumbrance: false,
          canResolveReconciliation: false,
          canGenerateReport: false,
          canApproveReport: false,
        }}
      >
        <UploadZone onUploadSuccess={mockSuccess} />
      </AuthContext.Provider>
    );

    expect(screen.getByText('Upload Restricted by Policy')).toBeInTheDocument();
    expect(screen.getByText(/AUDITOR/i)).toBeInTheDocument();
    expect(screen.queryByText(/Drag & drop original land record scan/i)).not.toBeInTheDocument();
  });
});
