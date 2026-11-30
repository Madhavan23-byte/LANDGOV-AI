import React from 'react';
import {
  LayoutDashboard,
  UploadCloud,
  FileText,
  CheckCircle,
  Search,
  Tag,
  BookOpen,
  Scale,
} from 'lucide-react';

export type ActiveTab = 'dashboard' | 'upload' | 'documents' | 'review' | 'search' | 'tags' | 'title-intelligence';

interface SidebarProps {
  activeTab: ActiveTab;
  onTabChange: (tab: ActiveTab) => void;
  pendingReviewCount?: number;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onTabChange,
  pendingReviewCount = 0,
}) => {
  const navItems = [
    {
      id: 'dashboard' as ActiveTab,
      label: 'Dashboard',
      icon: LayoutDashboard,
      badge: null,
    },
    {
      id: 'upload' as ActiveTab,
      label: 'Upload Document',
      icon: UploadCloud,
      badge: null,
    },
    {
      id: 'documents' as ActiveTab,
      label: 'Document Repository',
      icon: FileText,
      badge: null,
    },
    {
      id: 'review' as ActiveTab,
      label: 'Human Review Queue',
      icon: CheckCircle,
      badge: pendingReviewCount > 0 ? pendingReviewCount : null,
    },
    {
      id: 'search' as ActiveTab,
      label: 'Full-Text Search',
      icon: Search,
      badge: null,
    },
    {
      id: 'tags' as ActiveTab,
      label: 'Tags & Collections',
      icon: Tag,
      badge: null,
    },
    {
      id: 'title-intelligence' as ActiveTab,
      label: 'Title Intelligence',
      icon: Scale,
      badge: null,
    },
  ];

  return (
    <aside className="w-64 bg-white border-r border-slate-200 flex flex-col justify-between h-[calc(100vh-5rem)] sticky top-20">
      <nav className="p-4 space-y-1.5" aria-label="Main Navigation">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onTabChange(item.id)}
              className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-lg text-sm font-medium transition ${
                isActive
                  ? 'bg-slate-900 text-white shadow-sm'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
              }`}
            >
              <div className="flex items-center gap-3">
                <Icon className={`w-4 h-4 ${isActive ? 'text-emerald-400' : 'text-slate-500'}`} />
                <span>{item.label}</span>
              </div>
              {item.badge !== null && (
                <span
                  className={`text-xs px-2 py-0.5 rounded-full font-bold ${
                    isActive ? 'bg-amber-400 text-slate-900' : 'bg-amber-100 text-amber-800'
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Footer Info Box */}
      <div className="p-4 border-t border-slate-100 bg-slate-50 text-xs text-slate-500 rounded-b">
        <div className="flex items-center gap-2 font-semibold text-slate-700 mb-1">
          <BookOpen className="w-3.5 h-3.5 text-slate-500" />
          <span>Section 65B Audit Trail</span>
        </div>
        <p className="text-[11px] leading-relaxed text-slate-500">
          Raw OCR and human-verified fields are persisted separately to maintain immutable evidentiary provenance.
        </p>
      </div>
    </aside>
  );
};
