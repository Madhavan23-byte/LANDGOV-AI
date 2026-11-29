import React, { useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';
import { Tag, Plus, X, Lock } from 'lucide-react';

interface TagManagerProps {
  documentId: string;
  tags: string[];
  onTagsUpdated: (updatedTags: string[]) => void;
}

export const TagManager: React.FC<TagManagerProps> = ({
  documentId,
  tags,
  onTagsUpdated,
}) => {
  const { canManageTags } = useAuth();
  const [newTagInput, setNewTagInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAddTag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTagInput.trim() || !canManageTags) return;

    setLoading(true);
    setError(null);
    try {
      const cleanTag = newTagInput.trim().toLowerCase();
      const res = await api.addDocumentTags(documentId, [cleanTag]);
      onTagsUpdated(res.tags);
      setNewTagInput('');
    } catch (err: any) {
      setError(err.message || 'Failed to attach tag.');
    } finally {
      setLoading(false);
    }
  };

  const handleRemoveTag = async (tagName: string) => {
    if (!canManageTags) return;

    setLoading(true);
    setError(null);
    try {
      const res = await api.removeDocumentTag(documentId, tagName);
      onTagsUpdated(res.tags);
    } catch (err: any) {
      setError(err.message || 'Failed to remove tag.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
          <Tag className="w-3.5 h-3.5 text-slate-500" />
          Organizational Tags & Collections
        </div>
        {!canManageTags && (
          <span className="text-[10px] text-slate-400 flex items-center gap-1">
            <Lock className="w-3 h-3" /> Read-only
          </span>
        )}
      </div>

      {error && <div className="text-xs text-rose-600">{error}</div>}

      <div className="flex flex-wrap items-center gap-1.5">
        {tags.length === 0 ? (
          <span className="text-xs text-slate-400 italic">No tags assigned.</span>
        ) : (
          tags.map((t) => (
            <span
              key={t}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-800 border border-slate-200"
            >
              <span>{t}</span>
              {canManageTags && (
                <button
                  type="button"
                  onClick={() => handleRemoveTag(t)}
                  disabled={loading}
                  className="p-0.5 hover:bg-slate-200 rounded-full text-slate-400 hover:text-slate-700 transition"
                >
                  <X className="w-3 h-3" />
                </button>
              )}
            </span>
          ))
        )}
      </div>

      {canManageTags && (
        <form onSubmit={handleAddTag} className="flex items-center gap-2 pt-1">
          <input
            type="text"
            value={newTagInput}
            onChange={(e) => setNewTagInput(e.target.value)}
            placeholder="Add tag (e.g. disputed, priority)..."
            className="text-xs px-2.5 py-1.5 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500 w-52"
          />
          <button
            type="submit"
            disabled={!newTagInput.trim() || loading}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-medium hover:bg-slate-800 disabled:opacity-40 transition"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Tag
          </button>
        </form>
      )}
    </div>
  );
};
