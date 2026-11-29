import React, { useState } from 'react';
import { DocumentPage, ExtractedField, OCRToken } from '../../types/api';
import { api } from '../../services/api';
import {
  Layers,
  Sparkles,
  Eye,
  Sliders,
  AlertCircle,
  CheckCircle2,
  Maximize2,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';

interface PageViewerProps {
  documentId: string;
  pages: DocumentPage[];
  extractedFields: ExtractedField[];
  ocrTokens?: OCRToken[];
  selectedFieldId?: string | null;
  onSelectField?: (fieldId: string) => void;
}

export const PageViewer: React.FC<PageViewerProps> = ({
  documentId,
  pages,
  extractedFields,
  ocrTokens = [],
  selectedFieldId,
  onSelectField,
}) => {
  const [currentPageIndex, setCurrentPageIndex] = useState(0);
  const [viewMode, setViewMode] = useState<'decomposed' | 'enhanced'>('decomposed');
  const [showBBoxes, setShowBBoxes] = useState(true);
  const [showIqaPanel, setShowIqaPanel] = useState(false);

  if (!pages || pages.length === 0) {
    return (
      <div className="p-8 text-center text-slate-400 bg-slate-100 rounded-xl border border-dashed border-slate-300">
        No decomposed page rasters found for this document.
      </div>
    );
  }

  const currentPage = pages[currentPageIndex] || pages[0];
  const pageNum = currentPage.page_number;

  const rawImageUrl = api.getPageImageUrl(documentId, pageNum);
  const enhancedImageUrl = api.getEnhancedImageUrl(documentId, pageNum);
  const displayImageUrl = viewMode === 'enhanced' ? enhancedImageUrl : rawImageUrl;

  const pageFields = extractedFields.filter((f) => f.page_id === currentPage.id);

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col">
      {/* Viewer Toolbar */}
      <div className="p-3 border-b border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-2 text-xs">
        {/* Page Switcher */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => setCurrentPageIndex((i) => Math.max(0, i - 1))}
            disabled={currentPageIndex <= 0}
            className="p-1 border border-slate-300 rounded bg-white hover:bg-slate-100 disabled:opacity-40 transition"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <span className="font-semibold text-slate-800">
            Page {pageNum} of {pages.length}
          </span>
          <button
            onClick={() => setCurrentPageIndex((i) => Math.min(pages.length - 1, i + 1))}
            disabled={currentPageIndex >= pages.length - 1}
            className="p-1 border border-slate-300 rounded bg-white hover:bg-slate-100 disabled:opacity-40 transition"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
          <span className="text-slate-400">|</span>
          <span className="text-slate-500 font-mono text-[11px]">
            {currentPage.width_pixels} x {currentPage.height_pixels} px @ {currentPage.dpi} DPI
          </span>
        </div>

        {/* View Mode & Overlay Toggles */}
        <div className="flex items-center gap-2">
          {/* Decomposed vs Enhanced Toggle */}
          <div className="inline-flex rounded-lg border border-slate-300 bg-slate-200 p-0.5">
            <button
              onClick={() => setViewMode('decomposed')}
              className={`px-2.5 py-1 rounded-md font-medium text-xs transition ${
                viewMode === 'decomposed'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <span className="inline-flex items-center gap-1">
                <Layers className="w-3 h-3" /> Decomposed Raster
              </span>
            </button>
            <button
              onClick={() => setViewMode('enhanced')}
              className={`px-2.5 py-1 rounded-md font-medium text-xs transition ${
                viewMode === 'enhanced'
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <span className="inline-flex items-center gap-1">
                <Sparkles className="w-3 h-3 text-amber-500" /> OpenCV Enhanced
              </span>
            </button>
          </div>

          {/* Bounding Box Toggle */}
          <button
            onClick={() => setShowBBoxes(!showBBoxes)}
            className={`px-2.5 py-1 rounded-lg border text-xs font-medium inline-flex items-center gap-1 transition ${
              showBBoxes
                ? 'bg-emerald-50 border-emerald-300 text-emerald-800'
                : 'bg-white border-slate-300 text-slate-600'
            }`}
          >
            <Eye className="w-3.5 h-3.5" />
            Boxes
          </button>

          {/* IQA Telemetry Drawer Button */}
          <button
            onClick={() => setShowIqaPanel(!showIqaPanel)}
            className={`px-2.5 py-1 rounded-lg border text-xs font-medium inline-flex items-center gap-1 transition ${
              showIqaPanel
                ? 'bg-blue-50 border-blue-300 text-blue-800'
                : 'bg-white border-slate-300 text-slate-600'
            }`}
          >
            <Sliders className="w-3.5 h-3.5" />
            IQA Metrics
          </button>
        </div>
      </div>

      {/* IQA Telemetry Drawer */}
      {showIqaPanel && (
        <div className="p-3 bg-slate-900 text-white text-xs border-b border-slate-800 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
          <div>
            <div className="text-slate-400 text-[10px] uppercase">Blur Score (Laplacian)</div>
            <div className="font-mono font-semibold text-emerald-400">
              {currentPage.blur_score?.toFixed(1) ?? 'N/A'}
            </div>
          </div>
          <div>
            <div className="text-slate-400 text-[10px] uppercase">Skew Angle</div>
            <div className="font-mono font-semibold text-emerald-400">
              {currentPage.skew_angle?.toFixed(2) ?? '0.00'}°
            </div>
          </div>
          <div>
            <div className="text-slate-400 text-[10px] uppercase">Contrast (RMS)</div>
            <div className="font-mono font-semibold text-emerald-400">
              {currentPage.contrast_score?.toFixed(1) ?? 'N/A'}
            </div>
          </div>
          <div>
            <div className="text-slate-400 text-[10px] uppercase">Brightness</div>
            <div className="font-mono font-semibold text-emerald-400">
              {currentPage.brightness_score?.toFixed(1) ?? 'N/A'}
            </div>
          </div>
          <div>
            <div className="text-slate-400 text-[10px] uppercase">Quality Status</div>
            <div className="flex items-center gap-1 font-semibold text-emerald-400">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Passed
            </div>
          </div>
          <div>
            <div className="text-slate-400 text-[10px] uppercase">Profile Recommendation</div>
            <div className="font-mono text-amber-300 truncate">
              {currentPage.enhancement_recommendation || 'Standard Clean'}
            </div>
          </div>
        </div>
      )}

      {/* Canvas / Image Display Container */}
      <div className="relative bg-slate-100 flex items-center justify-center min-h-[500px] max-h-[700px] overflow-auto p-4 select-none">
        <div className="relative inline-block shadow-lg border border-slate-300 rounded bg-white">
          <img
            src={displayImageUrl}
            alt={`Page ${pageNum} (${viewMode})`}
            className="max-h-[650px] object-contain block"
          />

          {/* Bounding Box Overlay for Extracted Fields */}
          {showBBoxes && (
            <div className="absolute inset-0 pointer-events-auto">
              {pageFields.map((field) => {
                const bbox = field.bounding_box?.bbox || [0, 0, 0, 0];
                if (bbox.length < 4 || (bbox[2] === 0 && bbox[3] === 0)) return null;

                // Normalized percentage calculation assuming standard width/height
                const left = (bbox[0] / currentPage.width_pixels) * 100;
                const top = (bbox[1] / currentPage.height_pixels) * 100;
                const width = (bbox[2] / currentPage.width_pixels) * 100;
                const height = (bbox[3] / currentPage.height_pixels) * 100;

                const isSelected = selectedFieldId === field.id;
                const conf = field.confidence_score;
                const colorClass =
                  conf >= 85
                    ? 'border-emerald-500 bg-emerald-500/10 text-emerald-700'
                    : conf >= 70
                    ? 'border-amber-500 bg-amber-500/10 text-amber-700'
                    : 'border-rose-500 bg-rose-500/10 text-rose-700';

                return (
                  <div
                    key={field.id}
                    onClick={() => onSelectField && onSelectField(field.id)}
                    style={{
                      left: `${left}%`,
                      top: `${top}%`,
                      width: `${width}%`,
                      height: `${height}%`,
                    }}
                    title={`${field.field_key}: ${field.raw_field_value} (${field.confidence_score}%)`}
                    className={`absolute border-2 transition cursor-pointer hover:bg-emerald-500/20 ${colorClass} ${
                      isSelected ? 'ring-2 ring-emerald-600 ring-offset-1 z-20' : 'z-10'
                    }`}
                  >
                    <span className="absolute -top-4 left-0 text-[9px] font-bold bg-slate-900 text-white px-1 rounded shadow">
                      {field.field_key}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
