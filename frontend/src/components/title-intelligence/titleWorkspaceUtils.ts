/**
 * Shared formatting and visual style utilities for Module 2 Title Intelligence components.
 */

export const CLASSIFICATION_STYLES: Record<
  string,
  { badge: string; border: string; bg: string; label: string }
> = {
  NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS: {
    badge: 'bg-emerald-100 text-emerald-800 border-emerald-300',
    border: 'border-emerald-300',
    bg: 'bg-emerald-50',
    label: 'No Material Issues Detected in Examined Records',
  },
  POTENTIAL_ISSUES_REQUIRING_REVIEW: {
    badge: 'bg-amber-100 text-amber-800 border-amber-300',
    border: 'border-amber-300',
    bg: 'bg-amber-50',
    label: 'Potential Issues Requiring Human Review',
  },
  SIGNIFICANT_DOCUMENTARY_DISCREPANCIES: {
    badge: 'bg-orange-100 text-orange-900 border-orange-300',
    border: 'border-orange-300',
    bg: 'bg-orange-50',
    label: 'Significant Documentary Discrepancies',
  },
  INSUFFICIENT_EVIDENCE: {
    badge: 'bg-slate-200 text-slate-800 border-slate-400',
    border: 'border-slate-300',
    bg: 'bg-slate-100',
    label: 'Insufficient Documentary Evidence',
  },
  UNRESOLVED_CONFLICTS: {
    badge: 'bg-rose-100 text-rose-900 border-rose-300',
    border: 'border-rose-300',
    bg: 'bg-rose-50',
    label: 'Unresolved Conflicting Claims / Deficiencies',
  },
};

export const SEVERITY_BADGE: Record<string, string> = {
  CRITICAL: 'bg-rose-100 text-rose-900 border-rose-300',
  HIGH: 'bg-orange-100 text-orange-900 border-orange-300',
  MEDIUM: 'bg-amber-100 text-amber-800 border-amber-300',
  LOW: 'bg-sky-100 text-sky-800 border-sky-300',
  INFO: 'bg-slate-100 text-slate-700 border-slate-300',
};

export const EDGE_STATUS_STYLES: Record<
  string,
  { stroke: string; dash?: string; badge: string; label: string }
> = {
  ACCEPTED: {
    stroke: '#059669',
    badge: 'bg-emerald-100 text-emerald-800 border-emerald-300',
    label: 'ACCEPTED',
  },
  PROPOSED: {
    stroke: '#d97706',
    dash: '6,4',
    badge: 'bg-amber-100 text-amber-800 border-amber-300',
    label: 'PROPOSED',
  },
  REJECTED: {
    stroke: '#e11d48',
    dash: '3,4',
    badge: 'bg-rose-100 text-rose-800 border-rose-300',
    label: 'REJECTED',
  },
  DISPUTED: {
    stroke: '#7c3aed',
    dash: '8,3,2,3',
    badge: 'bg-purple-100 text-purple-800 border-purple-300',
    label: 'DISPUTED',
  },
  ALTERNATIVE: {
    stroke: '#0284c7',
    dash: '5,3',
    badge: 'bg-sky-100 text-sky-800 border-sky-300',
    label: 'ALTERNATIVE',
  },
};

export function formatINR(amount: number | string | null | undefined): string {
  if (amount === null || amount === undefined || amount === '') return 'N/A';
  const num = typeof amount === 'string' ? parseFloat(amount) : amount;
  if (Number.isNaN(num)) return 'N/A';
  return `INR ${num.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatSqMeters(val: number | string | null | undefined): string {
  if (val === null || val === undefined || val === '') return 'Not Stated';
  const num = typeof val === 'string' ? parseFloat(val) : val;
  if (Number.isNaN(num)) return 'Not Stated';
  return `${num.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} sq.m`;
}
