import React from 'react';
import { AlertTriangle } from 'lucide-react';

export const LegalBanner: React.FC = () => {
  return (
    <div
      role="note"
      aria-label="Statutory disclaimer"
      className="bg-amber-50 border-b border-amber-200 px-4 py-2 text-xs text-amber-900 flex items-center justify-between"
    >
      <div className="flex items-center gap-2 max-w-7xl mx-auto w-full">
        <AlertTriangle className="w-4 h-4 text-amber-600 flex-shrink-0" />
        <span>
          <strong className="font-semibold uppercase tracking-wider">Statutory Disclaimer:</strong>{' '}
          Verification within LandGov AI denotes internal human review of digitized legacy revenue documents.
          It does <span className="underline font-medium">NOT</span> constitute judicial certification of ownership or
          indefeasible title guarantee under Indian Registration, Transfer of Property, or State Revenue Acts.
        </span>
      </div>
    </div>
  );
};
