import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  GitCompare,
  Play,
  FileSearch,
  Info,
} from 'lucide-react';
import { api } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import {
  PropertyReconciliationResponse,
  ReconciliationRecord,
} from '../../types/api';
import { SEVERITY_BADGE } from './titleWorkspaceUtils';

interface ReconciliationWorkbenchProps {
  propertyId: string;
}

const STATUS_BADGE: Record<string, string> = {
  UNRESOLVED: 'bg-rose-100 text-rose-800 border-rose-300',
  EXPLAINED: 'bg-sky-100 text-sky-800 border-sky-300',
  RESOLVED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  WAIVED: 'bg-slate-200 text-slate-700 border-slate-300',
};

export const ReconciliationWorkbench: React.FC<ReconciliationWorkbenchProps> = ({
  propertyId,
}) => {
  const { canResolveReconciliation } = useAuth();

  const [data, setData] = useState<PropertyReconciliationResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [loading, setLoading] = useState<boolean>(false);
  const [verifying, setVerifying] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [selectedRecord, setSelectedRecord] = useState<ReconciliationRecord | null>(null);
  const [resolveStatus, setResolveStatus] = useState<'RESOLVED' | 'EXPLAINED' | 'WAIVED'>('EXPLAINED');
  const [explanation, setExplanation] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);

  const loadReconciliation = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await api.getPropertyReconciliation(propertyId, statusFilter);
      setData(resp);
      setSelectedRecord((prev) => {
        if (prev) {
          const refreshed = resp.discrepancies.find((d) => d.id === prev.id);
          if (refreshed) return refreshed;
        }
        return resp.discrepancies.length > 0 ? resp.discrepancies[0] : null;
      });
    } catch (err: any) {
      setError(err.message || 'Failed to load reconciliation workbench.');
    } finally {
      setLoading(false);
    }
  }, [propertyId, statusFilter]);

  useEffect(() => {
    setSelectedRecord(null);
    loadReconciliation();
  }, [propertyId, statusFilter, loadReconciliation]);

  const handleRunCrossVerify = async () => {
    setVerifying(true);
    setError(null);
    setStatusMessage(null);
    try {
      const resp = await api.executeCrossVerification(propertyId, 30);
      setData(resp);
      if (resp.discrepancies.length > 0) {
        setSelectedRecord(resp.discrepancies[0]);
      }
      setStatusMessage(
        `Cross-verification completed: ${resp.total_discrepancies} total finding(s), ${resp.unresolved_count} unresolved.`
      );
    } catch (err: any) {
      setError(err.message || 'Cross-verification failed.');
    } finally {
      setVerifying(false);
    }
  };

  const handleResolve = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRecord || explanation.trim().length < 5) {
      setError('Mandatory explanation of at least 5 characters is required.');
      return;
    }
    setSubmitting(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await api.resolveDiscrepancy(selectedRecord.id, {
        status: resolveStatus,
        explanation: explanation.trim(),
      });
      setStatusMessage(res.message);
      setSelectedRecord(res.record);
      setExplanation('');
      await loadReconciliation();
    } catch (err: any) {
      setError(err.message || 'Failed to resolve discrepancy.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-5" aria-label="Multi-Record Discrepancy Adjudication Workbench">
      {/* Header Toolbar */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
            <GitCompare className="w-4 h-4 text-emerald-600" />
            <span>Multi-Record Discrepancy Adjudication Workbench</span>
          </div>

          <label className="text-xs text-slate-600 flex items-center gap-1.5">
            <span>Filter Status:</span>
            <select
              aria-label="Filter discrepancy status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="border border-slate-300 rounded-md px-2 py-1 text-xs bg-white text-slate-800"
            >
              <option value="ALL">All Statuses</option>
              <option value="UNRESOLVED">UNRESOLVED</option>
              <option value="EXPLAINED">EXPLAINED</option>
              <option value="RESOLVED">RESOLVED</option>
              <option value="WAIVED">WAIVED</option>
            </select>
          </label>
        </div>

        {canResolveReconciliation && (
          <button
            type="button"
            onClick={handleRunCrossVerify}
            disabled={verifying}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5 text-emerald-400" />
            {verifying ? 'Cross-Verifying...' : 'Run Multi-Record Cross-Verify'}
          </button>
        )}
      </div>

      {error && (
        <div role="alert" className="bg-rose-50 border border-rose-200 text-rose-800 px-4 py-3 rounded-lg text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {statusMessage && (
        <div role="status" className="bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-lg text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
          <span>{statusMessage}</span>
        </div>
      )}

      {/* Evidence Coverage Summary */}
      {data && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Unresolved Findings</div>
            <div className="text-2xl font-bold text-rose-700 mt-1">{data.unresolved_count}</div>
            <div className="text-xs text-slate-500 mt-1">
              Total: {data.total_discrepancies} (Critical: {data.discrepancy_summary.critical})
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Adjudicated / Waived</div>
            <div className="text-2xl font-bold text-emerald-700 mt-1">
              {data.resolved_count + data.waived_count}
            </div>
            <div className="text-xs text-slate-500 mt-1">
              Resolved/Explained: {data.resolved_count} • Waived: {data.waived_count}
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Examined Evidence Scope</div>
            <div className="text-xs text-slate-800 font-medium mt-1.5 space-y-0.5">
              <div>Instruments: {data.coverage_summary.total_instruments_examined}</div>
              <div>Revenue (Patta/FMB): {data.coverage_summary.total_revenue_documents_examined}</div>
              <div>EC Entries: {data.coverage_summary.total_encumbrance_records_examined}</div>
            </div>
          </div>

          <div className="bg-slate-50 rounded-xl border border-slate-200 p-4 text-[11px] text-slate-600">
            <div className="font-bold text-slate-800 flex items-center gap-1 mb-1">
              <FileSearch className="w-3.5 h-3.5 text-slate-600" />
              Coverage Basis ({data.coverage_summary.search_window_years}y)
            </div>
            <p>{data.coverage_summary.coverage_notes}</p>
            {data.coverage_summary.missing_document_types.length > 0 && (
              <p className="mt-1 text-amber-800 font-medium">
                Missing: {data.coverage_summary.missing_document_types.join(', ')}
              </p>
            )}
          </div>
        </div>
      )}

      {/* Main Grid: Side-by-Side Comparison Matrix + Adjudication Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 bg-slate-50 flex items-center justify-between">
            <span className="text-xs font-bold text-slate-700 uppercase tracking-wider">
              Side-by-Side Registered Deed vs Revenue / Survey Comparison
            </span>
            <span className="text-[11px] text-slate-500">Select row to inspect or adjudicate</span>
          </div>

          {loading && !data ? (
            <div className="p-8 text-center text-xs text-slate-500">Loading discrepancies...</div>
          ) : !data || data.discrepancies.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-500">
              No discrepancy records found for current filter. Run cross-verification to inspect deed vs revenue consistency.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] border-b border-slate-200">
                  <tr>
                    <th className="px-3.5 py-2.5">Category / Severity</th>
                    <th className="px-3.5 py-2.5 bg-blue-50/50">Registered Deed / Presumptive</th>
                    <th className="px-3.5 py-2.5 bg-amber-50/50">Revenue Register (Patta) / Survey</th>
                    <th className="px-3.5 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.discrepancies.map((rec) => {
                    const isSelected = selectedRecord?.id === rec.id;
                    return (
                      <tr
                        key={rec.id}
                        tabIndex={0}
                        onClick={() => setSelectedRecord(rec)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            setSelectedRecord(rec);
                          }
                        }}
                        className={`cursor-pointer transition ${
                          isSelected ? 'bg-slate-100' : 'hover:bg-slate-50'
                        }`}
                      >
                        <td className="px-3.5 py-3 align-top">
                          <div className="font-bold text-slate-900">{rec.discrepancy_category}</div>
                          <div className="text-[10px] text-slate-500 mt-0.5">{rec.reconciliation_type}</div>
                          <span
                            className={`inline-block mt-1 text-[10px] font-bold px-1.5 py-0.5 rounded border ${
                              SEVERITY_BADGE[rec.severity] || SEVERITY_BADGE.MEDIUM
                            }`}
                          >
                            {rec.severity}
                            {rec.variance_percentage !== null && rec.variance_percentage !== undefined
                              ? ` (${rec.variance_percentage}%)`
                              : ''}
                          </span>
                        </td>

                        <td className="px-3.5 py-3 align-top bg-blue-50/20 font-medium text-slate-800">
                          {rec.registered_value || <span className="text-slate-400 italic">Not Recorded</span>}
                        </td>

                        <td className="px-3.5 py-3 align-top bg-amber-50/20 font-medium text-slate-800">
                          {rec.revenue_value || <span className="text-slate-400 italic">Absent / Unmutated</span>}
                        </td>

                        <td className="px-3.5 py-3 align-top">
                          <span
                            className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                              STATUS_BADGE[rec.status] || STATUS_BADGE.UNRESOLVED
                            }`}
                          >
                            {rec.status}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Right Side: Legal Implication & Adjudication Form */}
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-4">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
            Discrepancy Adjudication Panel
          </h3>

          {!selectedRecord ? (
            <p className="text-xs text-slate-500 py-8 text-center">
              Select a discrepancy row from the side-by-side table to review its legal implication and adjudicate.
            </p>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 space-y-1.5">
                <div className="font-bold text-slate-900">{selectedRecord.discrepancy_category}</div>
                <p className="text-slate-700 leading-relaxed">{selectedRecord.legal_implication}</p>
                {selectedRecord.explanation && (
                  <div className="pt-2 border-t border-slate-200 text-emerald-800">
                    <strong>Recorded Officer Rationale:</strong> {selectedRecord.explanation}
                  </div>
                )}
              </div>

              {canResolveReconciliation ? (
                <form onSubmit={handleResolve} className="space-y-3">
                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">Resolution Action</label>
                    <select
                      aria-label="Resolution status decision"
                      value={resolveStatus}
                      onChange={(e) =>
                        setResolveStatus(e.target.value as 'RESOLVED' | 'EXPLAINED' | 'WAIVED')
                      }
                      className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                    >
                      <option value="EXPLAINED">EXPLAINED (Valid Legal / Procedural Reason)</option>
                      <option value="RESOLVED">RESOLVED (Supporting Mutation / Rectification Filed)</option>
                      <option value="WAIVED">WAIVED (Institutional Risk Tolerance Waiver)</option>
                    </select>
                  </div>

                  <div>
                    <label className="block font-semibold text-slate-700 mb-1">
                      Written Audit Justification (Mandatory)
                    </label>
                    <textarea
                      rows={3}
                      minLength={5}
                      required
                      value={explanation}
                      onChange={(e) => setExplanation(e.target.value)}
                      placeholder="Cite mutation application no., FMB sketch verification, or legal rationale..."
                      className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full py-2 px-3 rounded-lg bg-emerald-700 text-white font-semibold hover:bg-emerald-800 disabled:opacity-50"
                  >
                    {submitting ? 'Submitting Resolution...' : 'Submit Discrepancy Resolution'}
                  </button>
                </form>
              ) : (
                <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-slate-600 flex items-start gap-2">
                  <Info className="w-4 h-4 flex-shrink-0 text-slate-500 mt-0.5" />
                  <span>
                    Authorized Officers (OFFICER, REVENUE OFFICER, SUPERVISOR, ADMIN) are required to resolve or waive reconciliation discrepancies.
                  </span>
                </div>
              )}
            </div>
          )}

          {data?.statutory_disclaimers && (
            <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-lg p-3 text-[11px] leading-relaxed">
              {data.statutory_disclaimers}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
