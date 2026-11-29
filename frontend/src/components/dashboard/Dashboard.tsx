import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { Document, ReviewQueueItem } from '../../types/api';
import {
  FileText,
  Clock,
  CheckCircle2,
  XCircle,
  Upload,
  ArrowRight,
  TrendingUp,
  RefreshCw,
} from 'lucide-react';

interface DashboardProps {
  onNavigate: (tab: 'upload' | 'documents' | 'review' | 'search', docId?: string) => void;
}

export const Dashboard: React.FC<DashboardProps> = ({ onNavigate }) => {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [reviewItems, setReviewItems] = useState<ReviewQueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchDashboardData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [docsRes, queueRes] = await Promise.all([
        api.getDocuments({ page: 1, page_size: 10 }),
        api.getReviewQueue({ skip: 0, limit: 5 }),
      ]);
      setDocuments(docsRes.items || []);
      setReviewItems(queueRes.items || []);
    } catch (err: any) {
      setError(err.message || 'Failed to load dashboard metrics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDashboardData();
  }, []);

  const totalCount = documents.length;
  const verifiedCount = documents.filter((d) => d.processing_status === 'VERIFIED').length;
  const pendingCount = reviewItems.length;
  const rejectedCount = documents.filter((d) => d.processing_status === 'REJECTED').length;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">
            Revenue Records Operations Dashboard
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Real-time digitization metrics, verification queue telemetry, and archive health.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={fetchDashboardData}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 rounded-lg text-xs font-medium text-slate-700 bg-white hover:bg-slate-50 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          <button
            onClick={() => onNavigate('upload')}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 bg-slate-900 text-white rounded-lg text-xs font-semibold hover:bg-slate-800 transition shadow-sm"
          >
            <Upload className="w-3.5 h-3.5 text-emerald-400" />
            Upload Document
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-sm flex items-center justify-between">
          <span>{error}</span>
          <button onClick={fetchDashboardData} className="underline text-xs font-semibold ml-4">
            Retry
          </button>
        </div>
      )}

      {/* KPI Stats Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total Documents */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Documents Ingested
            </span>
            <div className="p-2 rounded-lg bg-blue-50 text-blue-600">
              <FileText className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-slate-900">{totalCount}</span>
            <span className="text-xs font-medium text-emerald-600 flex items-center">
              <TrendingUp className="w-3 h-3 mr-0.5" /> Bit-Preserved
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">Original scans secured under SHA-256</p>
        </div>

        {/* Awaiting Review */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Pending Human Review
            </span>
            <div className="p-2 rounded-lg bg-amber-50 text-amber-600">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-slate-900">{pendingCount}</span>
            <span className="text-xs font-medium text-amber-600">Awaiting Sign-off</span>
          </div>
          <p className="text-xs text-slate-400 mt-1">Requires reviewer verification</p>
        </div>

        {/* Verified Records */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Verified Records
            </span>
            <div className="p-2 rounded-lg bg-emerald-50 text-emerald-600">
              <CheckCircle2 className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-slate-900">{verifiedCount}</span>
            <span className="text-xs font-medium text-emerald-600">Certified by Reviewer</span>
          </div>
          <p className="text-xs text-slate-400 mt-1">Section 65B audit trail locked</p>
        </div>

        {/* Flagged / Rejected */}
        <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Rejected / Unreadable
            </span>
            <div className="p-2 rounded-lg bg-rose-50 text-rose-600">
              <XCircle className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-slate-900">{rejectedCount}</span>
            <span className="text-xs font-medium text-rose-600">Excluded</span>
          </div>
          <p className="text-xs text-slate-400 mt-1">Marked unreadable or defective</p>
        </div>
      </div>

      {/* Main Content Grid: Review Queue & Recent Uploads */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Human Review Queue Snapshot */}
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col">
          <div className="p-4 border-b border-slate-100 flex items-center justify-between bg-slate-50">
            <div>
              <h2 className="text-sm font-bold text-slate-800">Verification Priority Queue</h2>
              <p className="text-xs text-slate-500">Documents requiring urgent field sign-off</p>
            </div>
            <button
              onClick={() => onNavigate('review')}
              className="text-xs font-semibold text-emerald-600 hover:text-emerald-700 flex items-center gap-1"
            >
              Open Full Queue <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="divide-y divide-slate-100 flex-1">
            {reviewItems.length === 0 ? (
              <div className="p-8 text-center text-slate-400 text-xs">
                No documents currently awaiting review. All records are up to date!
              </div>
            ) : (
              reviewItems.map((item) => (
                <div
                  key={item.document_id}
                  onClick={() => onNavigate('review', item.document_id)}
                  className="p-3.5 hover:bg-slate-50 transition cursor-pointer flex items-center justify-between"
                >
                  <div className="space-y-0.5">
                    <div className="text-xs font-semibold text-slate-900 truncate max-w-xs">
                      {item.original_filename}
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-slate-500">
                      <span className="font-mono bg-slate-100 px-1.5 py-0.2 rounded text-slate-700">
                        {item.document_type}
                      </span>
                      <span>•</span>
                      <span>{item.unreviewed_field_count} unreviewed fields</span>
                    </div>
                  </div>
                  <div className="text-right">
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                      Priority {Math.round(item.priority_score)}
                    </span>
                    <div className="text-[10px] text-slate-400 mt-1">
                      Avg Conf: {item.confidence_score.toFixed(1)}%
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Recent Ingestion Activity */}
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col">
          <div className="p-4 border-b border-slate-100 flex items-center justify-between bg-slate-50">
            <div>
              <h2 className="text-sm font-bold text-slate-800">Recent Ingested Scans</h2>
              <p className="text-xs text-slate-500">Latest archived document masters</p>
            </div>
            <button
              onClick={() => onNavigate('documents')}
              className="text-xs font-semibold text-blue-600 hover:text-blue-700 flex items-center gap-1"
            >
              View Repository <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="divide-y divide-slate-100 flex-1">
            {documents.length === 0 ? (
              <div className="p-8 text-center text-slate-400 text-xs">
                No documents found in repository. Click Upload to ingest scans.
              </div>
            ) : (
              documents.map((doc) => (
                <div
                  key={doc.id}
                  onClick={() => onNavigate('documents', doc.id)}
                  className="p-3.5 hover:bg-slate-50 transition cursor-pointer flex items-center justify-between"
                >
                  <div className="space-y-0.5">
                    <div className="text-xs font-semibold text-slate-900 truncate max-w-xs">
                      {doc.original_filename}
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-slate-500">
                      <span className="font-mono">{doc.file_number || 'NO-FILE-NO'}</span>
                      <span>•</span>
                      <span>{(doc.file_size_bytes / 1024).toFixed(0)} KB</span>
                    </div>
                  </div>
                  <div className="text-right">
                    <span
                      className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full ${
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
                    <div className="text-[10px] text-slate-400 mt-1">
                      {new Date(doc.created_at).toLocaleDateString()}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
