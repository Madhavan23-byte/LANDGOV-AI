import React, { useState } from 'react';
import { AuthProvider } from './context/AuthContext';
import { Navbar } from './components/layout/Navbar';
import { LegalBanner } from './components/layout/LegalBanner';
import { Sidebar, ActiveTab } from './components/layout/Sidebar';
import { Dashboard } from './components/dashboard/Dashboard';
import { UploadZone } from './components/upload/UploadZone';
import { DocumentList } from './components/documents/DocumentList';
import { DocumentDetail } from './components/documents/DocumentDetail';
import { ReviewQueueView } from './components/review/ReviewQueueView';
import { ReviewWorkflowView } from './components/review/ReviewWorkflowView';
import { SearchView } from './components/search/SearchView';
import { TagsView } from './components/tags/TagsView';
import { TitleIntelligenceWorkspace } from './components/title-intelligence/TitleIntelligenceWorkspace';

export const AppContent: React.FC = () => {
  const [activeTab, setActiveTab] = useState<ActiveTab>('dashboard');
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [reviewDocId, setReviewDocId] = useState<string | null>(null);
  const [searchInitialTag, setSearchInitialTag] = useState<string | undefined>(undefined);

  const handleTabChange = (tab: ActiveTab) => {
    setActiveTab(tab);
    setSelectedDocId(null);
    setReviewDocId(null);
    setSearchInitialTag(undefined);
  };

  const handleOpenDocument = (docId: string) => {
    setSelectedDocId(docId);
    setReviewDocId(null);
  };

  const handleOpenReview = (docId: string) => {
    setReviewDocId(docId);
    setSelectedDocId(null);
  };

  const handleFilterByTag = (tag: string) => {
    setSearchInitialTag(tag);
    setActiveTab('search');
    setSelectedDocId(null);
    setReviewDocId(null);
  };

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900 font-sans">
      {/* Statutory Legal Disclaimer Banner */}
      <LegalBanner />

      {/* Main Institutional Header */}
      <Navbar />

      <div className="flex-1 flex max-w-7xl w-full mx-auto">
        {/* Sidebar Navigation */}
        <Sidebar
          activeTab={activeTab}
          onTabChange={handleTabChange}
          pendingReviewCount={0}
        />

        {/* Main Content Area */}
        <main className="flex-1 p-6 md:p-8 overflow-y-auto">
          {reviewDocId ? (
            <ReviewWorkflowView
              documentId={reviewDocId}
              onClose={() => setReviewDocId(null)}
              onReviewCompleted={() => {
                setReviewDocId(null);
                setActiveTab('review');
              }}
            />
          ) : selectedDocId ? (
            <DocumentDetail
              documentId={selectedDocId}
              onBack={() => setSelectedDocId(null)}
              onOpenReview={(id) => handleOpenReview(id)}
            />
          ) : activeTab === 'dashboard' ? (
            <Dashboard
              onNavigate={(tab, docId) => {
                if (docId) {
                  if (tab === 'review') handleOpenReview(docId);
                  else handleOpenDocument(docId);
                } else {
                  handleTabChange(tab as ActiveTab);
                }
              }}
            />
          ) : activeTab === 'upload' ? (
            <UploadZone
              onUploadSuccess={(doc) => {
                handleOpenDocument(doc.id);
              }}
            />
          ) : activeTab === 'documents' ? (
            <DocumentList
              onSelectDocument={handleOpenDocument}
              onOpenReview={handleOpenReview}
            />
          ) : activeTab === 'review' ? (
            <ReviewQueueView onStartReview={handleOpenReview} />
          ) : activeTab === 'search' ? (
            <SearchView
              onSelectDocument={handleOpenDocument}
              initialTag={searchInitialTag}
            />
          ) : activeTab === 'tags' ? (
            <TagsView onFilterByTag={handleFilterByTag} />
          ) : activeTab === 'title-intelligence' ? (
            <TitleIntelligenceWorkspace />
          ) : null}
        </main>
      </div>
    </div>
  );
};

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <AppContent />
    </AuthProvider>
  );
};

export default App;
