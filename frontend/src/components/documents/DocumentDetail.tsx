import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import {
  Document,
  DocumentPage,
  ExtractedField,
  IntegrityCheckResponse,
  OCRResult,
  VerifiedField,
  DocumentVersionResponse,
  ReviewRecord,
} from '../../types/api';
import { PageViewer } from '../viewer/PageViewer';
import { OCRStream } from '../viewer/OCRStream';
import { TagManager } from './TagManager';
import {
  ArrowLeft,
  Download,
  ShieldCheck,
  ShieldAlert,
  Clock,
  CheckCircle2,
  RefreshCw,
  Layers,
  FileCheck2,
  FileCode,
  History,
  Tag,
  AlertTriangle,
} from 'lucide-react';

interface DocumentDetailProps {
  documentId: string;
  onBack: () => void;
  onOpenReview: (docId: string) => void;
}

export const DocumentDetail: React.FC<DocumentDetailProps> = ({
  documentId,
  onBack,
  onOpenReview,
}) => {
  const [doc, setDoc] = useState<Document | null>(null);
  const [pages, setPages] = useState<DocumentPage[]>([]);
  const [ocrResults, setOcrResults] = useState<OCRResult[]>([]);
  const [extractedFields, setExtractedFields] = useState<ExtractedField[]>([]);
  const [verifiedFields, setVerifiedFields] = useState<VerifiedField[]>([]);
  const [versions, setVersions] = useState<DocumentVersionResponse[]>([]);
  const [reviews, setReviews] = useState<ReviewRecord[]>([]);
  const [tags, setTags] = useState<string[]>([]);

  const [activeSubTab, setActiveSubTab] = useState<'viewer' | 'fields' | 'verified' | 'ocr' | 'history'>('viewer');
  const [selectedFieldId, setSelectedFieldId] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Integrity Verification state
  const [verifyingIntegrity, setVerifyingIntegrity] = useState(false);
  const [integrityResult, setIntegrityResult] = useState<IntegrityCheckResponse | null>(null);

  const loadDocumentData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [docData, pagesData, ocrData, fieldsData, verifiedData, versionsData, reviewsData, tagsData] =
        await Promise.all([
          api.getDocument(documentId),
          api.getDocumentPages(documentId),
          api.getOCRResults(documentId).catch(() => ({ document_id: documentId, ocr_results: [] })),
          api.getExtractedFields(documentId).catch(() => ({ document_id: documentId, total_fields: 0, fields: [] })),
          api.getVerifiedFields(documentId).catch(() => ({ document_id: documentId, verified_fields: [] })),
          api.getDocumentVersions(documentId).catch(() => ({ document_id: documentId, total_versions: 0, versions: [] })),
          api.getReviewHistory(documentId).catch(() => ({ document_id: documentId, reviews: [] })),
          api.getDocumentTags(documentId).catch(() => ({ document_id: documentId, total_tags: 0, tags: [] })),
        ]);

      setDoc(docData);
      setPages(pagesData.pages || []);
      setOcrResults(ocrData.ocr_results || []);
      setExtractedFields(fieldsData.fields || []);
      setVerifiedFields(verifiedData.verified_fields || []);
      setVersions(versionsData.versions || []);
      setReviews(reviewsData.reviews || []);
      setTags(tagsData.tags || []);
    } catch (err: any) {
      setError(err.message || 'Failed to load document details.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDocumentData();
  }, [documentId]);

  const handleVerifyIntegrity = async () => {
    setVerifyingIntegrity(true);
    try {
      const res = await api.verifyIntegrity(documentId);
      setIntegrityResult(res);
    } catch (err: any) {
      alert(`Integrity verification failed: ${err.message}`);
    } finally {
      setVerifyingIntegrity(false);
    }
  };

  if (loading) {
    return (
      <div className="py-20 text-center text-slate-400">
        <RefreshCw className="w-8 h-8 animate-spin mx-auto mb-3 text-slate-400" />
        <p className="text-sm">Loading document repository record...</p>
      </div>
    );
  }

  if (error || !doc) {
    return (
      <div className="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-sm space-y-3">
        <div className="font-semibold">Error Loading Document</div>
        <p>{error || 'Document not found.'}</p>
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1 text-xs font-semibold underline"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Return to list
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Back button and breadcrumb */}
      <div className="flex items-center justify-between">
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 transition"
        >
          <ArrowLeft className="w-4 h-4" /> Back to Repository
        </button>

        <div className="flex items-center gap-2">
          {/* Integrity Check Button */}
          <button
            onClick={handleVerifyIntegrity}
            disabled={verifyingIntegrity}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 rounded-lg text-xs font-medium bg-white hover:bg-slate-50 text-slate-700 transition"
          >
            {verifyingIntegrity ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
            )}
            Verify SHA-256 Integrity
          </button>

          {/* Download Original File */}
          <a
            href={api.getOriginalDownloadUrl(doc.id)}
            download={doc.original_filename}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 rounded-lg text-xs font-medium bg-white hover:bg-slate-50 text-slate-700 transition"
          >
            <Download className="w-3.5 h-3.5" />
            Download Original
          </a>

          {/* Open Review Action */}
          <button
            onClick={() => onOpenReview(doc.id)}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 bg-slate-900 text-white rounded-lg text-xs font-semibold hover:bg-slate-800 transition shadow-sm"
          >
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
            Review & Sign-Off
          </button>
        </div>
      </div>

      {/* Cryptographic Integrity Verification Banner */}
      {integrityResult && (
        <div
          className={`p-4 rounded-xl border flex items-center justify-between text-xs ${
            integrityResult.is_valid
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-rose-50 border-rose-200 text-rose-900'
          }`}
        >
          <div className="flex items-center gap-3">
            {integrityResult.is_valid ? (
              <ShieldCheck className="w-5 h-5 text-emerald-600 flex-shrink-0" />
            ) : (
              <ShieldAlert className="w-5 h-5 text-rose-600 flex-shrink-0" />
            )}
            <div>
              <div className="font-bold">
                {integrityResult.is_valid
                  ? 'Cryptographic Integrity Verified: Invariant Bit-Preserved'
                  : 'INTEGRITY COMPROMISED: SHA-256 MISMATCH'}
              </div>
              <div className="font-mono text-[11px] mt-0.5 opacity-90">
                Calculated: {integrityResult.actual_sha256} | Expected: {integrityResult.expected_sha256}
              </div>
            </div>
          </div>
          <button
            onClick={() => setIntegrityResult(null)}
            className="text-xs opacity-60 hover:opacity-100 font-semibold ml-4"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Document Metadata Hero Card */}
      <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold text-slate-900">{doc.original_filename}</h1>
              <span className="font-mono text-xs bg-slate-100 text-slate-700 px-2 py-0.5 rounded border">
                {doc.document_type}
              </span>
            </div>
            <div className="text-xs text-slate-500 font-mono mt-1">
              File Number: <strong className="text-slate-800">{doc.file_number || 'UNASSIGNED'}</strong> • Ingested:{' '}
              {new Date(doc.created_at).toLocaleString()}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span
              className={`text-xs font-semibold px-2.5 py-1 rounded-full uppercase ${
                doc.processing_status === 'VERIFIED'
                  ? 'bg-emerald-100 text-emerald-800'
                  : doc.processing_status === 'PENDING_REVIEW'
                  ? 'bg-amber-100 text-amber-800'
                  : doc.processing_status === 'REJECTED'
                  ? 'bg-rose-100 text-rose-800'
                  : 'bg-slate-100 text-slate-700'
              }`}
            >
              {doc.processing_status.replace('_', ' ')}
            </span>
          </div>
        </div>

        {/* Technical Details Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs bg-slate-50 p-3 rounded-lg border border-slate-100">
          <div>
            <span className="text-slate-400 block text-[10px] uppercase">Storage SHA-256</span>
            <span className="font-mono text-slate-700 break-all text-[11px]">{doc.sha256_hash}</span>
          </div>
          <div>
            <span className="text-slate-400 block text-[10px] uppercase">File Metrics</span>
            <span className="text-slate-700 font-medium">
              {(doc.file_size_bytes / 1024).toFixed(1)} KB • {doc.mime_type}
            </span>
          </div>
          <div>
            <span className="text-slate-400 block text-[10px] uppercase">Decomposition</span>
            <span className="text-slate-700 font-medium">{doc.total_pages} Page Raster(s) @ 300 DPI</span>
          </div>
          <div>
            <span className="text-slate-400 block text-[10px] uppercase">Evidence Base</span>
            <span className="text-slate-700 font-medium">
              {extractedFields.length} Extracted Fields • {verifiedFields.length} Verified
            </span>
          </div>
        </div>

        {/* Tag Manager */}
        <TagManager documentId={doc.id} tags={tags} onTagsUpdated={setTags} />
      </div>

      {/* Sub-Navigation Tabs */}
      <div className="flex border-b border-slate-200 gap-1 text-xs">
        <button
          onClick={() => setActiveSubTab('viewer')}
          className={`flex items-center gap-1.5 px-4 py-2.5 font-medium border-b-2 transition ${
            activeSubTab === 'viewer'
              ? 'border-slate-900 text-slate-900 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <Layers className="w-4 h-4" /> Page Viewer & OpenCV Enhanced
        </button>
        <button
          onClick={() => setActiveSubTab('fields')}
          className={`flex items-center gap-1.5 px-4 py-2.5 font-medium border-b-2 transition ${
            activeSubTab === 'fields'
              ? 'border-slate-900 text-slate-900 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <FileCheck2 className="w-4 h-4" /> Extracted Structured Fields ({extractedFields.length})
        </button>
        <button
          onClick={() => setActiveSubTab('verified')}
          className={`flex items-center gap-1.5 px-4 py-2.5 font-medium border-b-2 transition ${
            activeSubTab === 'verified'
              ? 'border-slate-900 text-slate-900 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <CheckCircle2 className="w-4 h-4 text-emerald-600" /> Human Verified Fields ({verifiedFields.length})
        </button>
        <button
          onClick={() => setActiveSubTab('ocr')}
          className={`flex items-center gap-1.5 px-4 py-2.5 font-medium border-b-2 transition ${
            activeSubTab === 'ocr'
              ? 'border-slate-900 text-slate-900 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <FileCode className="w-4 h-4" /> Raw OCR Text Stream
        </button>
        <button
          onClick={() => setActiveSubTab('history')}
          className={`flex items-center gap-1.5 px-4 py-2.5 font-medium border-b-2 transition ${
            activeSubTab === 'history'
              ? 'border-slate-900 text-slate-900 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <History className="w-4 h-4" /> Version Snapshots & Audit ({versions.length})
        </button>
      </div>

      {/* Sub-Tab Content Views */}
      {activeSubTab === 'viewer' && (
        <PageViewer
          documentId={doc.id}
          pages={pages}
          extractedFields={extractedFields}
          selectedFieldId={selectedFieldId}
          onSelectField={(id) => setSelectedFieldId(id)}
        />
      )}

      {activeSubTab === 'fields' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden p-4 space-y-4">
          <div className="flex items-center justify-between text-xs text-slate-500 border-b border-slate-100 pb-2">
            <span>Machine-extracted properties awaiting or undergoing verification</span>
            <span className="font-semibold text-slate-700">{extractedFields.length} total fields</span>
          </div>

          {extractedFields.length === 0 ? (
            <div className="py-12 text-center text-slate-400 text-xs">
              No structured fields extracted yet. Document may be pending OCR processing.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {extractedFields.map((f) => (
                <div
                  key={f.id}
                  onClick={() => {
                    setSelectedFieldId(f.id);
                    setActiveSubTab('viewer');
                  }}
                  className="p-3.5 rounded-lg border border-slate-200 hover:border-emerald-500 hover:bg-emerald-50/20 cursor-pointer transition flex items-start justify-between"
                >
                  <div className="space-y-1">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 bg-slate-100 px-1.5 py-0.5 rounded">
                      {f.field_key}
                    </span>
                    <div className="text-sm font-semibold text-slate-900">{f.raw_field_value}</div>
                    <div className="text-[11px] text-slate-400">Extractor: v{f.extractor_version}</div>
                  </div>
                  <div className="text-right">
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        f.confidence_score >= 85
                          ? 'bg-emerald-100 text-emerald-800'
                          : f.confidence_score >= 70
                          ? 'bg-amber-100 text-amber-800'
                          : 'bg-rose-100 text-rose-800'
                      }`}
                    >
                      {f.confidence_score.toFixed(1)}% Conf
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeSubTab === 'verified' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden p-5 space-y-4">
          <div className="border-b border-slate-100 pb-3 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-slate-900">Certified Verified Fields</h3>
              <p className="text-xs text-slate-500">
                Authoritative values confirmed by a human reviewer under the review workflow.
              </p>
            </div>
            <span className="text-xs font-semibold px-2.5 py-1 bg-emerald-100 text-emerald-800 rounded-full">
              {verifiedFields.length} Certified Fields
            </span>
          </div>

          {verifiedFields.length === 0 ? (
            <div className="p-8 text-center text-slate-400 text-xs bg-slate-50 rounded-lg">
              No human-verified fields recorded yet. Click "Review & Sign-Off" to review and certify extracted fields.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {verifiedFields.map((vf) => (
                <div key={vf.id} className="py-3 flex items-center justify-between text-xs">
                  <div>
                    <span className="font-semibold text-slate-700 uppercase tracking-wide">
                      {vf.field_key}
                    </span>
                    <div className="text-sm font-bold text-slate-900 mt-0.5">
                      {vf.verified_value}
                    </div>
                    {vf.previous_value && (
                      <div className="text-[11px] text-slate-400 line-through">
                        Original Machine Extraction: {vf.previous_value}
                      </div>
                    )}
                  </div>
                  <div className="text-right">
                    <span className="text-[10px] font-semibold bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded-full">
                      Human Certified
                    </span>
                    <div className="text-[10px] text-slate-400 mt-1">
                      {new Date(vf.verified_at).toLocaleString()}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeSubTab === 'ocr' && <OCRStream ocrResults={ocrResults} />}

      {activeSubTab === 'history' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden p-5 space-y-5">
          <div>
            <h3 className="text-sm font-bold text-slate-900">Version History & Forensic Audit</h3>
            <p className="text-xs text-slate-500">
              Immutable snapshots generated upon each review sign-off with Section 65B traceability.
            </p>
          </div>

          <div className="space-y-3">
            {versions.length === 0 ? (
              <div className="text-xs text-slate-400 italic">No previous versions created yet.</div>
            ) : (
              versions.map((ver) => (
                <div key={ver.id} className="p-3 bg-slate-50 rounded-lg border border-slate-200 text-xs flex items-center justify-between">
                  <div>
                    <div className="font-bold text-slate-800">
                      Version {ver.version_number} • {ver.version_type}
                    </div>
                    <div className="text-slate-600 mt-0.5">{ver.change_summary}</div>
                  </div>
                  <div className="text-right text-[11px] text-slate-400">
                    {new Date(ver.created_at).toLocaleString()}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
