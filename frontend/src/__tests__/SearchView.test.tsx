import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { SearchView } from '../components/search/SearchView';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  api: {
    search: vi.fn().mockResolvedValue({
      query: '142',
      total_hits: 2,
      page: 1,
      page_size: 15,
      total_pages: 1,
      hits: [
        {
          document_id: 'doc-1',
          file_number: 'TN-REV-2023-0091',
          original_filename: 'patta_chitta_selaiyur_142.pdf',
          document_type: 'PATTA_CHITTA',
          processing_status: 'VERIFIED',
          matched_field: 'SURVEY_NUMBER',
          matched_value: '142/2B',
          matched_field_tier: 'HUMAN_VERIFIED',
          is_verified: true,
          verified_value: '142/2B',
          source_page: 1,
          confidence_score: 100.0,
          text_snippet: '...புல எண் <b>142/2B</b>...',
          score: 150.0,
          created_at: '2026-11-29T10:00:00Z',
          tags: ['disputed'],
        },
        {
          document_id: 'doc-2',
          file_number: 'UP-REV-2023-4102',
          original_filename: 'khasra_88.pdf',
          document_type: 'KHASRA',
          processing_status: 'PENDING_REVIEW',
          matched_field: 'RAW_OCR',
          matched_value: '142',
          matched_field_tier: 'RAW_OCR',
          is_verified: false,
          verified_value: null,
          source_page: 1,
          confidence_score: 85.0,
          text_snippet: '...खसरा संख्या <b>142</b>...',
          score: 75.0,
          created_at: '2026-11-29T11:00:00Z',
          tags: [],
        },
      ],
      filters_applied: {},
    }),
    getSuggestions: vi.fn().mockResolvedValue({
      query: '14',
      suggestions: [
        { text: '142/2B', category: 'SURVEY_NUMBER', document_count: 2 },
      ],
    }),
  },
}));

describe('SearchView Component', () => {
  it('renders search input, filter toggle, and evidentiary tier badges', async () => {
    const mockSelect = vi.fn();
    render(<SearchView onSelectDocument={mockSelect} />);

    expect(screen.getByText('Unified Multi-Lingual Document Discovery')).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Search across Tamil, Hindi, or English text/i)).toBeInTheDocument();

    await waitFor(() => {
      // Results rendered
      expect(screen.getByText('patta_chitta_selaiyur_142.pdf')).toBeInTheDocument();
      expect(screen.getByText('khasra_88.pdf')).toBeInTheDocument();

      // Provenance Tier Badges
      expect(screen.getByText('Human Verified Fact')).toBeInTheDocument();
      expect(screen.getByText('Raw OCR Stream')).toBeInTheDocument();
    });
  });
});
