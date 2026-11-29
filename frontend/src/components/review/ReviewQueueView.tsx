import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { ReviewQueueItem } from '../../types/api';
import { useAuth } from '../../context/AuthContext';
import {
  ShieldAlert,
  Clock,
  ArrowRight,
  Filter,
  RefreshCw,
  Lock,
} from 'lucide-react';

interface ReviewQueueViewProps {
  onStartReview: (documentId: string) => void;
}

export const ReviewQueueView: React.FC<ReviewQueueViewProps> = ({ onStartReview }) => {
  const { canReview, currentUser } = useAuth();
  const [queueItems, setQueueItems] = useState<ReviewQueueItem[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');

  const fetchQueue = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getReviewQueue({
        status: statusFilter || undefined,
        document_type: typeFilter || undefined,
      });
      setQueueItems(res.items || []);
      setTotalCount(res.total_count || 0);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch verification queue.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchQueue();
  }, [statusFilter, typeFilter]);

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">
            Human Verification & Review Queue
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            Certified sign-off on machine-extracted entities to create authoritative verified records.
          </p>
        </div>
        <button
          onClick={fetchQueue}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 rounded-lg text-xs font-medium bg-white hover:bg-slate-50 text-slate-700 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh Queue
        </button>
      </div>

      {!canReview && (
        <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl text-amber-800 text-xs flex items-center gap-2">
          <Lock className="w-4 h-4 text-amber-600 flex-shrink-0" />
          <span>
            Notice: Current role <strong>{currentUser.role}</strong> has read-only queue visibility.
            Field verification decisions require REVIEWER, REVENUE_OFFICER, or ADMIN credentials.
          </span>
        </div>
      )}

      {error && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-xs flex items-center justify-between">
          <span>{error}</span>
          <button onClick={fetchQueue} className="font-semibold underline">Retry</button>
        </div>
      )}

      {/* Filters */}
      <div className="bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm flex items-center gap-3">
        <Filter className="w-4 h-4 text-slate-400" />
        <span className="text-xs font-semibold text-slate-700">Queue Filters:</span>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="text-xs px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
        >
          <option value="">All Review Statuses</option>
          <option value="PENDING_REVIEW">Pending Review</option>
          <option value="PARTIALLY_REVIEWED">Partially Reviewed</option>
        </select>

        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="text-xs px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
        >
          <option value="">All Record Types</option>
          <option value="PATTA_CHITTA">Patta Chitta</option>
          <option value="SETTLEMENT_REGISTER">Settlement Register</option>
          <option value="FMB_SKETCH">FMB Sketch</option>
          <option value="KHASRA">Khasra</option>
        </select>

        <span className="ml-auto text-xs text-slate-400">
          {totalCount} document(s) pending review
        </span>
      </div>

      {/* Queue Cards */}
      {loading ? (
        <div className="py-16 text-center text-slate-400">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-slate-300" />
          <p className="text-xs">Loading queue items...</p>
        </div>
      ) : queueItems.length === 0 ? (
        <div className="p-12 text-center text-slate-400 bg-white rounded-xl border border-slate-200 text-xs">
          Queue is empty! All ingested land documents have been certified or reviewed.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3">
          {queueItems.map((item) => (
            <div
              key={item.document_id}
              className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm hover:border-slate-300 transition flex flex-col sm:flex-row sm:items-center justify-between gap-4"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <h3 className="font-bold text-sm text-slate-900">{item.original_filename}</h3>
                  <span className="font-mono text-[10px] bg-slate-100 px-2 py-0.5 rounded text-slate-700">
                    {item.document_type}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs text-slate-500">
                  <span className="flex items-center gap-1">
                    <Clock className="w-3.5 h-3.5 text-amber-500" />
                    {item.unreviewed_field_count} unreviewed field(s)
                  </span>
                  <span>•</span>
                  <span>{item.total_pages} page raster(s)</span>
                  <span>•</span>
                  <span>Avg Conf: <strong>{item.confidence_score.toFixed(1)}%</strong></span>
                  <span>•</span>
                  <span>Uploaded {new Date(item.uploaded_at).toLocaleDateString()}</span>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <span className="text-xs font-bold px-2.5 py-1 rounded-full bg-amber-100 text-amber-800">
                  Priority {Math.round(item.priority_score)}
                </span>
                <button
                  onClick={() => onStartReview(item.document_id)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold rounded-lg shadow-sm transition"
                >
                  Start Review <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
