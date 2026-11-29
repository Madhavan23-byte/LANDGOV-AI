import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import {
  Document,
  DocumentPage,
  DocumentReviewStatusResponse,
  ExtractedField,
  ReviewDecision,
  VerifiedField,
} from '../../types/api';
import { PageViewer } from '../viewer/PageViewer';
import { useAuth } from '../../context/AuthContext';
import {
  ArrowLeft,
  Check,
  Edit2,
  X,
  Flag,
  HelpCircle,
  ShieldCheck,
  RefreshCw,
  AlertTriangle,
  Lock,
} from 'lucide-react';

interface ReviewWorkflowViewProps {
  documentId: string;
  onClose: () => void;
  onReviewCompleted: () => void;
}

export const ReviewWorkflowView: React.FC<ReviewWorkflowViewProps> = ({
  documentId,
  onClose,
  onReviewCompleted,
}) => {
  const { canReview, currentUser } = useAuth();

  const [doc, setDoc] = useState<Document | null>(null);
  const [pages, setPages] = useState<DocumentPage[]>([]);
  const [fields, setFields] = useState<ExtractedField[]>([]);
  const [verifiedFields, setVerifiedFields] = useState<VerifiedField[]>([]);
  const [reviewStatus, setReviewStatus] = useState<DocumentReviewStatusResponse | null>(null);

  const [selectedFieldId, setSelectedFieldId] = useState<string | null>(null);
  const [actionType, setActionType] = useState<ReviewDecision>('APPROVE');
  const [correctedValue, setCorrectedValue] = useState('');
  const [remarks, setRemarks] = useState('');

  const [loading, setLoading] = useState(true);
  const [submittingField, setSubmittingField] = useState(false);
  const [finalizingReview, setFinalizingReview] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadWorkflowData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [docData, pagesData, fieldsData, verifiedData, statusData] = await Promise.all([
        api.getDocument(documentId),
        api.getDocumentPages(documentId),
        api.getExtractedFields(documentId),
        api.getVerifiedFields(documentId).catch(() => ({ document_id: documentId, verified_fields: [] })),
        api.getDocumentReviewStatus(documentId).catch(() => null),
      ]);

      setDoc(docData);
      setPages(pagesData.pages || []);
      setFields(fieldsData.fields || []);
      setVerifiedFields(verifiedData.verified_fields || []);
      setReviewStatus(statusData);

      if (fieldsData.fields && fieldsData.fields.length > 0 && !selectedFieldId) {
        setSelectedFieldId(fieldsData.fields[0].id);
        setCorrectedValue(fieldsData.fields[0].raw_field_value);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load document review data.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadWorkflowData();
  }, [documentId]);

  const activeField = fields.find((f) => f.id === selectedFieldId);
  const activeVerified = verifiedFields.find((v) => v.extracted_field_id === selectedFieldId);

  // When active field changes, sync corrected value
  useEffect(() => {
    if (activeField) {
      setCorrectedValue(activeVerified ? activeVerified.verified_value : activeField.raw_field_value);
      setRemarks('');
      setActionType(activeVerified ? 'APPROVE' : 'APPROVE');
    }
  }, [selectedFieldId]);

  const handleFieldDecisionSubmit = async () => {
    if (!activeField || !canReview) return;

    if (actionType === 'CORRECT' && !correctedValue.trim()) {
      alert('Please enter a corrected value for the field.');
      return;
    }

    setSubmittingField(true);
    setError(null);
    try {
      await api.patchFieldVerification(activeField.id, {
        decision: actionType,
        corrected_value: actionType === 'CORRECT' ? correctedValue.trim() : undefined,
        remarks: remarks.trim() || undefined,
      });

      // Reload verified fields and status
      const [verRes, statusRes] = await Promise.all([
        api.getVerifiedFields(documentId),
        api.getDocumentReviewStatus(documentId),
      ]);
      setVerifiedFields(verRes.verified_fields);
      setReviewStatus(statusRes);

      // Auto-advance to next unverified field
      const nextUnverified = fields.find(
        (f) => f.id !== activeField.id && !verRes.verified_fields.some((v) => v.extracted_field_id === f.id)
      );
      if (nextUnverified) {
        setSelectedFieldId(nextUnverified.id);
      }
    } catch (err: any) {
      if (err.status === 409) {
        setError('Concurrency Conflict: Document version was updated by another officer. Refreshing state.');
        loadWorkflowData();
      } else {
        setError(err.message || 'Failed to submit field decision.');
      }
    } finally {
      setSubmittingField(false);
    }
  };

  const handleFinalizeDocumentReview = async () => {
    if (!doc || !reviewStatus || !canReview) return;

    setFinalizingReview(true);
    setError(null);
    try {
      await api.submitDocumentReview(documentId, {
        overall_decision: 'ACCEPTED',
        remarks: 'Batch verified and certified by certified human reviewer',
        version: reviewStatus.current_version,
      });
      alert('Document review sign-off completed! Immutable version snapshot created.');
      onReviewCompleted();
    } catch (err: any) {
      if (err.status === 409) {
        setError('Concurrency Conflict: Version mismatch detected. Please reload.');
        loadWorkflowData();
      } else {
        setError(err.message || 'Failed to finalize document review.');
      }
    } finally {
      setFinalizingReview(false);
    }
  };

  if (loading) {
    return (
      <div className="py-20 text-center text-slate-400">
        <RefreshCw className="w-8 h-8 animate-spin mx-auto mb-3" />
        <p className="text-sm">Preparing review workspace...</p>
      </div>
    );
  }

  if (error && !doc) {
    return (
      <div className="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-sm space-y-3">
        <div className="font-semibold">Review Error</div>
        <p>{error}</p>
        <button onClick={onClose} className="underline text-xs">Back to Queue</button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Top Workflow Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="flex items-center gap-2">
          <button
            onClick={onClose}
            className="p-1 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded transition"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <h1 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <span>Review: {doc?.original_filename}</span>
              <span className="text-xs font-mono font-normal bg-slate-100 text-slate-700 px-2 py-0.5 rounded border">
                {doc?.document_type}
              </span>
            </h1>
            <div className="text-[11px] text-slate-500">
              Reviewer: <strong>{currentUser.full_name}</strong> ({currentUser.role})
            </div>
          </div>
        </div>

        {/* Progress & Finalize Button */}
        <div className="flex items-center gap-3">
          {reviewStatus && (
            <div className="text-right">
              <div className="text-[11px] text-slate-500 font-medium">
                {reviewStatus.verified_fields} of {reviewStatus.total_fields} Verified (
                {Math.round(reviewStatus.completion_percentage)}%)
              </div>
              <div className="w-36 h-2 bg-slate-100 rounded-full overflow-hidden mt-0.5 border border-slate-200">
                <div
                  className="h-full bg-emerald-500 rounded-full transition-all duration-300"
                  style={{ width: `${reviewStatus.completion_percentage}%` }}
                />
              </div>
            </div>
          )}

          <button
            onClick={handleFinalizeDocumentReview}
            disabled={finalizingReview || !canReview}
            className="inline-flex items-center gap-1.5 px-4 py-2 bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-bold rounded-lg shadow-sm transition disabled:opacity-40"
          >
            <ShieldCheck className="w-4 h-4" />
            {finalizingReview ? 'Finalizing...' : 'Finalize & Sign-Off'}
          </button>
        </div>
      </div>

      {!canReview && (
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg text-amber-900 text-xs flex items-center gap-2">
          <Lock className="w-4 h-4 text-amber-600 flex-shrink-0" />
          <span>
            Read-only Inspection Mode: Role <strong>{currentUser.role}</strong> does not possess field sign-off
            privileges.
          </span>
        </div>
      )}

      {error && (
        <div className="p-3 bg-rose-50 border border-rose-200 rounded-lg text-rose-800 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-rose-600 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Split Pane: Page Viewer Left, Field Review Right */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left 7 Columns: Interactive Page Viewer */}
        <div className="lg:col-span-7">
          <PageViewer
            documentId={documentId}
            pages={pages}
            extractedFields={fields}
            selectedFieldId={selectedFieldId}
            onSelectField={(id) => setSelectedFieldId(id)}
          />
        </div>

        {/* Right 5 Columns: Field Decision Cards & Field List */}
        <div className="lg:col-span-5 space-y-4">
          {/* Active Field Verification Decision Card */}
          {activeField ? (
            <div className="bg-white rounded-xl border-2 border-slate-900 shadow-md p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <div>
                  <span className="text-[10px] font-bold uppercase text-slate-500 tracking-wider">
                    Target Entity Key
                  </span>
                  <h3 className="text-base font-bold text-slate-900">{activeField.field_key}</h3>
                </div>
                <div className="text-right">
                  <span
                    className={`text-xs font-bold px-2 py-0.5 rounded-full ${
                      activeField.confidence_score >= 85
                        ? 'bg-emerald-100 text-emerald-800'
                        : activeField.confidence_score >= 70
                        ? 'bg-amber-100 text-amber-800'
                        : 'bg-rose-100 text-rose-800'
                    }`}
                  >
                    {activeField.confidence_score.toFixed(1)}% Machine Conf
                  </span>
                  {activeVerified && (
                    <div className="text-[10px] text-emerald-600 font-bold mt-1">✓ Verified</div>
                  )}
                </div>
              </div>

              {/* Machine Extraction Value */}
              <div className="bg-slate-50 p-3 rounded-lg border border-slate-200">
                <span className="text-[10px] text-slate-400 block uppercase font-semibold">
                  Raw Machine Extraction (OCR)
                </span>
                <span className="font-mono text-sm font-bold text-slate-800">
                  {activeField.raw_field_value}
                </span>
              </div>

              {/* Action Buttons: APPROVE, CORRECT, REJECT, FLAGGED, UNREADABLE */}
              <div className="space-y-2">
                <label className="block text-xs font-semibold text-slate-700">
                  Reviewer Determination:
                </label>
                <div className="grid grid-cols-3 gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setActionType('APPROVE');
                      setCorrectedValue(activeField.raw_field_value);
                    }}
                    className={`px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 border transition ${
                      actionType === 'APPROVE'
                        ? 'bg-emerald-600 text-white border-emerald-600 shadow'
                        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    <Check className="w-3.5 h-3.5" /> Approve
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionType('CORRECT')}
                    className={`px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 border transition ${
                      actionType === 'CORRECT'
                        ? 'bg-blue-600 text-white border-blue-600 shadow'
                        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    <Edit2 className="w-3.5 h-3.5" /> Correct
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionType('REJECT')}
                    className={`px-3 py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 border transition ${
                      actionType === 'REJECT'
                        ? 'bg-rose-600 text-white border-rose-600 shadow'
                        : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    <X className="w-3.5 h-3.5" /> Reject
                  </button>
                </div>

                <div className="grid grid-cols-2 gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => setActionType('FLAGGED')}
                    className={`px-2.5 py-1.5 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 border transition ${
                      actionType === 'FLAGGED'
                        ? 'bg-amber-500 text-white border-amber-500'
                        : 'bg-white text-slate-600 border-slate-200'
                    }`}
                  >
                    <Flag className="w-3 h-3" /> Flag for Review
                  </button>

                  <button
                    type="button"
                    onClick={() => setActionType('UNREADABLE')}
                    className={`px-2.5 py-1.5 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 border transition ${
                      actionType === 'UNREADABLE'
                        ? 'bg-slate-700 text-white border-slate-700'
                        : 'bg-white text-slate-600 border-slate-200'
                    }`}
                  >
                    <HelpCircle className="w-3 h-3" /> Mark Unreadable
                  </button>
                </div>
              </div>

              {/* Correction Input if CORRECT */}
              {actionType === 'CORRECT' && (
                <div className="space-y-1">
                  <label className="block text-xs font-semibold text-blue-900">
                    Corrected Authoritative Value:
                  </label>
                  <input
                    type="text"
                    value={correctedValue}
                    onChange={(e) => setCorrectedValue(e.target.value)}
                    placeholder="Enter verified value..."
                    className="w-full text-xs px-3 py-2 border-2 border-blue-400 rounded-lg bg-blue-50/30 focus:outline-none focus:ring-2 focus:ring-blue-500 font-semibold"
                  />
                </div>
              )}

              {/* Justification remarks */}
              <div className="space-y-1">
                <label className="block text-[11px] font-semibold text-slate-600">
                  Reviewer Remarks / Audit Justification (Required for corrections):
                </label>
                <input
                  type="text"
                  value={remarks}
                  onChange={(e) => setRemarks(e.target.value)}
                  placeholder="e.g. Verified against physical register page 14..."
                  className="w-full text-xs px-3 py-1.5 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-500"
                />
              </div>

              {/* Action Submit */}
              <button
                type="button"
                onClick={handleFieldDecisionSubmit}
                disabled={submittingField || !canReview}
                className="w-full py-2.5 rounded-lg bg-slate-900 text-white font-bold text-xs hover:bg-slate-800 disabled:opacity-40 transition shadow"
              >
                {submittingField ? 'Submitting Decision...' : `Confirm Decision: ${actionType}`}
              </button>
            </div>
          ) : (
            <div className="p-8 text-center text-slate-400 bg-white rounded-xl border border-slate-200 text-xs">
              Select an extracted field below to verify or correct.
            </div>
          )}

          {/* List of All Fields with Status Badges */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-4 space-y-2">
            <h4 className="text-xs font-bold text-slate-700 uppercase tracking-wider mb-2">
              Document Entities Checklist
            </h4>
            <div className="space-y-1.5 max-h-72 overflow-y-auto pr-1">
              {fields.map((f) => {
                const isSelected = f.id === selectedFieldId;
                const vf = verifiedFields.find((v) => v.extracted_field_id === f.id);
                return (
                  <div
                    key={f.id}
                    onClick={() => setSelectedFieldId(f.id)}
                    className={`p-2.5 rounded-lg border text-xs cursor-pointer transition flex items-center justify-between ${
                      isSelected
                        ? 'border-slate-900 bg-slate-50 shadow-sm font-semibold'
                        : 'border-slate-200 hover:border-slate-300'
                    }`}
                  >
                    <div>
                      <div className="text-[11px] font-bold text-slate-700">{f.field_key}</div>
                      <div className="text-slate-900 truncate max-w-[200px]">
                        {vf ? vf.verified_value : f.raw_field_value}
                      </div>
                    </div>
                    <div>
                      {vf ? (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                          ✓ Verified
                        </span>
                      ) : (
                        <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-100 text-slate-500">
                          Pending
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
