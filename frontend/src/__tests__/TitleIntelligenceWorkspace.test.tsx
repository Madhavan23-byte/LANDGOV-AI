import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { TitleIntelligenceWorkspace } from '../components/title-intelligence/TitleIntelligenceWorkspace';
import { TitleReportViewer } from '../components/title-intelligence/TitleReportViewer';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';

vi.mock('../services/api', () => ({
  api: {
    listProperties: vi.fn(),
    registerProperty: vi.fn(),
    getLineageGraph: vi.fn(),
    getLineageGaps: vi.fn(),
    synthesizeLineage: vi.fn(),
    adjudicateLineageRelationship: vi.fn(),
    getEncumbranceAnalysis: vi.fn(),
    correlateDischarge: vi.fn(),
    adjudicateEncumbrance: vi.fn(),
    getPropertyReconciliation: vi.fn(),
    executeCrossVerification: vi.fn(),
    resolveDiscrepancy: vi.fn(),
    getTitleReportsByProperty: vi.fn(),
    generateTitleReport: vi.fn(),
    approveTitleReport: vi.fn(),
    exportTitleReport: vi.fn(),
  },
}));

vi.mock('../context/AuthContext', () => ({
  useAuth: vi.fn(),
}));

const OFFICER_USER = {
  id: '11111111-1111-1111-1111-111111111111',
  email: 'officer@tn.gov.in',
  full_name: 'R. Karthik',
  role: 'REVENUE_OFFICER',
};

const SUPERVISOR_USER = {
  id: '22222222-2222-2222-2222-222222222222',
  email: 'supervisor@tn.gov.in',
  full_name: 'M. Lakshmi (DRO)',
  role: 'SUPERVISOR',
};

const AUDITOR_USER = {
  id: '33333333-3333-3333-3333-333333333333',
  email: 'auditor@tn.gov.in',
  full_name: 'K. Anjali',
  role: 'AUDITOR',
};

const MOCK_PROPERTY = {
  id: 'prop-1',
  normalized_parcel_id: 'IN-TN-TIRUVALLUR-629123-S142-1A',
  state_code: 'IN-TN',
  district_name: 'Tiruvallur',
  taluk_name: 'Poonamallee',
  village_code: '629123',
  village_name: 'Perumalpattu',
  survey_number: '142',
  subdivision_number: '1A',
  total_extent_sq_meters: 4046.86,
  current_land_use: 'AGRICULTURAL',
  identifiers: [{ identifier_type: 'OLD_SURVEY', identifier_value: '98/2' }],
};

const MOCK_LINEAGE = {
  parties: [
    { id: 'party-a', full_name: 'Subramani Chettiar', party_role: 'VENDOR', id_proof_masked: 'XXXX-4321' },
    { id: 'party-b', full_name: 'Meenakshi Sundaram', party_role: 'VENDEE', id_proof_masked: 'XXXX-8765' },
  ],
  relationships: [
    {
      id: 'rel-1',
      source_party_id: 'party-a',
      target_party_id: 'party-b',
      relationship_type: 'SALE_TRANSFER',
      hypothesis_status: 'PROPOSED',
      document_number: 'DOC-2019-411',
      instrument_type: 'SALE_DEED',
      transaction_date: '2019-06-15',
      interpretation_branch_id: 'MAIN',
      confidence_score: 0.92,
      is_gap_bridge: false,
      reviewer_notes: '',
    },
  ],
  branches: ['MAIN', 'BRANCH_A'],
  has_cycles: true,
  presumptive_current_owners: [
    {
      party_name: 'Meenakshi Sundaram',
      share: 1.0,
      is_disputed: false,
      basis_transaction: 'Sale Deed DOC-2019-411',
      branch_id: 'MAIN',
    },
  ],
  disclaimer: 'Candidate ownership inference derived solely from examined documents; not a statutory title guarantee.',
};

const MOCK_GAPS = [
  {
    title: 'Prior Link Missing Pre-2004',
    severity: 'MEDIUM',
    description: 'Root link prior to 2004 sale not enclosed.',
    recommendation: 'Obtain certified copy of 1998 settlement deed.',
  },
];

const MOCK_ENCUMBRANCE_ANALYSIS = {
  active_charges_count: 1,
  discharged_charges_count: 0,
  unmatched_charges_count: 0,
  search_period_start: '1996-01-01',
  search_period_end: '2026-01-01',
  disclaimer: 'EC balance reflection requires bank NOC/discharge receipt verification.',
  financial_liability_summary: {
    total_encumbered_principal: 2500000,
    total_released_principal: 0,
    estimated_remaining_principal: 2500000,
    balance_status: 'BALANCE_UNVERIFIED',
    balance_determination_notes: 'Accrued interest and off-record repayments cannot be ascertained from EC principal recitals.',
  },
  charges: [
    {
      id: 'enc-1',
      claimant_name: 'State Bank of India',
      charge_nature: 'EQUITABLE_MORTGAGE',
      charge_status: 'ACTIVE',
      encumbered_amount: 2500000,
      remaining_amount: 2500000,
      ec_type: 'REGISTERED_MORTGAGE',
      encumbrance_properties: [{ parcel_charge_status: 'ACTIVE' }],
      notes: 'MODT Document 2021-889',
    },
  ],
  discrepancies: [
    {
      title: 'Unreleased Active Mortgage',
      severity: 'HIGH',
      description: 'MODT 2021-889 has no registered receipt of discharge.',
      recommendation: 'Correlate registered discharge deed or obtain lender NOC.',
    },
  ],
};

const MOCK_RECONCILIATION = {
  unresolved_count: 1,
  total_discrepancies: 1,
  resolved_count: 0,
  waived_count: 0,
  discrepancy_summary: { critical: 0 },
  coverage_summary: {
    total_instruments_examined: 2,
    total_revenue_documents_examined: 1,
    total_encumbrance_records_examined: 1,
    search_window_years: 30,
    coverage_notes: 'Compared Sale Deed 2019-411 against Patta 882.',
    missing_document_types: ['FMB_SKETCH'],
  },
  discrepancies: [
    {
      id: 'rec-1',
      discrepancy_category: 'EXTENT_MISMATCH',
      severity: 'HIGH',
      variance_percentage: 8.5,
      registered_value: '4046.86 sq.m',
      revenue_value: '3702.88 sq.m',
      status: 'UNRESOLVED',
      legal_implication: 'Patta area differs by 8.5% from registered deed schedule.',
      explanation: null,
    },
  ],
  statutory_disclaimers: 'Patta entries carry presumptive fiscal value only under Tamil Nadu Patta Passbook Act.',
};

const MOCK_REPORT_PENDING = {
  id: 'rep-1',
  report_reference_no: 'TSR-2026-11-00042',
  analytical_classification: 'POTENTIAL_ISSUES_REQUIRING_REVIEW',
  title_integrity_index: 72,
  score_methodology_notice: 'Institutional analytical heuristic score; not a legal probability or title guarantee.',
  search_period_years: 30,
  search_start_date: '1996-11-30',
  search_end_date: '2026-11-30',
  prepared_by_user_id: OFFICER_USER.id,
  approved_by_user_id: null,
  approved_at: null,
  examined_records_coverage: {
    total_documents_examined: 4,
    total_instruments_count: 2,
    total_revenue_documents_count: 1,
    total_encumbrance_records_count: 1,
    date_range: '2019-06-15 to 2021-08-10',
    missing_document_types: ['FMB_SKETCH'],
  },
  examination_limitations: 'Field Measurement Book sketch not available for electronic boundary check.',
  red_flags: [
    {
      code: 'ACTIVE_UNRELEASED_MORTGAGE',
      severity: 'HIGH',
      description: 'Registered MODT remains unreleased in EC records.',
    },
  ],
  statutory_disclaimers: 'Analytical institutional report; does not certify statutory ownership or marketable title.',
};

function setMockAuthRole(role: 'OFFICER' | 'SUPERVISOR' | 'AUDITOR') {
  if (role === 'OFFICER') {
    vi.mocked(useAuth).mockReturnValue({
      currentUser: OFFICER_USER,
      canManageProperties: true,
      canEditLineageAndEncumbrance: true,
      canResolveReconciliation: true,
      canGenerateReport: true,
      canApproveReport: false,
    } as any);
  } else if (role === 'SUPERVISOR') {
    vi.mocked(useAuth).mockReturnValue({
      currentUser: SUPERVISOR_USER,
      canManageProperties: true,
      canEditLineageAndEncumbrance: true,
      canResolveReconciliation: true,
      canGenerateReport: true,
      canApproveReport: true,
    } as any);
  } else {
    vi.mocked(useAuth).mockReturnValue({
      currentUser: AUDITOR_USER,
      canManageProperties: false,
      canEditLineageAndEncumbrance: false,
      canResolveReconciliation: false,
      canGenerateReport: false,
      canApproveReport: false,
    } as any);
  }
}

describe('TitleIntelligenceWorkspace', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setMockAuthRole('OFFICER');
    vi.mocked(api.listProperties).mockResolvedValue({
      items: [MOCK_PROPERTY],
      total: 1,
    } as any);
    vi.mocked(api.getLineageGraph).mockResolvedValue(MOCK_LINEAGE as any);
    vi.mocked(api.getLineageGaps).mockResolvedValue(MOCK_GAPS as any);
    vi.mocked(api.getEncumbranceAnalysis).mockResolvedValue(MOCK_ENCUMBRANCE_ANALYSIS as any);
    vi.mocked(api.getPropertyReconciliation).mockResolvedValue(MOCK_RECONCILIATION as any);
    vi.mocked(api.getTitleReportsByProperty).mockResolvedValue({
      items: [MOCK_REPORT_PENDING],
      total: 1,
    } as any);
  });

  it('loads parcel metadata, renders SVG lineage graph with cycle badge, and adjudicates edge', async () => {
    vi.mocked(api.adjudicateLineageRelationship).mockResolvedValue({
      message: 'Adjudicated relationship rel-1 as ACCEPTED.',
    } as any);
    vi.mocked(api.synthesizeLineage).mockResolvedValue({
      relationships_synthesized: 2,
      status: 'SYNTHESIZED',
    } as any);

    render(<TitleIntelligenceWorkspace />);

    await waitFor(() => {
      expect(screen.getByText('Title Intelligence Workspace')).toBeInTheDocument();
      expect(screen.getByText(/Survey No\. 142 \/ 1A/i)).toBeInTheDocument();
    });

    // Cycle detection badge & SVG accessible role (waits for child LineageGraphViewer async load)
    await waitFor(() => {
      expect(screen.getByText('Cycle Detected (Reconveyance / Buy-back)')).toBeInTheDocument();
    });
    expect(screen.getByRole('img', { name: /Ownership lineage graph visualization/i })).toBeInTheDocument();
    expect(screen.getByText(/Not a statutory title guarantee/i)).toBeInTheDocument();
    expect(screen.getByText('Prior Link Missing Pre-2004')).toBeInTheDocument();

    // Adjudicate pre-selected relationship edge
    const notesBox = screen.getByPlaceholderText(/Record documentary recitals/i);
    fireEvent.change(notesBox, { target: { value: 'Verified certified copy of Sale Deed DOC-2019-411.' } });
    fireEvent.click(screen.getByRole('button', { name: /Save Adjudication Decision/i }));

    await waitFor(() => {
      expect(api.adjudicateLineageRelationship).toHaveBeenCalledWith('prop-1', {
        relationship_id: 'rel-1',
        decision: 'PROPOSED',
        interpretation_branch_id: 'MAIN',
        reviewer_notes: 'Verified certified copy of Sale Deed DOC-2019-411.',
      });
      expect(screen.getByText(/Adjudicated relationship rel-1 as ACCEPTED/i)).toBeInTheDocument();
    });

    // Synthesize candidate lineage button
    fireEvent.click(screen.getByRole('button', { name: /Synthesize Candidate Lineage/i }));
    await waitFor(() => {
      expect(api.synthesizeLineage).toHaveBeenCalledWith('prop-1', 30);
    });
  });

  it('allows authorized officer to register a cadastral parcel and filter by survey number', async () => {
    vi.mocked(api.registerProperty).mockResolvedValue({
      ...MOCK_PROPERTY,
      id: 'prop-2',
      survey_number: '215',
    } as any);

    render(<TitleIntelligenceWorkspace />);
    await waitFor(() => expect(screen.getByText(/Survey No\. 142/i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole('button', { name: /Register Cadastral Parcel/i }));
    fireEvent.change(screen.getByLabelText('Survey number'), { target: { value: '215' } });
    fireEvent.click(screen.getByRole('button', { name: /^Save$/i }));

    await waitFor(() => {
      expect(api.registerProperty).toHaveBeenCalledWith(
        expect.objectContaining({
          survey_number: '215',
          state_code: 'IN-TN',
        })
      );
    });
  });

  it('navigates to Encumbrance Timeline, renders BALANCE_UNVERIFIED warning, and correlates discharge', async () => {
    vi.mocked(api.correlateDischarge).mockResolvedValue({
      message: 'Discharge correlated with receipt DOC-2024-101.',
    } as any);

    render(<TitleIntelligenceWorkspace />);
    await waitFor(() => expect(screen.getByRole('tab', { name: /Encumbrance Timeline/i })).toBeInTheDocument());

    fireEvent.click(screen.getByRole('tab', { name: /Encumbrance Timeline/i }));

    await waitFor(() => {
      expect(screen.getByText('BALANCE_UNVERIFIED')).toBeInTheDocument();
      expect(screen.getAllByText('State Bank of India').length).toBeGreaterThan(0);
    });

    fireEvent.change(screen.getByLabelText('Discharge transaction UUID'), {
      target: { value: 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Correlate Discharge/i }));

    await waitFor(() => {
      expect(api.correlateDischarge).toHaveBeenCalledWith(
        'enc-1',
        expect.objectContaining({
          discharge_transaction_id: 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',
          is_full_discharge: true,
        })
      );
      expect(screen.getByText(/Discharge correlated with receipt/i)).toBeInTheDocument();
    });
  });

  it('navigates to Discrepancy Workbench, runs cross-verification, and resolves discrepancy', async () => {
    vi.mocked(api.executeCrossVerification).mockResolvedValue(MOCK_RECONCILIATION as any);
    vi.mocked(api.resolveDiscrepancy).mockResolvedValue({
      message: 'Discrepancy marked EXPLAINED.',
      record: { ...MOCK_RECONCILIATION.discrepancies[0], status: 'EXPLAINED' },
    } as any);

    render(<TitleIntelligenceWorkspace />);
    await waitFor(() => expect(screen.getByRole('tab', { name: /Discrepancy Workbench/i })).toBeInTheDocument());

    fireEvent.click(screen.getByRole('tab', { name: /Discrepancy Workbench/i }));

    await waitFor(() => {
      expect(screen.getByText('4046.86 sq.m')).toBeInTheDocument();
      expect(screen.getByText('3702.88 sq.m')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Run Multi-Record Cross-Verify/i }));
    await waitFor(() => {
      expect(api.executeCrossVerification).toHaveBeenCalledWith('prop-1', 30);
    });

    fireEvent.change(screen.getByPlaceholderText(/Cite mutation application no/i), {
      target: { value: 'Road widening acquisition excluded 344 sq.m in FMB sub-division.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Submit Discrepancy Resolution/i }));

    await waitFor(() => {
      expect(api.resolveDiscrepancy).toHaveBeenCalledWith('rec-1', {
        status: 'EXPLAINED',
        explanation: 'Road widening acquisition excluded 344 sq.m in FMB sub-division.',
      });
    });
  });

  it('enforces dual-custody self-approval block on TitleReportViewer and permits distinct Supervisor approval + export', async () => {
    vi.mocked(api.exportTitleReport).mockResolvedValue({
      report_reference_no: 'TSR-2026-11-00042',
      export_format: 'MARKDOWN',
      content: '# Title Examination Report TSR-2026-11-00042\nHeuristic Notice',
    } as any);
    vi.mocked(api.approveTitleReport).mockResolvedValue({
      ...MOCK_REPORT_PENDING,
      approved_by_user_id: SUPERVISOR_USER.id,
      approved_at: '2026-11-30T15:00:00Z',
    } as any);

    // First verify same preparer as SUPERVISOR (simulated self-prepared report) is blocked in UI
    vi.mocked(useAuth).mockReturnValue({
      currentUser: { ...SUPERVISOR_USER, id: OFFICER_USER.id },
      canManageProperties: true,
      canEditLineageAndEncumbrance: true,
      canResolveReconciliation: true,
      canGenerateReport: true,
      canApproveReport: true,
    } as any);

    const { rerender } = render(<TitleReportViewer propertyId="prop-1" />);
    await waitFor(() => {
      expect(screen.getByText('TSR-2026-11-00042')).toBeInTheDocument();
      expect(screen.getByText('72')).toBeInTheDocument();
      expect(screen.getByText(/Dual-Custody Enforcement/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /Approve & Lock Title Examination Report/i })).not.toBeInTheDocument();

    // Switch to distinct SUPERVISOR user -> approval form activates
    setMockAuthRole('SUPERVISOR');
    rerender(<TitleReportViewer propertyId="prop-1" />);

    fireEvent.change(screen.getByLabelText('Supervisory approval notes'), {
      target: { value: 'Reviewed examined deeds, EC charges, and revenue discrepancies.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Approve & Lock Title Examination Report/i }));

    await waitFor(() => {
      expect(api.approveTitleReport).toHaveBeenCalledWith(
        'rep-1',
        'Reviewed examined deeds, EC charges, and revenue discrepancies.'
      );
      expect(screen.getByText(/APPROVED & LOCKED/i)).toBeInTheDocument();
    });

    // Export preview in MARKDOWN
    fireEvent.click(screen.getByRole('button', { name: /Preview \/ Export MARKDOWN/i }));
    await waitFor(() => {
      expect(api.exportTitleReport).toHaveBeenCalledWith('rep-1', 'MARKDOWN');
      expect(screen.getByText(/# Title Examination Report TSR-2026-11-00042/i)).toBeInTheDocument();
    });
  });

  it('hides mutation and generation controls for read-only AUDITOR role', async () => {
    setMockAuthRole('AUDITOR');
    render(<TitleIntelligenceWorkspace />);

    await waitFor(() => {
      expect(screen.getByText('Title Intelligence Workspace')).toBeInTheDocument();
    });

    expect(screen.queryByRole('button', { name: /Register Cadastral Parcel/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Synthesize Candidate Lineage/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Read-only access mode/i)).toBeInTheDocument();
  });
});
