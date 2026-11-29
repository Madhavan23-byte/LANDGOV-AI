import React, { useEffect, useState, useRef } from 'react';
import { api } from '../../services/api';
import { SearchHit, SearchResponse, SearchSuggestionItem } from '../../types/api';
import {
  Search,
  Filter,
  ShieldCheck,
  CheckCircle2,
  Clock,
  Sparkles,
  FileText,
  Tag,
  ArrowRight,
  RefreshCw,
  SlidersHorizontal,
} from 'lucide-react';

interface SearchViewProps {
  onSelectDocument: (docId: string) => void;
  initialTag?: string;
}

export const SearchView: React.FC<SearchViewProps> = ({
  onSelectDocument,
  initialTag,
}) => {
  const [query, setQuery] = useState('');
  const [surveyNo, setSurveyNo] = useState('');
  const [pattaNo, setPattaNo] = useState('');
  const [village, setVillage] = useState('');
  const [ownerName, setOwnerName] = useState('');
  const [status, setStatus] = useState('');
  const [docType, setDocType] = useState('');
  const [tag, setTag] = useState(initialTag || '');
  const [isVerifiedOnly, setIsVerifiedOnly] = useState(false);
  const [sortBy, setSortBy] = useState('relevance');

  const [page, setPage] = useState(1);
  const [pageSize] = useState(15);

  const [suggestions, setSuggestions] = useState<SearchSuggestionItem[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [searchResponse, setSearchResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);

  const searchBoxRef = useRef<HTMLDivElement>(null);

  // Suggestions debouncing
  useEffect(() => {
    if (!query || query.trim().length < 1) {
      setSuggestions([]);
      return;
    }

    const timer = setTimeout(() => {
      api
        .getSuggestions(query.trim(), 8)
        .then((res) => setSuggestions(res.suggestions || []))
        .catch(() => setSuggestions([]));
    }, 200);

    return () => clearTimeout(timer);
  }, [query]);

  // Click outside suggestions closer
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(e.target as Node)) {
        setShowSuggestions(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const executeSearch = async (targetPage = 1) => {
    setLoading(true);
    setError(null);
    setShowSuggestions(false);
    try {
      const res = await api.search({
        q: query.trim() || undefined,
        survey_no: surveyNo.trim() || undefined,
        patta_no: pattaNo.trim() || undefined,
        village: village.trim() || undefined,
        owner_name: ownerName.trim() || undefined,
        status: status || undefined,
        document_type: docType || undefined,
        tag: tag.trim() || undefined,
        is_verified_only: isVerifiedOnly,
        sort_by: sortBy,
        page: targetPage,
        page_size: pageSize,
      });
      setSearchResponse(res);
      setPage(targetPage);
    } catch (err: any) {
      setError(err.message || 'Search execution failed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    executeSearch(1);
  }, [tag, isVerifiedOnly, sortBy]);

  const handleSuggestionClick = (item: SearchSuggestionItem) => {
    if (item.category === 'SURVEY_NUMBER') {
      setSurveyNo(item.text);
    } else if (item.category === 'VILLAGE') {
      setVillage(item.text);
    } else if (item.category === 'OWNER_NAME') {
      setOwnerName(item.text);
    } else if (item.category === 'TAG') {
      setTag(item.text);
    } else {
      setQuery(item.text);
    }
    setShowSuggestions(false);
    executeSearch(1);
  };

  const getTierBadge = (hit: SearchHit) => {
    switch (hit.matched_field_tier) {
      case 'HUMAN_VERIFIED':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-300">
            <CheckCircle2 className="w-3 h-3 text-emerald-600" />
            Human Verified Fact
          </span>
        );
      case 'MACHINE_EXTRACTED':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-300">
            <Clock className="w-3 h-3 text-amber-600" />
            Machine Extracted (Unverified)
          </span>
        );
      case 'RAW_OCR':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-100 text-blue-800 border border-blue-300">
            <Sparkles className="w-3 h-3 text-blue-600" />
            Raw OCR Stream
          </span>
        );
      case 'DOCUMENT_METADATA':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-300">
            <FileText className="w-3 h-3 text-purple-600" />
            Document Metadata
          </span>
        );
      case 'ORGANIZATIONAL_TAG':
        return (
          <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-slate-200 text-slate-800">
            <Tag className="w-3 h-3 text-slate-600" />
            Organizational Tag
          </span>
        );
    }
  };

  return (
    <div className="space-y-5">
      {/* Search Header */}
      <div className="border-b border-slate-200 pb-4">
        <h1 className="text-xl font-bold text-slate-900 tracking-tight">
          Unified Multi-Lingual Document Discovery
        </h1>
        <p className="text-xs text-slate-500 mt-1">
          Full-text trigram search across English, Tamil (தமிழ்), and Hindi (हिन्दी) with evidentiary tiering.
        </p>
      </div>

      {/* Main Search Bar with Autocomplete */}
      <div ref={searchBoxRef} className="relative">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            executeSearch(1);
          }}
          className="flex items-center gap-2"
        >
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
            <input
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setShowSuggestions(true);
              }}
              onFocus={() => setShowSuggestions(true)}
              placeholder="Search across Tamil, Hindi, or English text (e.g., 142/2B, சேலையூர், ராம்குமார்)..."
              className="w-full text-sm pl-10 pr-4 py-2.5 bg-white border border-slate-300 rounded-xl shadow-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          <button
            type="button"
            onClick={() => setShowAdvancedFilters(!showAdvancedFilters)}
            className={`px-3 py-2.5 rounded-xl border text-xs font-semibold inline-flex items-center gap-1.5 transition ${
              showAdvancedFilters
                ? 'bg-slate-900 text-white border-slate-900'
                : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
            }`}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            Filters
          </button>

          <button
            type="submit"
            disabled={loading}
            className="px-5 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition shadow-sm inline-flex items-center gap-1.5"
          >
            {loading ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
            Search Records
          </button>
        </form>

        {/* Suggestions Autocomplete Dropdown */}
        {showSuggestions && suggestions.length > 0 && (
          <div className="absolute left-0 right-0 mt-1 bg-white rounded-xl shadow-2xl border border-slate-200 py-1.5 z-30 max-h-64 overflow-y-auto">
            <div className="px-3 py-1 text-[10px] font-bold text-slate-400 uppercase tracking-wider">
              Autocomplete Suggestions
            </div>
            {suggestions.map((item, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => handleSuggestionClick(item)}
                className="w-full px-3 py-2 text-left text-xs hover:bg-slate-50 flex items-center justify-between"
              >
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-slate-800">{item.text}</span>
                  <span className="text-[10px] text-slate-400 font-mono">({item.category})</span>
                </div>
                <span className="text-[10px] bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded">
                  {item.document_count} doc(s)
                </span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Advanced Filter Drawer */}
      {showAdvancedFilters && (
        <div className="p-4 bg-white rounded-xl border border-slate-200 shadow-sm space-y-4 text-xs animate-in fade-in">
          <div className="font-bold text-slate-800 flex items-center justify-between border-b border-slate-100 pb-2">
            <span>Multi-Parameter Archival Filters (Phase 0 Section 5.1)</span>
            <button
              type="button"
              onClick={() => {
                setSurveyNo('');
                setPattaNo('');
                setVillage('');
                setOwnerName('');
                setStatus('');
                setDocType('');
                setTag('');
                setIsVerifiedOnly(false);
              }}
              className="text-xs text-rose-600 font-semibold hover:underline"
            >
              Reset Filters
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-slate-600 font-medium mb-1">Survey / Subdivision No</label>
              <input
                type="text"
                value={surveyNo}
                onChange={(e) => setSurveyNo(e.target.value)}
                placeholder="e.g. 142/2B, 88"
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Patta Number</label>
              <input
                type="text"
                value={pattaNo}
                onChange={(e) => setPattaNo(e.target.value)}
                placeholder="e.g. 4521"
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Revenue Village</label>
              <input
                type="text"
                value={village}
                onChange={(e) => setVillage(e.target.value)}
                placeholder="e.g. Selaiyur, சேலையூர்"
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Pattadar / Owner Name</label>
              <input
                type="text"
                value={ownerName}
                onChange={(e) => setOwnerName(e.target.value)}
                placeholder="e.g. Senthil, ராம்குமார்"
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Document Status</label>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
              >
                <option value="">Any Status</option>
                <option value="VERIFIED">Verified</option>
                <option value="PENDING_REVIEW">Pending Review</option>
                <option value="OCR_COMPLETE">OCR Complete</option>
                <option value="REJECTED">Rejected</option>
              </select>
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Record Type</label>
              <select
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
              >
                <option value="">Any Type</option>
                <option value="PATTA_CHITTA">Patta Chitta</option>
                <option value="SETTLEMENT_REGISTER">Settlement Register</option>
                <option value="FMB_SKETCH">FMB Sketch</option>
                <option value="KHASRA">Khasra</option>
              </select>
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Filter by Tag</label>
              <input
                type="text"
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                placeholder="e.g. disputed, priority"
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg"
              />
            </div>

            <div>
              <label className="block text-slate-600 font-medium mb-1">Sort Ordering</label>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="w-full px-2.5 py-1.5 border border-slate-300 rounded-lg bg-white"
              >
                <option value="relevance">Relevance Score</option>
                <option value="created_at_desc">Newest First</option>
                <option value="created_at_asc">Oldest First</option>
                <option value="filename_asc">Filename A-Z</option>
              </select>
            </div>
          </div>

          {/* Legal strict mode toggle */}
          <div className="pt-2 border-t border-slate-100 flex items-center justify-between">
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={isVerifiedOnly}
                onChange={(e) => setIsVerifiedOnly(e.target.checked)}
                className="w-4 h-4 text-emerald-600 rounded focus:ring-emerald-500"
              />
              <span className="font-semibold text-slate-800">
                Strict Legal Mode (`is_verified_only`)
              </span>
              <span className="text-slate-400">
                (Exclude unreviewed machine extractions; return certified facts only)
              </span>
            </label>

            <button
              type="button"
              onClick={() => executeSearch(1)}
              className="px-4 py-1.5 bg-slate-900 text-white font-semibold rounded-lg text-xs hover:bg-slate-800"
            >
              Apply Filter Query
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="p-4 bg-rose-50 border border-rose-200 text-rose-800 text-xs rounded-xl">
          {error}
        </div>
      )}

      {/* Search Results Summary */}
      <div className="flex items-center justify-between text-xs text-slate-500 px-1">
        <div>
          {searchResponse ? (
            <span>
              Found <strong>{searchResponse.total_hits}</strong> matching document(s) in{' '}
              {searchResponse.total_pages} page(s)
            </span>
          ) : (
            <span>Enter query terms or apply filters to discover land records</span>
          )}
        </div>
        {isVerifiedOnly && (
          <span className="text-emerald-700 font-semibold flex items-center gap-1">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
            Strict Mode: Human-Verified Records Only
          </span>
        )}
      </div>

      {/* Results List */}
      <div className="space-y-3">
        {loading ? (
          <div className="py-20 text-center text-slate-400">
            <RefreshCw className="w-8 h-8 animate-spin mx-auto mb-3 text-slate-300" />
            <p className="text-xs">Searching multi-script inverted indexes...</p>
          </div>
        ) : !searchResponse || searchResponse.hits.length === 0 ? (
          <div className="p-12 text-center text-slate-400 bg-white rounded-xl border border-slate-200 text-xs">
            No land documents matched the search criteria. Try a broader term or disable strict mode.
          </div>
        ) : (
          searchResponse.hits.map((hit) => (
            <div
              key={hit.document_id}
              className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm hover:border-slate-300 transition space-y-2.5"
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h3
                    onClick={() => onSelectDocument(hit.document_id)}
                    className="font-bold text-sm text-slate-900 hover:text-emerald-600 cursor-pointer"
                  >
                    {hit.original_filename}
                  </h3>
                  <span className="text-[11px] font-mono bg-slate-100 text-slate-700 px-1.5 py-0.5 rounded">
                    {hit.document_type}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {getTierBadge(hit)}
                  <span className="text-[10px] text-slate-400 font-mono">
                    Score: {hit.score.toFixed(1)}
                  </span>
                </div>
              </div>

              {/* Matched Field and Snippet with <b>...</b> highlighting */}
              <div className="p-2.5 bg-slate-50 rounded-lg border border-slate-100 text-xs text-slate-700 leading-relaxed font-sans">
                <div className="text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
                  Matched via: <span className="text-slate-700">{hit.matched_field}</span>
                  {hit.source_page && ` (Page ${hit.source_page})`}
                </div>
                <div
                  className="font-medium text-slate-900 [&>b]:text-emerald-700 [&>b]:bg-emerald-100 [&>b]:px-1 [&>b]:rounded"
                  dangerouslySetInnerHTML={{ __html: hit.text_snippet }}
                />
              </div>

              {/* Footer with tags and action */}
              <div className="flex items-center justify-between text-xs pt-1">
                <div className="flex items-center gap-1.5 flex-wrap">
                  {hit.tags.map((t) => (
                    <span
                      key={t}
                      onClick={() => setTag(t)}
                      className="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 cursor-pointer text-slate-600 text-[10px]"
                    >
                      #{t}
                    </span>
                  ))}
                  <span className="text-[10px] text-slate-400 ml-1">
                    Uploaded {new Date(hit.created_at).toLocaleDateString()}
                  </span>
                </div>

                <button
                  onClick={() => onSelectDocument(hit.document_id)}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-slate-900 hover:text-emerald-600"
                >
                  Inspect Evidence <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
