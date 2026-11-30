import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CreditCard,
  Link2,
  ShieldAlert,
  Calendar,
} from 'lucide-react';
import { api } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import {
  EncumbranceRecord,
  PropertyEncumbranceAnalysisResponse,
} from '../../types/api';
import { formatINR, SEVERITY_BADGE } from './titleWorkspaceUtils';

interface EncumbranceTimelineViewProps {
  propertyId: string;
}

const CHARGE_STATUS_BADGE: Record<string, string> = {
  ACTIVE: 'bg-rose-100 text-rose-900 border-rose-300',
  PARTIALLY_DISCHARGED: 'bg-amber-100 text-amber-900 border-amber-300',
  DISCHARGED: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  DISPUTED: 'bg-purple-100 text-purple-900 border-purple-300',
  UNMATCHED: 'bg-orange-100 text-orange-900 border-orange-300',
  WAIVED: 'bg-slate-200 text-slate-700 border-slate-300',
  AMBIGUOUS: 'bg-yellow-100 text-yellow-900 border-yellow-300',
};

export const EncumbranceTimelineView: React.FC<EncumbranceTimelineViewProps> = ({
  propertyId,
}) => {
  const { canEditLineageAndEncumbrance } = useAuth();
  const [analysis, setAnalysis] = useState<PropertyEncumbranceAnalysisResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [selectedCharge, setSelectedCharge] = useState<EncumbranceRecord | null>(null);
  const [dischargeTxId, setDischargeTxId] = useState<string>('');
  const [releasedAmt, setReleasedAmt] = useState<string>('');
  const [isFullDischarge, setIsFullDischarge] = useState<boolean>(true);
  const [dischargeNotes, setDischargeNotes] = useState<string>('');

  const [adjDecision, setAdjDecision] = useState<string>('DISPUTED');
  const [adjNotes, setAdjNotes] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);

  const loadAnalysis = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getEncumbranceAnalysis(propertyId);
      setAnalysis(data);
      setSelectedCharge((prev) => {
        if (prev) {
          const refreshed = data.charges.find((c) => c.id === prev.id);
          if (refreshed) return refreshed;
        }
        return data.charges.length > 0 ? data.charges[0] : null;
      });
    } catch (err: any) {
      setError(err.message || 'Failed to load property encumbrance analysis.');
    } finally {
      setLoading(false);
    }
  }, [propertyId]);

  useEffect(() => {
    setSelectedCharge(null);
    loadAnalysis();
  }, [propertyId, loadAnalysis]);

  const handleCorrelateDischarge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCharge || !dischargeTxId.trim()) return;
    setSubmitting(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await api.correlateDischarge(selectedCharge.id, {
        discharge_transaction_id: dischargeTxId.trim(),
        released_amount: releasedAmt ? Number(releasedAmt) : undefined,
        is_full_discharge: isFullDischarge,
        notes: dischargeNotes.trim() || undefined,
      });
      setStatusMessage(res.message);
      setDischargeTxId('');
      setReleasedAmt('');
      setDischargeNotes('');
      await loadAnalysis();
    } catch (err: any) {
      setError(err.message || 'Discharge correlation failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleAdjudicateCharge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCharge || !adjNotes.trim()) return;
    setSubmitting(true);
    setError(null);
    setStatusMessage(null);
    try {
      const updated = await api.adjudicateEncumbrance(selectedCharge.id, {
        decision: adjDecision,
        reviewer_notes: adjNotes.trim(),
      });
      setStatusMessage(`Charge ${updated.id.slice(0, 8)} updated to ${updated.charge_status}.`);
      setAdjNotes('');
      setSelectedCharge(updated);
      await loadAnalysis();
    } catch (err: any) {
      setError(err.message || 'Encumbrance adjudication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !analysis) {
    return <div className="p-8 text-center text-sm text-slate-500">Loading encumbrance timeline...</div>;
  }

  return (
    <div className="space-y-5" aria-label="Encumbrance Timeline and Charge Reconciler">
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

      {/* Financial Liability KPI Cards */}
      {analysis && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Active / Unreleased Charges</div>
            <div className="text-2xl font-bold text-rose-700 mt-1">{analysis.active_charges_count}</div>
            <div className="text-xs text-slate-500 mt-1">Discharged: {analysis.discharged_charges_count} • Unmatched: {analysis.unmatched_charges_count}</div>
          </div>

          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Total Recorded Principal</div>
            <div className="text-lg font-bold text-slate-900 mt-1">
              {formatINR(analysis.financial_liability_summary.total_encumbered_principal)}
            </div>
            <div className="text-xs text-slate-500 mt-1">
              Released: {formatINR(analysis.financial_liability_summary.total_released_principal)}
            </div>
          </div>

          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Est. Remaining Principal</div>
            <div className="text-lg font-bold text-amber-700 mt-1">
              {formatINR(analysis.financial_liability_summary.estimated_remaining_principal)}
            </div>
            <span className="inline-block mt-1 text-[10px] font-bold px-2 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-300">
              {analysis.financial_liability_summary.balance_status}
            </span>
          </div>

          <div className="bg-amber-50 p-4 rounded-xl border border-amber-200 text-[11px] text-amber-900 leading-relaxed">
            <div className="font-bold uppercase tracking-wider mb-1">Statutory Balance Notice</div>
            {analysis.financial_liability_summary.balance_determination_notes}
          </div>
        </div>
      )}

      {/* Timeline & Reconciler Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Chronological Timeline List */}
        <div className="lg:col-span-2 space-y-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3 mb-4">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
                <CreditCard className="w-4 h-4 text-emerald-600" />
                <span>Encumbrance Certificate (EC) Chronological Timeline</span>
              </div>
              {analysis?.search_period_start && analysis?.search_period_end && (
                <span className="text-xs text-slate-500 flex items-center gap-1">
                  <Calendar className="w-3.5 h-3.5" />
                  {analysis.search_period_start} to {analysis.search_period_end}
                </span>
              )}
            </div>

            {!analysis || analysis.charges.length === 0 ? (
              <p className="text-xs text-slate-500 py-6 text-center">
                No Encumbrance Certificate entries recorded for this parcel. Absence of entries reflects examined EC records only and does not prove absence of off-record liabilities.
              </p>
            ) : (
              <div className="space-y-3 border-l-2 border-slate-200 pl-4 ml-2">
                {analysis.charges.map((c) => {
                  const isSelected = selectedCharge?.id === c.id;
                  return (
                    <div
                      key={c.id}
                      role="button"
                      tabIndex={0}
                      onClick={() => setSelectedCharge(c)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setSelectedCharge(c);
                        }
                      }}
                      className={`p-3.5 rounded-lg border transition cursor-pointer ${
                        isSelected
                          ? 'border-slate-900 bg-slate-50 shadow-sm'
                          : 'border-slate-200 bg-white hover:border-slate-300'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="font-bold text-sm text-slate-900">{c.claimant_name}</span>
                          <span className="ml-2 text-xs text-slate-500">({c.charge_nature})</span>
                        </div>
                        <span
                          className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                            CHARGE_STATUS_BADGE[c.charge_status] || CHARGE_STATUS_BADGE.UNMATCHED
                          }`}
                        >
                          {c.charge_status}
                        </span>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs text-slate-600 mt-2">
                        <div>
                          <span className="text-slate-400">Secured:</span>{' '}
                          <span className="font-semibold text-slate-800">{formatINR(c.encumbered_amount)}</span>
                        </div>
                        <div>
                          <span className="text-slate-400">Remaining:</span>{' '}
                          <span className="font-semibold text-slate-800">{formatINR(c.remaining_amount)}</span>
                        </div>
                        <div>
                          <span className="text-slate-400">EC Type:</span> {c.ec_type}
                        </div>
                      </div>

                      {c.encumbrance_properties.length > 1 && (
                        <div className="mt-2 pt-2 border-t border-slate-100 text-[11px] text-slate-600">
                          Multi-Parcel Mortgage Allocations ({c.encumbrance_properties.length} parcels):{' '}
                          {c.encumbrance_properties.map((ep) => ep.parcel_charge_status).join(', ')}
                        </div>
                      )}
                      {c.notes && (
                        <div className="mt-1.5 text-[11px] text-slate-500 italic">{c.notes}</div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Discrepancy Findings */}
          {analysis && analysis.discrepancies.length > 0 && (
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                <ShieldAlert className="w-4 h-4 text-rose-600" />
                EC Reconciliation Discrepancies ({analysis.discrepancies.length})
              </h3>
              {analysis.discrepancies.map((d, idx) => (
                <div key={idx} className="p-3 rounded-lg border border-slate-200 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{d.title}</span>
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded border ${SEVERITY_BADGE[d.severity] || SEVERITY_BADGE.HIGH}`}>
                      {d.severity}
                    </span>
                  </div>
                  <p className="text-slate-600 mt-1">{d.description}</p>
                  <p className="text-slate-500 italic mt-1">Action: {d.recommendation}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right Panel: Charge Reconciler & Adjudication Controls */}
        <div className="space-y-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5 mb-3">
              <Link2 className="w-4 h-4 text-emerald-600" />
              Charge Reconciler & Adjudication
            </h3>

            {!selectedCharge ? (
              <p className="text-xs text-slate-500 py-6 text-center">
                Select an encumbrance entry on the timeline to correlate a registered discharge or adjudicate status.
              </p>
            ) : !canEditLineageAndEncumbrance ? (
              <div className="text-xs text-slate-500 bg-slate-50 p-3 rounded-lg border border-slate-200">
                Selected Charge: <strong>{selectedCharge.claimant_name}</strong> ({selectedCharge.charge_status}).
                Read-only role cannot correlate discharges or adjudicate charge statuses.
              </div>
            ) : (
              <div className="space-y-5">
                <div className="p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs">
                  <div className="font-bold text-slate-900">{selectedCharge.claimant_name}</div>
                  <div className="text-slate-600">Status: {selectedCharge.charge_status}</div>
                </div>

                {/* Correlate Discharge Form */}
                <form onSubmit={handleCorrelateDischarge} className="space-y-2.5 border-b border-slate-100 pb-4">
                  <div className="text-xs font-semibold text-slate-800">Correlate Discharge / Reconveyance</div>
                  <input
                    type="text"
                    value={dischargeTxId}
                    onChange={(e) => setDischargeTxId(e.target.value)}
                    placeholder="Discharge RecordedTransaction UUID"
                    aria-label="Discharge transaction UUID"
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                    required
                  />
                  <div className="flex items-center gap-2">
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={releasedAmt}
                      onChange={(e) => setReleasedAmt(e.target.value)}
                      placeholder="Released amount (optional)"
                      className="flex-1 border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                    />
                    <label className="text-xs flex items-center gap-1 text-slate-700">
                      <input
                        type="checkbox"
                        checked={isFullDischarge}
                        onChange={(e) => setIsFullDischarge(e.target.checked)}
                      />
                      Full
                    </label>
                  </div>
                  <input
                    type="text"
                    value={dischargeNotes}
                    onChange={(e) => setDischargeNotes(e.target.value)}
                    placeholder="Receipt / Reconveyance citation notes"
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                  />
                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full py-1.5 px-3 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-50"
                  >
                    Correlate Discharge
                  </button>
                </form>

                {/* Manual Adjudicate Form */}
                <form onSubmit={handleAdjudicateCharge} className="space-y-2.5">
                  <div className="text-xs font-semibold text-slate-800">Manual Charge Adjudication</div>
                  <select
                    aria-label="Target charge status"
                    value={adjDecision}
                    onChange={(e) => setAdjDecision(e.target.value)}
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                  >
                    <option value="ACTIVE">ACTIVE</option>
                    <option value="DISPUTED">DISPUTED</option>
                    <option value="PARTIALLY_DISCHARGED">PARTIALLY_DISCHARGED</option>
                    <option value="DISCHARGED">DISCHARGED</option>
                    <option value="UNMATCHED">UNMATCHED</option>
                    <option value="AMBIGUOUS">AMBIGUOUS</option>
                    <option value="WAIVED">WAIVED</option>
                  </select>
                  <textarea
                    rows={2}
                    value={adjNotes}
                    onChange={(e) => setAdjNotes(e.target.value)}
                    placeholder="Mandatory audit justification (>=5 chars)..."
                    minLength={5}
                    required
                    className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                  />
                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full py-1.5 px-3 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50"
                  >
                    Update Charge Status
                  </button>
                </form>
              </div>
            )}
          </div>

          {analysis?.disclaimer && (
            <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-xl p-3 text-[11px] leading-relaxed">
              {analysis.disclaimer}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
