import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';
import App from '../App';

vi.mock('../services/api', () => ({
  api: {
    checkDatabaseHealth: vi.fn().mockResolvedValue({ status: 'healthy', database: 'connected' }),
    setUserId: vi.fn(),
    login: vi.fn().mockResolvedValue({ access_token: 'mock-jwt-token' }),
    getDocuments: vi.fn().mockResolvedValue({
      total: 1,
      page: 1,
      page_size: 10,
      total_pages: 1,
      items: [
        {
          id: 'doc-1',
          original_filename: 'patta_chitta_142.pdf',
          file_number: 'TN-REV-01',
          mime_type: 'application/pdf',
          file_size_bytes: 10240,
          sha256_hash: 'hash-1234',
          document_type: 'PATTA_CHITTA',
          processing_status: 'VERIFIED',
          total_pages: 1,
          created_at: '2026-11-29T10:00:00Z',
        },
      ],
    }),
    getReviewQueue: vi.fn().mockResolvedValue({
      total_count: 0,
      page: 1,
      page_size: 5,
      total_pages: 1,
      items: [],
    }),
    getSystemTags: vi.fn().mockResolvedValue({
      total_distinct_tags: 1,
      tags: [{ tag_name: 'disputed', usage_count: 1 }],
    }),
    search: vi.fn().mockResolvedValue({
      total_hits: 1,
      page: 1,
      page_size: 15,
      total_pages: 1,
      hits: [],
      filters_applied: {},
    }),
    getOriginalDownloadUrl: vi.fn().mockReturnValue('/api/v1/documents/doc-1/original'),
  },
}));

describe('App Integration', () => {
  it('renders application with statutory disclaimer, navigation, and navigates between tabs', async () => {
    render(<App />);

    // Statutory disclaimer presence
    expect(screen.getByRole('note')).toBeInTheDocument();
    expect(screen.getByText(/Statutory Disclaimer:/i)).toBeInTheDocument();

    // Default dashboard rendered
    await waitFor(() => {
      expect(screen.getByText('Revenue Records Operations Dashboard')).toBeInTheDocument();
      expect(screen.getByText('Documents Ingested')).toBeInTheDocument();
    });

    // Navigate to Upload Document (sidebar item)
    const uploadButtons = screen.getAllByText('Upload Document');
    fireEvent.click(uploadButtons[0]);
    expect(screen.getByText('Ingest Land Record Document')).toBeInTheDocument();

    // Navigate to Document Repository
    fireEvent.click(screen.getByText('Document Repository'));
    await waitFor(() => {
      expect(screen.getByText('Land Document Repository')).toBeInTheDocument();
      expect(screen.getByText('patta_chitta_142.pdf')).toBeInTheDocument();
    });

    // Navigate to Human Review Queue
    fireEvent.click(screen.getByText('Human Review Queue'));
    await waitFor(() => {
      expect(screen.getByText('Human Verification & Review Queue')).toBeInTheDocument();
    });

    // Navigate to Full-Text Search
    fireEvent.click(screen.getByText('Full-Text Search'));
    expect(screen.getByText('Unified Multi-Lingual Document Discovery')).toBeInTheDocument();

    // Navigate to Tags & Collections
    fireEvent.click(screen.getByText('Tags & Collections'));
    await waitFor(() => {
      expect(screen.getByText('Organizational Collections & Tags')).toBeInTheDocument();
    });
  });
});
