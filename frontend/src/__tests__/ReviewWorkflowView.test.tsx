import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import React from 'react';
import { ReviewWorkflowView } from '../components/review/ReviewWorkflowView';
import { AuthContext, INSTITUTIONAL_USERS } from '../context/AuthContext';

vi.mock('../services/api', () => ({
  api: {
    getDocument: vi.fn().mockResolvedValue({
      id: 'doc-1',
      original_filename: 'patta_chitta_142.pdf',
      document_type: 'PATTA_CHITTA',
      processing_status: 'PENDING_REVIEW',
      total_pages: 1,
      sha256_hash: 'hash-1234',
      file_size_bytes: 10240,
      created_at: '2026-11-29T10:00:00Z',
    }),
    getDocumentPages: vi.fn().mockResolvedValue({
      document_id: 'doc-1',
      total_pages: 1,
      pages: [
        {
          id: 'page-1',
          document_id: 'doc-1',
          page_number: 1,
          width_pixels: 595,
          height_pixels: 842,
          dpi: 300,
          raw_page_image_path: 'decomposed/p1.png',
        },
      ],
    }),
    getExtractedFields: vi.fn().mockResolvedValue({
      document_id: 'doc-1',
      total_fields: 1,
      fields: [
        {
          id: 'field-1',
          document_id: 'doc-1',
          page_id: 'page-1',
          field_key: 'SURVEY_NUMBER',
          raw_field_value: '142/2B',
          confidence_score: 95.0,
          bounding_box: { bbox: [10, 10, 50, 20] },
          extractor_version: '1.0.0',
          extracted_at: '2026-11-29T10:00:00Z',
        },
      ],
    }),
    getVerifiedFields: vi.fn().mockResolvedValue({
      document_id: 'doc-1',
      verified_fields: [],
    }),
    getDocumentReviewStatus: vi.fn().mockResolvedValue({
      document_id: 'doc-1',
      processing_status: 'PENDING_REVIEW',
      total_fields: 1,
      verified_fields: 0,
      pending_fields: 1,
      completion_percentage: 0,
      current_version: 1,
      can_finalize: true,
    }),
    patchFieldVerification: vi.fn().mockResolvedValue({
      id: 'vf-1',
      document_id: 'doc-1',
      field_key: 'SURVEY_NUMBER',
      verified_value: '142/2B',
      is_altered_by_human: false,
      verified_at: '2026-11-29T10:05:00Z',
    }),
    submitDocumentReview: vi.fn().mockResolvedValue({
      message: 'Review recorded',
      review_record_id: 'rec-1',
      new_status: 'VERIFIED',
      new_version: 2,
    }),
    getPageImageUrl: vi.fn().mockReturnValue('/api/v1/documents/doc-1/pages/1/image'),
    getEnhancedImageUrl: vi.fn().mockReturnValue('/api/v1/documents/doc-1/pages/1/enhanced'),
  },
}));

describe('ReviewWorkflowView Component', () => {
  it('renders field review options (Approve, Correct, Reject) and handles actions', async () => {
    const reviewerUser = INSTITUTIONAL_USERS[2];
    const mockClose = vi.fn();
    const mockCompleted = vi.fn();

    render(
      <AuthContext.Provider
        value={{
          currentUser: reviewerUser,
          switchUser: vi.fn(),
          availableUsers: INSTITUTIONAL_USERS,
          canUpload: false,
          canReview: true,
          canManageTags: true,
          isAuditor: false,
          canManageProperties: false,
          canEditLineageAndEncumbrance: true,
          canResolveReconciliation: false,
          canGenerateReport: false,
          canApproveReport: false,
        }}
      >
        <ReviewWorkflowView
          documentId="doc-1"
          onClose={mockClose}
          onReviewCompleted={mockCompleted}
        />
      </AuthContext.Provider>
    );

    await waitFor(() => {
      expect(screen.getByText(/patta_chitta_142.pdf/i)).toBeInTheDocument();
      expect(screen.getAllByText('SURVEY_NUMBER').length).toBeGreaterThan(0);
      expect(screen.getAllByText('142/2B').length).toBeGreaterThan(0);
    });

    // Check decision buttons
    expect(screen.getByText('Approve')).toBeInTheDocument();
    expect(screen.getByText('Correct')).toBeInTheDocument();
    expect(screen.getByText('Reject')).toBeInTheDocument();
    expect(screen.getByText('Flag for Review')).toBeInTheDocument();
    expect(screen.getByText('Mark Unreadable')).toBeInTheDocument();

    // Click Correct button to see correction input
    fireEvent.click(screen.getByText('Correct'));
    expect(screen.getByText(/Corrected Authoritative Value:/i)).toBeInTheDocument();
  });
});
