import React, { useState } from 'react';
import { OCRResult } from '../../types/api';
import { Copy, Check, Terminal, Cpu } from 'lucide-react';

interface OCRStreamProps {
  ocrResults: OCRResult[];
}

export const OCRStream: React.FC<OCRStreamProps> = ({ ocrResults }) => {
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);

  if (!ocrResults || ocrResults.length === 0) {
    return (
      <div className="p-8 text-center text-slate-400 bg-slate-50 rounded-xl border border-dashed border-slate-200 text-xs">
        No OCR engine output records available for this document.
      </div>
    );
  }

  const handleCopy = (text: string, index: number) => {
    navigator.clipboard.writeText(text);
    setCopiedIndex(index);
    setTimeout(() => setCopiedIndex(null), 2000);
  };

  return (
    <div className="space-y-4">
      {ocrResults.map((result, idx) => (
        <div key={result.id || idx} className="bg-slate-900 text-slate-100 rounded-xl border border-slate-800 shadow-sm overflow-hidden">
          {/* Header */}
          <div className="px-4 py-2.5 bg-slate-950 border-b border-slate-800 flex items-center justify-between text-xs">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-emerald-400" />
              <span className="font-semibold text-slate-200">
                {result.ocr_engine} v{result.ocr_engine_version}
              </span>
              <span className="text-slate-500">•</span>
              <span className="text-slate-400 text-[11px]">
                Confidence: <strong className="text-emerald-400">{result.average_confidence?.toFixed(1)}%</strong>
              </span>
            </div>
            <button
              onClick={() => handleCopy(result.extracted_raw_text, idx)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white transition text-xs"
            >
              {copiedIndex === idx ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-400" /> Copied
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" /> Copy Raw Text
                </>
              )}
            </button>
          </div>

          {/* Raw Text Stream */}
          <div className="p-4 font-mono text-xs leading-relaxed max-h-72 overflow-y-auto whitespace-pre-wrap select-text text-slate-300">
            {result.extracted_raw_text || '<Empty OCR output>'}
          </div>
        </div>
      ))}
    </div>
  );
};
