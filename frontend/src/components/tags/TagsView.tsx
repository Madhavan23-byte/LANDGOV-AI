import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { SystemTagSummaryItem } from '../../types/api';
import { Tag, RefreshCw, ArrowRight, Folder } from 'lucide-react';

interface TagsViewProps {
  onFilterByTag: (tag: string) => void;
}

export const TagsView: React.FC<TagsViewProps> = ({ onFilterByTag }) => {
  const [tags, setTags] = useState<SystemTagSummaryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchTags = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getSystemTags();
      setTags(res.tags || []);
    } catch (err: any) {
      setError(err.message || 'Failed to retrieve system tags.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTags();
  }, []);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">
            Organizational Collections & Tags
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            System-wide tags and dynamic document collections indexed for fast discovery.
          </p>
        </div>
        <button
          onClick={fetchTags}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 border border-slate-300 rounded-lg text-xs font-medium bg-white hover:bg-slate-50 text-slate-700 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh Tags
        </button>
      </div>

      {error && (
        <div className="p-4 bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-20 text-center text-slate-400">
          <RefreshCw className="w-8 h-8 animate-spin mx-auto mb-3" />
          <p className="text-xs">Loading system tags...</p>
        </div>
      ) : tags.length === 0 ? (
        <div className="p-12 text-center text-slate-400 bg-white rounded-xl border border-slate-200 text-xs">
          No organizational tags assigned yet. Ingest or review documents to attach tags.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
          {tags.map((item) => (
            <div
              key={item.tag_name}
              onClick={() => onFilterByTag(item.tag_name)}
              className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm hover:border-emerald-500 hover:shadow-md transition cursor-pointer flex flex-col justify-between"
            >
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-lg bg-emerald-50 text-emerald-700">
                  <Tag className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="font-bold text-sm text-slate-900">#{item.tag_name}</h3>
                  <span className="text-xs text-slate-400">{item.usage_count} Document(s)</span>
                </div>
              </div>
              <div className="mt-4 pt-2 border-t border-slate-100 flex items-center justify-between text-xs text-emerald-600 font-semibold">
                <span>Search collection</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
