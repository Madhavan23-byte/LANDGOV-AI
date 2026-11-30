import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { AuthProvider, useAuth } from '../context/AuthContext';
import { TitleIntelligenceWorkspace } from '../components/title-intelligence/TitleIntelligenceWorkspace';
import { TitleReportViewer } from '../components/title-intelligence/TitleReportViewer';
import { api } from '../services/api';
import { UserRole } from '../types/api';

vi.mock('../services/api', () => ({
  api: {
    setUserId: vi.fn(),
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

const AuthMatrixHarness: React.FC = () => {
  const {
    currentUser,
    switchUser,
    canManageProperties,
    canEditLineageAndEncumbrance,
    canResolveReconciliation,
    canGenerateReport,
    canApproveReport,
  } = useAuth();

  const roles: UserRole[] = [
    'ADMIN',
    'SUPERVISOR',
    'REVENUE_OFFICER',
    'OFFICER',
    'REVIEWER',
    'VIEWER',
    'AUDITOR',
  ];

  return (
    <div>
      <div data-testid="active-role">{currentUser.role}</div>
      <div data-testid="perms">
        {JSON.stringify({
          canManageProperties,
          canEditLineageAndEncumbrance,
          canResolveReconciliation,
          canGenerateReport,
          canApproveReport,
        })}
      </div>
      {roles.map((r) => (
        <button
          key={r}
          type="button"
          onClick={() =>
            switchUser({
              id: `user-${r}`,
              username: r.toLowerCase(),
              email: `${r.toLowerCase()}@landgov.internal`,
              full_name: `User ${r}`,
              role: r,
              is_active: true,
            })
          }
        >
          Switch {r}
        </button>
      ))}
    </div>
  );
};

const SAMPLE_PROP = {
  id: 'prop-audit-1',
  normalized_parcel_id: 'IN-TN-CHENNAI-600005-S101-1A',
  state_code: 'IN-TN',
  district_name: 'Chennai',
  taluk_name: 'Mylapore',
  village_code: '600005',
  village_name: 'Triplicane',
  survey_number: '101',
  subdivision_number: '1A',
  total_extent_sq_meters: 4046.86,
  current_land_use: 'AGRICULTURAL',
  identifiers: [],
};

describe('Phase 9 Frontend Audit: AuthContext RBAC, Edge States & Workspace Contracts', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it('computes Module 2 UI permissions identically to backend RBAC across all 7 roles', () => {
    render(
      <AuthProvider>
        <AuthMatrixHarness />
      </AuthProvider>
    );

    const expected: Record<
      UserRole,
      {
        canManageProperties: boolean;
        canEditLineageAndEncumbrance: boolean;
        canResolveReconciliation: boolean;
        canGenerateReport: boolean;
        canApproveReport: boolean;
      }
    > = {
      ADMIN: {
        canManageProperties: true,
        canEditLineageAndEncumbrance: true,
        canResolveReconciliation: true,
        canGenerateReport: true,
        canApproveReport: true,
      },
      SUPERVISOR: {
        canManageProperties: true,
        canEditLineageAndEncumbrance: true,
        canResolveReconciliation: true,
        canGenerateReport: true,
        canApproveReport: true,
      },
      REVENUE_OFFICER: {
        canManageProperties: true,
        canEditLineageAndEncumbrance: true,
        canResolveReconciliation: true,
        canGenerateReport: true,
        canApproveReport: false,
      },
      OFFICER: {
        canManageProperties: true,
        canEditLineageAndEncumbrance: true,
        canResolveReconciliation: true,
        canGenerateReport: true,
        canApproveReport: false,
      },
      REVIEWER: {
        canManageProperties: false,
        canEditLineageAndEncumbrance: true,
        canResolveReconciliation: false,
        canGenerateReport: false,
        canApproveReport: false,
      },
      VIEWER: {
        canManageProperties: false,
        canEditLineageAndEncumbrance: false,
        canResolveReconciliation: false,
        canGenerateReport: false,
        canApproveReport: false,
      },
      AUDITOR: {
        canManageProperties: false,
        canEditLineageAndEncumbrance: false,
        canResolveReconciliation: false,
        canGenerateReport: false,
        canApproveReport: false,
      },
    };

    (Object.keys(expected) as UserRole[]).forEach((role) => {
      fireEvent.click(screen.getByRole('button', { name: `Switch ${role}` }));
      expect(screen.getByTestId('active-role')).toHaveTextContent(role);
      expect(JSON.parse(screen.getByTestId('perms').textContent || '{}')).toEqual(expected[role]);
    });
  });

  it('handles loading, empty parcel state, backend 403/500 API error alerts cleanly', async () => {
    let resolveList!: (val: any) => void;
    vi.mocked(api.listProperties).mockReturnValueOnce(
      new Promise((resolve) => {
        resolveList = resolve;
      }) as any
    );

    render(
      <AuthProvider>
        <TitleIntelligenceWorkspace />
      </AuthProvider>
    );

    expect(screen.getByText('Loading parcels...')).toBeInTheDocument();

    resolveList({ items: [], total: 0, skip: 0, limit: 50 });
    await waitFor(() => {
      expect(screen.getByText(/No property parcels match your filter/i)).toBeInTheDocument();
    });

    vi.mocked(api.listProperties).mockRejectedValueOnce(new Error('Permission denied for tenant check'));
    fireEvent.change(screen.getByLabelText('Filter parcels by survey number'), {
      target: { value: '999' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^Filter$/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Permission denied for tenant check');
    });
  });

  it('refreshes selected charge and discrepancy cleanly without stale state, and filters competing lineage branches', async () => {
    vi.mocked(api.listProperties).mockResolvedValue({ items: [SAMPLE_PROP], total: 1 } as any);
    vi.mocked(api.getLineageGraph).mockResolvedValue({
      property_id: SAMPLE_PROP.id,
      search_window_years: 30,
      parties: [
        { id: 'p1', full_name: 'Raja', party_role: 'VENDOR', alias_names: [] },
        { id: 'p2', full_name: 'Sita', party_role: 'VENDEE', alias_names: [] },
      ],
      relationships: [
        {
          id: 'rel-alt-1',
          source_party_id: 'p1',
          target_party_id: 'p2',
          transaction_id: 'tx-1',
          relationship_type: 'TITLE_TRANSFER',
          hypothesis_status: 'ALTERNATIVE',
          interpretation_branch_id: 'BRANCH_A',
          confidence_score: 0.78,
          is_gap_bridge: false,
          document_number: '222/2018',
          instrument_type: 'SALE_DEED',
          transaction_date: '2018-02-01',
        },
      ],
      presumptive_current_owners: [],
      branches: ['MAIN', 'BRANCH_A'],
      has_cycles: false,
      disclaimer: 'Not a statutory title guarantee.',
      evidence_coverage_notes: 'Analyzed 1 document.',
    } as any);
    vi.mocked(api.getLineageGaps).mockResolvedValue([]);

    render(
      <AuthProvider>
        <TitleIntelligenceWorkspace />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByLabelText('Filter by interpretation branch')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Filter by interpretation branch'), {
      target: { value: 'BRANCH_A' },
    });
    await waitFor(() => {
      expect(api.getLineageGraph).toHaveBeenCalledWith(SAMPLE_PROP.id, 'BRANCH_A', false, 30);
    });

    // Encumbrance timeline refresh updates selectedCharge panel status cleanly
    vi.mocked(api.getEncumbranceAnalysis)
      .mockResolvedValueOnce({
        property_id: SAMPLE_PROP.id,
        active_charges_count: 1,
        discharged_charges_count: 0,
        unmatched_charges_count: 0,
        disputed_charges_count: 0,
        charges: [
          {
            id: 'chg-1',
            claimant_name: 'Bank of Baroda',
            charge_nature: 'MODTD',
            charge_status: 'ACTIVE',
            encumbered_amount: 500000,
            remaining_amount: 500000,
            ec_type: 'FORM_15',
            ec_source_document_id: 'doc-ec',
            search_period_start: '2020-01-01',
            search_period_end: '2025-01-01',
            created_at: '2025-01-01',
            encumbrance_properties: [],
          },
        ],
        discrepancies: [],
        financial_liability_summary: {
          total_encumbered_principal: 500000,
          total_released_principal: 0,
          estimated_remaining_principal: 500000,
          balance_status: 'BALANCE_UNVERIFIED',
          balance_determination_notes: 'Unverified without bank ledger.',
          statutory_disclaimer: 'Not certification.',
        },
        disclaimer: 'EC notice.',
      } as any)
      .mockResolvedValueOnce({
        property_id: SAMPLE_PROP.id,
        active_charges_count: 0,
        discharged_charges_count: 1,
        unmatched_charges_count: 0,
        disputed_charges_count: 0,
        charges: [
          {
            id: 'chg-1',
            claimant_name: 'Bank of Baroda',
            charge_nature: 'MODTD',
            charge_status: 'DISCHARGED',
            encumbered_amount: 500000,
            remaining_amount: 0,
            ec_type: 'FORM_15',
            ec_source_document_id: 'doc-ec',
            search_period_start: '2020-01-01',
            search_period_end: '2025-01-01',
            created_at: '2025-01-01',
            encumbrance_properties: [],
          },
        ],
        discrepancies: [],
        financial_liability_summary: {
          total_encumbered_principal: 500000,
          total_released_principal: 500000,
          estimated_remaining_principal: 0,
          balance_status: 'BALANCE_UNVERIFIED',
          balance_determination_notes: 'Unverified without bank ledger.',
          statutory_disclaimer: 'Not certification.',
        },
        disclaimer: 'EC notice.',
      } as any);
    vi.mocked(api.correlateDischarge).mockResolvedValue({ message: 'Discharged cleanly.' } as any);

    fireEvent.click(screen.getByRole('tab', { name: /Encumbrance Timeline/i }));
    await waitFor(() => {
      expect(screen.getByText('Status: ACTIVE')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Discharge transaction UUID'), {
      target: { value: '12345678-1234-1234-1234-123456789012' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Correlate Discharge/i }));

    await waitFor(() => {
      expect(screen.getByText('Status: DISCHARGED')).toBeInTheDocument();
    });

    // Discrepancy workbench UNRESOLVED filter check
    vi.mocked(api.getPropertyReconciliation).mockResolvedValue({
      property_id: SAMPLE_PROP.id,
      total_discrepancies: 1,
      unresolved_count: 1,
      resolved_count: 0,
      waived_count: 0,
      discrepancies: [],
      discrepancy_summary: {
        total: 1,
        critical: 0,
        high: 1,
        medium: 0,
        low: 0,
        unresolved: 1,
        resolved: 0,
        waived: 0,
        missing_evidence_count: 0,
        contradictory_discrepancy_count: 0,
      },
      coverage_summary: {
        total_instruments_examined: 1,
        total_revenue_documents_examined: 0,
        total_encumbrance_records_examined: 1,
        search_window_years: 30,
        search_window_basis: 'INSTITUTIONAL',
        missing_document_types: ['PATTA'],
        coverage_notes: 'Patta missing.',
      },
      statutory_disclaimers: 'Patta fiscal only.',
    } as any);

    fireEvent.click(screen.getByRole('tab', { name: /Discrepancy Workbench/i }));
    await waitFor(() => {
      expect(screen.getByLabelText('Filter discrepancy status')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Filter discrepancy status'), {
      target: { value: 'UNRESOLVED' },
    });
    await waitFor(() => {
      expect(api.getPropertyReconciliation).toHaveBeenCalledWith(SAMPLE_PROP.id, 'UNRESOLVED');
    });
  });

  it('clears stale export preview when generating a new report and preserves classification & disclaimers', async () => {
    const baseReport = {
      id: 'rep-old',
      property_id: SAMPLE_PROP.id,
      report_reference_no: 'TSR-2026-11-00010',
      search_period_years: 30,
      search_start_date: '1996-11-30',
      search_end_date: '2026-11-30',
      analytical_classification: 'INSUFFICIENT_EVIDENCE',
      title_integrity_index: 40,
      score_methodology_notice: 'Analytical heuristic only; not a legal probability.',
      examined_records_coverage: { total_documents_examined: 0 },
      examination_limitations: 'Core title deed missing.',
      red_flags: [],
      current_presumptive_owners: [],
      active_encumbrances_summary: {},
      reconciliation_summary: {},
      statutory_disclaimers: 'Does not certify title under Registration Act 1908.',
      prepared_by_user_id: '22222222-2222-2222-2222-222222222222',
      approved_by_user_id: null,
      approved_at: null,
      created_at: '2026-11-30',
    };
    const newReport = {
      ...baseReport,
      id: 'rep-new',
      report_reference_no: 'TSR-2026-11-00011',
      analytical_classification: 'UNRESOLVED_CONFLICTS',
      title_integrity_index: 25,
    };

    vi.mocked(api.getTitleReportsByProperty)
      .mockResolvedValueOnce({ items: [baseReport], total: 1 } as any)
      .mockResolvedValueOnce({ items: [newReport, baseReport], total: 2 } as any);
    vi.mocked(api.exportTitleReport).mockResolvedValue({
      report_reference_no: 'TSR-2026-11-00010',
      property_id: SAMPLE_PROP.id,
      export_format: 'TEXT',
      content: 'EXPORT_OLD_CONTENT Does not certify title under Registration Act 1908.',
      generated_at: '2026-11-30',
    });
    vi.mocked(api.generateTitleReport).mockResolvedValue(newReport as any);

    render(
      <AuthProvider>
        <TitleReportViewer propertyId={SAMPLE_PROP.id} />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('TSR-2026-11-00010')).toBeInTheDocument();
      expect(screen.getByText(/Does not certify title/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Preview \/ Export TEXT/i }));
    await waitFor(() => {
      expect(screen.getByText(/EXPORT_OLD_CONTENT/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Generate Title Report/i }));
    await waitFor(() => {
      expect(screen.getByText('TSR-2026-11-00011')).toBeInTheDocument();
      expect(screen.queryByText(/EXPORT_OLD_CONTENT/i)).not.toBeInTheDocument();
    });
  });
});
