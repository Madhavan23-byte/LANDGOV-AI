import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Award,
  CheckCircle2,
  Download,
  FileText,
  Lock,
  Play,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { TitleExaminationReport, TitleReportExportResponse } from '../../types/api';
import { CLASSIFICATION_STYLES, SEVERITY_BADGE } from './titleWorkspaceUtils';

interface TitleReportViewerProps {
  propertyId: string;
}

export const TitleReportViewer: React.FC<TitleReportViewerProps> = ({ propertyId }) => {
  const { currentUser, canGenerateReport, canApproveReport } = useAuth();

  const [reports, setReports] = useState<TitleExaminationReport[]>([]);
  const [selectedReport, setSelectedReport] = useState<TitleExaminationReport | null>(null);
  const [searchPeriodYears, setSearchPeriodYears] = useState<number>(30);
  const [loading, setLoading] = useState<boolean>(false);
  const [generating, setGenerating] = useState<boolean>(false);
  const [approving, setApproving] = useState<boolean>(false);
  const [approvalNotes, setApprovalNotes] = useState<string>('');
  const [exportPreview, setExportPreview] = useState<TitleReportExportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadReports = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await api.getTitleReportsByProperty(propertyId, 50, 0);
      setReports(resp.items);
      if (resp.items.length > 0) {
        setSelectedReport((prev) => {
          if (prev) {
            const refreshed = resp.items.find((r) => r.id === prev.id);
            if (refreshed) return refreshed;
          }
          return resp.items[0];
        });
      } else {
        setSelectedReport(null);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load Title Examination Reports.');
    } finally {
      setLoading(false);
    }
  }, [propertyId]);

  useEffect(() => {
    setSelectedReport(null);
    setExportPreview(null);
    loadReports();
  }, [propertyId, loadReports]);

  const handleGenerateReport = async () => {
    setGenerating(true);
    setError(null);
    setStatusMessage(null);
    setExportPreview(null);
    try {
      const created = await api.generateTitleReport({
        property_id: propertyId,
        search_period_years: searchPeriodYears,
        include_disputed: true,
        extent_variance_threshold: 5.0,
      });
      setStatusMessage(`Generated Title Examination Report ${created.report_reference_no}.`);
      setSelectedReport(created);
      await loadReports();
    } catch (err: any) {
      setError(err.message || 'Report generation failed.');
    } finally {
      setGenerating(false);
    }
  };

  const handleApprove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedReport) return;
    if (approvalNotes.trim().length < 5) {
      setError('Supervisory review notes must be at least 5 characters.');
      return;
    }
    setApproving(true);
    setError(null);
    setStatusMessage(null);
    try {
      const updated = await api.approveTitleReport(selectedReport.id, approvalNotes.trim());
      setSelectedReport(updated);
      setApprovalNotes('');
      setStatusMessage(`Report ${updated.report_reference_no} approved and cryptographically locked.`);
      await loadReports();
    } catch (err: any) {
      setError(err.message || 'Approval failed.');
    } finally {
      setApproving(false);
    }
  };

  const handleExport = async (format: 'MARKDOWN' | 'TEXT' | 'JSON') => {
    if (!selectedReport) return;
    setError(null);
    try {
      const res = await api.exportTitleReport(selectedReport.id, format);
      setExportPreview(res);
    } catch (err: any) {
      setError(err.message || `Export (${format}) failed.`);
    }
  };

  const clsStyle = selectedReport
    ? CLASSIFICATION_STYLES[selectedReport.analytical_classification] ||
      CLASSIFICATION_STYLES.POTENTIAL_ISSUES_REQUIRING_REVIEW
    : null;

  const isSamePreparer =
    selectedReport !== null && selectedReport.prepared_by_user_id === currentUser.id;
  const isApproved = selectedReport !== null && Boolean(selectedReport.approved_by_user_id);

  return (
    <div className="space-y-5" aria-label="Title Examination Report Viewer">
      {/* Control Toolbar */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
            <FileText className="w-4 h-4 text-emerald-600" />
            <span>Title Examination Reports</span>
          </div>

          {reports.length > 0 && (
            <select
              aria-label="Select historical title examination report"
              value={selectedReport?.id || ''}
              onChange={(e) => {
                const match = reports.find((r) => r.id === e.target.value) || null;
                setSelectedReport(match);
                setExportPreview(null);
              }}
              className="border border-slate-300 rounded-md px-2.5 py-1 text-xs bg-white text-slate-800"
            >
              {reports.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.report_reference_no} — {r.analytical_classification} (
                  {r.approved_by_user_id ? 'APPROVED' : 'PENDING'})
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs text-slate-600 flex items-center gap-1.5">
            <span>Window (yrs):</span>
            <input
              aria-label="Report search period years"
              type="number"
              min={1}
              max={100}
              value={searchPeriodYears}
              onChange={(e) =>
                setSearchPeriodYears(Math.max(1, Math.min(100, Number(e.target.value) || 30)))
              }
              className="w-16 border border-slate-300 rounded-md px-2 py-1 text-xs"
            />
          </label>

          {canGenerateReport && (
            <button
              type="button"
              onClick={handleGenerateReport}
              disabled={generating}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5 text-emerald-400" />
              {generating ? 'Generating TSR...' : 'Generate Title Report'}
            </button>
          )}
        </div>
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

      {loading && !selectedReport ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading Title Examination Reports...</div>
      ) : !selectedReport ? (
        <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-xs text-slate-500">
          No Title Examination Reports generated for this property yet. Authorized officers can click{' '}
          <strong>Generate Title Report</strong> above.
        </div>
      ) : (
        <div className="space-y-5">
          {/* Classification & Integrity Index Banner */}
          {clsStyle && (
            <div className={`rounded-xl border p-5 shadow-sm ${clsStyle.border} ${clsStyle.bg}`}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1.5 max-w-2xl">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold text-slate-700 bg-white px-2.5 py-0.5 rounded border border-slate-300">
                      {selectedReport.report_reference_no}
                    </span>
                    <span className={`text-xs font-bold px-2.5 py-0.5 rounded border ${clsStyle.badge}`}>
                      {selectedReport.analytical_classification}
                    </span>
                    {isApproved ? (
                      <span className="inline-flex items-center gap-1 text-xs font-bold px-2.5 py-0.5 rounded bg-emerald-700 text-white">
                        <Lock className="w-3 h-3" /> APPROVED & LOCKED
                      </span>
                    ) : (
                      <span className="text-xs font-semibold px-2.5 py-0.5 rounded bg-amber-200 text-amber-900">
                        PENDING SUPERVISORY APPROVAL
                      </span>
                    )}
                  </div>
                  <h3 className="text-base font-bold text-slate-900">{clsStyle.label}</h3>
                  <p className="text-xs text-slate-700">
                    Search Window: {selectedReport.search_period_years} Years ({selectedReport.search_start_date} to{' '}
                    {selectedReport.search_end_date}) • Non-Guarantee Analytical Assessment
                  </p>
                </div>

                {/* Heuristic Index Gauge */}
                <div className="bg-white rounded-xl border border-slate-200 px-4 py-3 text-center min-w-[170px] shadow-sm">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                    Title Integrity Index
                  </div>
                  <div className="text-3xl font-extrabold text-slate-900 mt-0.5">
                    {selectedReport.title_integrity_index}
                    <span className="text-sm font-normal text-slate-400"> / 100</span>
                  </div>
                  <div className="text-[10px] text-slate-500 mt-1">Institutional Analytical Heuristic</div>
                </div>
              </div>

              <div className="mt-3 pt-3 border-t border-slate-200/70 text-[11px] text-slate-700">
                <strong>Methodology Notice:</strong> {selectedReport.score_methodology_notice}
              </div>
            </div>
          )}

          {/* Export Buttons */}
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
            <div className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
              <Download className="w-4 h-4 text-slate-500" />
              <span>Export Audit Package:</span>
            </div>
            <div className="flex items-center gap-2">
              {(['MARKDOWN', 'TEXT', 'JSON'] as const).map((fmt) => (
                <button
                  key={fmt}
                  type="button"
                  onClick={() => handleExport(fmt)}
                  className="px-3 py-1 rounded-md border border-slate-300 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-slate-800 transition"
                >
                  Preview / Export {fmt}
                </button>
              ))}
            </div>
          </div>

          {exportPreview && (
            <div className="bg-slate-900 text-slate-100 rounded-xl p-4 shadow-inner space-y-2">
              <div className="flex items-center justify-between text-xs border-b border-slate-700 pb-2">
                <span className="font-mono font-semibold text-emerald-400">
                  {exportPreview.report_reference_no} ({exportPreview.export_format})
                </span>
                <button
                  type="button"
                  onClick={() => setExportPreview(null)}
                  className="text-slate-400 hover:text-white"
                >
                  Close Preview
                </button>
              </div>
              <pre className="text-xs whitespace-pre-wrap max-h-72 overflow-y-auto font-mono leading-relaxed">
                {exportPreview.content}
              </pre>
            </div>
          )}

          {/* Core Report Details Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Examined Coverage & Limitations */}
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
              <h4 className="font-bold uppercase tracking-wider text-slate-600">
                Examined Records Coverage & Scope Limitations
              </h4>
              <div className="grid grid-cols-2 gap-2 bg-slate-50 p-3 rounded-lg border border-slate-200">
                <div>
                  <span className="text-slate-500">Total Examined:</span>{' '}
                  <strong>{selectedReport.examined_records_coverage?.total_documents_examined ?? 0}</strong>
                </div>
                <div>
                  <span className="text-slate-500">Instruments:</span>{' '}
                  <strong>{selectedReport.examined_records_coverage?.total_instruments_count ?? 0}</strong>
                </div>
                <div>
                  <span className="text-slate-500">Revenue Records:</span>{' '}
                  <strong>{selectedReport.examined_records_coverage?.total_revenue_documents_count ?? 0}</strong>
                </div>
                <div>
                  <span className="text-slate-500">Encumbrances:</span>{' '}
                  <strong>{selectedReport.examined_records_coverage?.total_encumbrance_records_count ?? 0}</strong>
                </div>
                <div className="col-span-2">
                  <span className="text-slate-500">Date Span:</span>{' '}
                  <strong>{selectedReport.examined_records_coverage?.date_range || 'N/A'}</strong>
                </div>
                {Array.isArray(selectedReport.examined_records_coverage?.missing_document_types) &&
                  selectedReport.examined_records_coverage.missing_document_types.length > 0 && (
                    <div className="col-span-2 text-amber-800 font-medium">
                      Missing Document Categories:{' '}
                      {selectedReport.examined_records_coverage.missing_document_types.join(', ')}
                    </div>
                  )}
              </div>

              <div className="text-slate-700 whitespace-pre-line bg-slate-50 p-3 rounded-lg border border-slate-200 leading-relaxed">
                {selectedReport.examination_limitations}
              </div>
            </div>

            {/* Dual-Custody Supervisory Approval Panel + Red Flags */}
            <div className="space-y-4">
              {/* Approval Workflow Box */}
              <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-3 text-xs">
                <h4 className="font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4 text-emerald-600" />
                  Dual-Custody Supervisory Sign-Off
                </h4>

                <div className="bg-slate-50 p-3 rounded-lg border border-slate-200 space-y-1">
                  <div>
                    <span className="text-slate-500">Prepared By UUID:</span>{' '}
                    <span className="font-mono text-slate-800">{selectedReport.prepared_by_user_id}</span>
                  </div>
                  {isApproved ? (
                    <>
                      <div className="text-emerald-800 font-semibold flex items-center gap-1">
                        <Award className="w-3.5 h-3.5" />
                        Approved By Supervisor UUID:{' '}
                        <span className="font-mono">{selectedReport.approved_by_user_id}</span>
                      </div>
                      <div className="text-slate-600">Approved At: {selectedReport.approved_at}</div>
                    </>
                  ) : canApproveReport ? (
                    isSamePreparer ? (
                      <div className="mt-2 p-2.5 rounded bg-amber-50 border border-amber-300 text-amber-900 font-medium">
                        Dual-Custody Enforcement: You prepared this report and cannot approve your own examination report. Switch to a distinct SUPERVISOR or ADMIN profile.
                      </div>
                    ) : (
                      <form onSubmit={handleApprove} className="mt-2 space-y-2.5 pt-2 border-t border-slate-200">
                        <textarea
                          rows={2}
                          minLength={5}
                          required
                          value={approvalNotes}
                          onChange={(e) => setApprovalNotes(e.target.value)}
                          placeholder="Mandatory supervisory review sign-off notes..."
                          aria-label="Supervisory approval notes"
                          className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                        />
                        <button
                          type="submit"
                          disabled={approving}
                          className="w-full py-2 px-3 rounded-lg bg-emerald-700 text-white font-semibold hover:bg-emerald-800 disabled:opacity-50"
                        >
                          {approving ? 'Signing & Locking...' : 'Approve & Lock Title Examination Report'}
                        </button>
                      </form>
                    )
                  ) : (
                    <div className="text-slate-600 italic mt-1">
                      Awaiting independent SUPERVISOR or ADMIN approval.
                    </div>
                  )}
                </div>
              </div>

              {/* Red Flags Box */}
              <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm space-y-2.5 text-xs">
                <h4 className="font-bold uppercase tracking-wider text-slate-600">
                  Red Flags & Documentary Risk Register ({selectedReport.red_flags.length})
                </h4>
                {selectedReport.red_flags.length === 0 ? (
                  <p className="text-emerald-700">Zero material red flags recorded in examined documents.</p>
                ) : (
                  <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                    {selectedReport.red_flags.map((rf, idx) => (
                      <div key={idx} className="p-2.5 rounded-lg border border-slate-200 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-slate-900">{rf.code}</span>
                          <span
                            className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${
                              SEVERITY_BADGE[rf.severity] || SEVERITY_BADGE.HIGH
                            }`}
                          >
                            {rf.severity}
                          </span>
                        </div>
                        <p className="text-slate-700">{rf.description}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Mandatory Statutory Legal Disclaimers */}
          <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 text-[11px] text-amber-950 whitespace-pre-line leading-relaxed">
            {selectedReport.statutory_disclaimers}
          </div>
        </div>
      )}
    </div>
  );
};
