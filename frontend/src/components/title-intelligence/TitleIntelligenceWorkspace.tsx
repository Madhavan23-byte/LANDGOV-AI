import React, { useCallback, useEffect, useState } from 'react';
import {
  MapPin,
  Plus,
  Search,
  GitBranch,
  CreditCard,
  GitCompare,
  FileText,
  Scale,
  AlertTriangle,
} from 'lucide-react';
import { api } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { Property } from '../../types/api';
import { LineageGraphViewer } from './LineageGraphViewer';
import { EncumbranceTimelineView } from './EncumbranceTimelineView';
import { ReconciliationWorkbench } from './ReconciliationWorkbench';
import { TitleReportViewer } from './TitleReportViewer';
import { formatSqMeters } from './titleWorkspaceUtils';

type WorkspaceSubTab = 'lineage' | 'encumbrances' | 'reconciliation' | 'reports';

export const TitleIntelligenceWorkspace: React.FC = () => {
  const { canManageProperties } = useAuth();

  const [properties, setProperties] = useState<Property[]>([]);
  const [selectedPropertyId, setSelectedPropertyId] = useState<string>('');
  const [searchSurvey, setSearchSurvey] = useState<string>('');
  const [loadingProps, setLoadingProps] = useState<boolean>(false);
  const [activeSubTab, setActiveSubTab] = useState<WorkspaceSubTab>('lineage');
  const [error, setError] = useState<string | null>(null);

  const [showRegisterForm, setShowRegisterForm] = useState<boolean>(false);
  const [newStateCode, setNewStateCode] = useState('IN-TN');
  const [newDistrict, setNewDistrict] = useState('Tiruvallur');
  const [newTaluk, setNewTaluk] = useState('Poonamallee');
  const [newVillageCode, setNewVillageCode] = useState('629123');
  const [newVillageName, setNewVillageName] = useState('Perumalpattu');
  const [newSurveyNo, setNewSurveyNo] = useState('');
  const [newSubdivNo, setNewSubdivNo] = useState('');
  const [newExtent, setNewExtent] = useState('4046.86');
  const [registering, setRegistering] = useState(false);

  const loadProperties = useCallback(async (surveyFilter?: string) => {
    setLoadingProps(true);
    setError(null);
    try {
      const resp = await api.listProperties({
        survey_no: surveyFilter?.trim() || undefined,
        limit: 50,
      });
      setProperties(resp.items);
      if (resp.items.length > 0) {
        setSelectedPropertyId((prev) =>
          prev && resp.items.some((p) => p.id === prev) ? prev : resp.items[0].id
        );
      } else {
        setSelectedPropertyId('');
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load cadastral parcels.');
    } finally {
      setLoadingProps(false);
    }
  }, []);

  useEffect(() => {
    loadProperties();
  }, [loadProperties]);

  const handleRegisterProperty = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newSurveyNo.trim()) return;
    setRegistering(true);
    setError(null);
    try {
      const created = await api.registerProperty({
        state_code: newStateCode.trim(),
        district_name: newDistrict.trim(),
        taluk_name: newTaluk.trim(),
        village_code: newVillageCode.trim(),
        village_name: newVillageName.trim(),
        survey_number: newSurveyNo.trim(),
        subdivision_number: newSubdivNo.trim() || null,
        total_extent_sq_meters: newExtent ? Number(newExtent) : null,
        current_land_use: 'AGRICULTURAL',
      });
      setShowRegisterForm(false);
      setNewSurveyNo('');
      setNewSubdivNo('');
      setSelectedPropertyId(created.id);
      await loadProperties();
    } catch (err: any) {
      setError(err.message || 'Parcel registration failed.');
    } finally {
      setRegistering(false);
    }
  };

  const selectedProperty = properties.find((p) => p.id === selectedPropertyId) || null;

  const subTabs: Array<{ id: WorkspaceSubTab; label: string; icon: React.ComponentType<any> }> = [
    { id: 'lineage', label: 'Lineage Graph', icon: GitBranch },
    { id: 'encumbrances', label: 'Encumbrance Timeline', icon: CreditCard },
    { id: 'reconciliation', label: 'Discrepancy Workbench', icon: GitCompare },
    { id: 'reports', label: 'Title Reports & Approval', icon: FileText },
  ];

  return (
    <div className="space-y-6" aria-label="Module 2 Title Intelligence Workspace">
      {/* Workspace Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Scale className="w-6 h-6 text-emerald-700" />
            <h1 className="text-2xl font-bold text-slate-900">Title Intelligence Workspace</h1>
          </div>
          <p className="text-sm text-slate-600 mt-1">
            Interactive ownership lineage examination, encumbrance charge reconciliation, revenue discrepancy adjudication, and analytical Title Examination Reports.
          </p>
        </div>

        {canManageProperties && (
          <button
            type="button"
            onClick={() => setShowRegisterForm(!showRegisterForm)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 transition"
          >
            <Plus className="w-4 h-4 text-emerald-400" />
            {showRegisterForm ? 'Cancel Registration' : 'Register Cadastral Parcel'}
          </button>
        )}
      </div>

      {error && (
        <div role="alert" className="bg-rose-50 border border-rose-200 text-rose-800 px-4 py-3 rounded-lg text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Optional Quick Register Form */}
      {showRegisterForm && canManageProperties && (
        <form
          onSubmit={handleRegisterProperty}
          className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs"
        >
          <input
            aria-label="State code"
            value={newStateCode}
            onChange={(e) => setNewStateCode(e.target.value)}
            placeholder="State (e.g. IN-TN)"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
            required
          />
          <input
            aria-label="District name"
            value={newDistrict}
            onChange={(e) => setNewDistrict(e.target.value)}
            placeholder="District"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
            required
          />
          <input
            aria-label="Taluk name"
            value={newTaluk}
            onChange={(e) => setNewTaluk(e.target.value)}
            placeholder="Taluk"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
            required
          />
          <input
            aria-label="Village code"
            value={newVillageCode}
            onChange={(e) => setNewVillageCode(e.target.value)}
            placeholder="LGD Village Code"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
            required
          />
          <input
            aria-label="Village name"
            value={newVillageName}
            onChange={(e) => setNewVillageName(e.target.value)}
            placeholder="Village Name"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
            required
          />
          <input
            aria-label="Survey number"
            value={newSurveyNo}
            onChange={(e) => setNewSurveyNo(e.target.value)}
            placeholder="Survey No (e.g. 142)"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
            required
          />
          <input
            aria-label="Subdivision number"
            value={newSubdivNo}
            onChange={(e) => setNewSubdivNo(e.target.value)}
            placeholder="Subdivision (e.g. 1A)"
            className="border border-slate-300 rounded-md px-2.5 py-1.5"
          />
          <div className="flex items-center gap-2">
            <input
              aria-label="Total extent sq meters"
              type="number"
              step="0.01"
              value={newExtent}
              onChange={(e) => setNewExtent(e.target.value)}
              placeholder="Extent (sq.m)"
              className="flex-1 border border-slate-300 rounded-md px-2.5 py-1.5"
            />
            <button
              type="submit"
              disabled={registering}
              className="px-3 py-1.5 rounded-md bg-emerald-700 text-white font-semibold hover:bg-emerald-800 disabled:opacity-50"
            >
              {registering ? 'Saving...' : 'Save'}
            </button>
          </div>
        </form>
      )}

      {/* Property Selector Bar */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3 flex-1">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
            <MapPin className="w-4 h-4 text-emerald-600" />
            <span>Active Cadastral Parcel:</span>
          </div>

          <select
            aria-label="Select cadastral property parcel"
            value={selectedPropertyId}
            onChange={(e) => setSelectedPropertyId(e.target.value)}
            className="min-w-[280px] border border-slate-300 rounded-lg px-3 py-1.5 text-xs bg-white font-medium text-slate-900"
          >
            {properties.length === 0 ? (
              <option value="">No parcels registered</option>
            ) : (
              properties.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.normalized_parcel_id} — {p.village_name}, {p.district_name} ({formatSqMeters(p.total_extent_sq_meters)})
                </option>
              ))
            )}
          </select>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadProperties(searchSurvey);
          }}
          className="flex items-center gap-2"
        >
          <input
            type="text"
            value={searchSurvey}
            onChange={(e) => setSearchSurvey(e.target.value)}
            placeholder="Filter by survey no..."
            aria-label="Filter parcels by survey number"
            className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs w-44"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-300 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-slate-700"
          >
            <Search className="w-3.5 h-3.5" />
            Filter
          </button>
        </form>
      </div>

      {/* Selected Property Metadata Summary */}
      {selectedProperty && (
        <div className="bg-slate-900 text-white rounded-xl p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[11px] font-mono text-emerald-400">
              {selectedProperty.normalized_parcel_id}
            </div>
            <div className="text-sm font-bold">
              Survey No. {selectedProperty.survey_number}
              {selectedProperty.subdivision_number ? ` / ${selectedProperty.subdivision_number}` : ''} •{' '}
              {selectedProperty.village_name}, {selectedProperty.taluk_name}, {selectedProperty.district_name} ({selectedProperty.state_code})
            </div>
            {selectedProperty.identifiers && selectedProperty.identifiers.length > 0 && (
              <div className="text-xs text-slate-300">
                Historical Aliases:{' '}
                {selectedProperty.identifiers
                  .map((a) => `${a.identifier_type}: ${a.identifier_value}`)
                  .join(' | ')}
              </div>
            )}
          </div>

          <div className="text-right text-xs">
            <div className="text-slate-400">Standardized Extent</div>
            <div className="font-bold text-sm">{formatSqMeters(selectedProperty.total_extent_sq_meters)}</div>
            <div className="text-[11px] text-slate-400">{selectedProperty.current_land_use}</div>
          </div>
        </div>
      )}

      {/* Sub-Workspace Tabs */}
      {loadingProps && !selectedProperty ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading parcels...</div>
      ) : !selectedProperty ? (
        <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
          No property parcels match your filter. Register a cadastral parcel or clear the survey filter to examine title records.
        </div>
      ) : (
        <div className="space-y-5">
          <nav aria-label="Title Intelligence Modules" className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
            {subTabs.map((tab) => {
              const Icon = tab.icon;
              const active = activeSubTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveSubTab(tab.id)}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition ${
                    active
                      ? 'bg-slate-900 text-white shadow-sm'
                      : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-50'
                  }`}
                >
                  <Icon className={`w-4 h-4 ${active ? 'text-emerald-400' : 'text-slate-500'}`} />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </nav>

          {activeSubTab === 'lineage' && <LineageGraphViewer propertyId={selectedProperty.id} />}
          {activeSubTab === 'encumbrances' && <EncumbranceTimelineView propertyId={selectedProperty.id} />}
          {activeSubTab === 'reconciliation' && <ReconciliationWorkbench propertyId={selectedProperty.id} />}
          {activeSubTab === 'reports' && <TitleReportViewer propertyId={selectedProperty.id} />}
        </div>
      )}
    </div>
  );
};
