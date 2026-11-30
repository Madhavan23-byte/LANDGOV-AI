import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  GitBranch,
  RefreshCw,
  CheckCircle2,
  XCircle,
  HelpCircle,
  ShieldAlert,
  Play,
} from 'lucide-react';
import { api } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import {
  HypothesisStatus,
  LineageGapFinding,
  LineageGraphResponse,
  LineageRelationship,
} from '../../types/api';
import { EDGE_STATUS_STYLES, SEVERITY_BADGE } from './titleWorkspaceUtils';

interface LineageGraphViewerProps {
  propertyId: string;
}

interface PositionedNode {
  id: string;
  full_name: string;
  party_role: string;
  id_proof_masked?: string | null;
  x: number;
  y: number;
}

export const LineageGraphViewer: React.FC<LineageGraphViewerProps> = ({ propertyId }) => {
  const { canEditLineageAndEncumbrance } = useAuth();

  const [graph, setGraph] = useState<LineageGraphResponse | null>(null);
  const [gaps, setGaps] = useState<LineageGapFinding[]>([]);
  const [branchFilter, setBranchFilter] = useState<string>('ALL');
  const [includeRejected, setIncludeRejected] = useState<boolean>(false);
  const [searchWindowYears, setSearchWindowYears] = useState<number>(30);
  const [loading, setLoading] = useState<boolean>(false);
  const [synthesizing, setSynthesizing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [selectedRelId, setSelectedRelId] = useState<string | null>(null);
  const [adjDecision, setAdjDecision] = useState<HypothesisStatus>('ACCEPTED');
  const [adjBranch, setAdjBranch] = useState<string>('');
  const [adjNotes, setAdjNotes] = useState<string>('');
  const [adjSubmitting, setAdjSubmitting] = useState<boolean>(false);

  const loadLineage = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [gData, gapData] = await Promise.all([
        api.getLineageGraph(propertyId, branchFilter, includeRejected, searchWindowYears),
        api.getLineageGaps(propertyId, searchWindowYears),
      ]);
      setGraph(gData);
      setGaps(gapData);
      if (gData.relationships.length > 0 && !selectedRelId) {
        setSelectedRelId(gData.relationships[0].id);
      }
    } catch (err: any) {
      setError(err.message || 'Failed to load ownership lineage graph.');
    } finally {
      setLoading(false);
    }
  }, [propertyId, branchFilter, includeRejected, searchWindowYears, selectedRelId]);

  useEffect(() => {
    setSelectedRelId(null);
    loadLineage();
  }, [propertyId, branchFilter, includeRejected, searchWindowYears]);

  const handleSynthesize = async () => {
    setSynthesizing(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await api.synthesizeLineage(propertyId, searchWindowYears);
      setStatusMessage(
        `Synthesized ${res.relationships_synthesized} candidate relationship(s) (Status: ${res.status}).`
      );
      await loadLineage();
    } catch (err: any) {
      setError(err.message || 'Failed to synthesize candidate lineage.');
    } finally {
      setSynthesizing(false);
    }
  };

  const selectedRel: LineageRelationship | null = useMemo(() => {
    if (!graph || !selectedRelId) return null;
    return graph.relationships.find((r) => r.id === selectedRelId) || null;
  }, [graph, selectedRelId]);

  useEffect(() => {
    if (selectedRel) {
      setAdjDecision(selectedRel.hypothesis_status);
      setAdjBranch(selectedRel.interpretation_branch_id || 'MAIN');
      setAdjNotes(selectedRel.reviewer_notes || '');
    }
  }, [selectedRel]);

  const handleAdjudicate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRel) return;
    if (!adjNotes.trim()) {
      setError('Written reviewer justification notes are mandatory for relationship adjudication.');
      return;
    }
    setAdjSubmitting(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await api.adjudicateLineageRelationship(propertyId, {
        relationship_id: selectedRel.id,
        decision: adjDecision,
        interpretation_branch_id: adjBranch.trim() || undefined,
        reviewer_notes: adjNotes.trim(),
      });
      setStatusMessage(res.message);
      await loadLineage();
    } catch (err: any) {
      setError(err.message || 'Adjudication failed.');
    } finally {
      setAdjSubmitting(false);
    }
  };

  // Cycle-safe layered topological layout for SVG rendering
  const layout = useMemo(() => {
    if (!graph || graph.parties.length === 0) {
      return { nodes: [] as PositionedNode[], width: 720, height: 220, partyMap: new Map<string, PositionedNode>() };
    }

    const partyById = new Map(graph.parties.map((p) => [p.id, p]));
    const children = new Map<string, string[]>();
    const inDegree = new Map<string, number>();

    graph.parties.forEach((p) => {
      children.set(p.id, []);
      inDegree.set(p.id, 0);
    });

    graph.relationships.forEach((rel) => {
      if (partyById.has(rel.source_party_id) && partyById.has(rel.target_party_id)) {
        children.get(rel.source_party_id)?.push(rel.target_party_id);
        inDegree.set(rel.target_party_id, (inDegree.get(rel.target_party_id) || 0) + 1);
      }
    });

    // Assign layers cleanly using visited tracking so cycles never loop infinitely
    const layerOf = new Map<string, number>();
    const roots = graph.parties.filter((p) => (inDegree.get(p.id) || 0) === 0).map((p) => p.id);
    if (roots.length === 0 && graph.parties.length > 0) {
      roots.push(graph.parties[0].id);
    }

    const queue: Array<{ id: string; depth: number }> = roots.map((id) => ({ id, depth: 0 }));
    const visited = new Set<string>();

    while (queue.length > 0) {
      const curr = queue.shift()!;
      if (visited.has(curr.id)) continue;
      visited.add(curr.id);
      layerOf.set(curr.id, Math.max(layerOf.get(curr.id) ?? 0, curr.depth));

      for (const nextId of children.get(curr.id) || []) {
        if (!visited.has(nextId)) {
          queue.push({ id: nextId, depth: Math.min(curr.depth + 1, 12) });
        }
      }
    }

    // Any disconnected fragments
    graph.parties.forEach((p) => {
      if (!layerOf.has(p.id)) {
        layerOf.set(p.id, 0);
      }
    });

    const columns = new Map<number, string[]>();
    let maxLayer = 0;
    let maxRows = 1;
    layerOf.forEach((layer, id) => {
      maxLayer = Math.max(maxLayer, layer);
      const col = columns.get(layer) || [];
      col.push(id);
      columns.set(layer, col);
      maxRows = Math.max(maxRows, col.length);
    });

    const colSpacing = 250;
    const rowSpacing = 115;
    const padX = 110;
    const padY = 65;

    const nodes: PositionedNode[] = [];
    const partyMap = new Map<string, PositionedNode>();

    for (let layer = 0; layer <= maxLayer; layer++) {
      const colIds = columns.get(layer) || [];
      colIds.forEach((pid, idx) => {
        const p = partyById.get(pid);
        if (!p) return;
        const posNode: PositionedNode = {
          id: p.id,
          full_name: p.full_name,
          party_role: p.party_role,
          id_proof_masked: p.id_proof_masked,
          x: padX + layer * colSpacing,
          y: padY + idx * rowSpacing,
        };
        nodes.push(posNode);
        partyMap.set(pid, posNode);
      });
    }

    return {
      nodes,
      partyMap,
      width: Math.max(760, padX * 2 + maxLayer * colSpacing + 80),
      height: Math.max(240, padY * 2 + (maxRows - 1) * rowSpacing + 60),
    };
  }, [graph]);

  return (
    <div className="space-y-5" aria-label="Interactive Lineage Graph Workspace">
      {/* Control Toolbar */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
            <GitBranch className="w-4 h-4 text-emerald-600" />
            <span>Multi-Relational Lineage Graph</span>
          </div>

          <label className="text-xs text-slate-600 flex items-center gap-1.5">
            <span>Branch:</span>
            <select
              aria-label="Filter by interpretation branch"
              value={branchFilter}
              onChange={(e) => setBranchFilter(e.target.value)}
              className="border border-slate-300 rounded-md px-2 py-1 text-xs bg-white text-slate-800"
            >
              <option value="ALL">All Branches</option>
              {(graph?.branches || ['MAIN']).map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs text-slate-600 flex items-center gap-1.5">
            <span>Search Window (yrs):</span>
            <input
              aria-label="Search window years"
              type="number"
              min={1}
              max={100}
              value={searchWindowYears}
              onChange={(e) => setSearchWindowYears(Math.max(1, Math.min(100, Number(e.target.value) || 30)))}
              className="w-16 border border-slate-300 rounded-md px-2 py-1 text-xs"
            />
          </label>

          <label className="text-xs text-slate-700 flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={includeRejected}
              onChange={(e) => setIncludeRejected(e.target.checked)}
              className="rounded border-slate-300"
            />
            <span>Show Rejected Edges</span>
          </label>
        </div>

        <div className="flex items-center gap-2">
          {graph?.has_cycles && (
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-purple-100 text-purple-800 border border-purple-300">
              <RefreshCw className="w-3.5 h-3.5" />
              Cycle Detected (Reconveyance / Buy-back)
            </span>
          )}

          {canEditLineageAndEncumbrance && (
            <button
              type="button"
              onClick={handleSynthesize}
              disabled={synthesizing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-50 transition"
            >
              <Play className="w-3.5 h-3.5 text-emerald-400" />
              {synthesizing ? 'Synthesizing...' : 'Synthesize Candidate Lineage'}
            </button>
          )}
        </div>
      </div>

      {/* Feedback Alerts */}
      {error && (
        <div role="alert" className="bg-rose-50 border border-rose-200 text-rose-800 px-4 py-3 rounded-lg text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {statusMessage && (
        <div role="status" className="bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-lg text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
          <span>{statusMessage}</span>
        </div>
      )}

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600 px-1">
        <span className="font-semibold text-slate-700">Edge Status Legend:</span>
        {Object.entries(EDGE_STATUS_STYLES).map(([key, st]) => (
          <span key={key} className={`px-2 py-0.5 rounded border font-medium ${st.badge}`}>
            {st.label}
          </span>
        ))}
      </div>

      {/* Main Split: SVG Canvas + Edge Adjudication Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-2.5 border-b border-slate-100 bg-slate-50 flex items-center justify-between text-xs text-slate-600">
            <span>
              Interactive SVG Graph ({graph?.parties.length || 0} Parties, {graph?.relationships.length || 0} Relationships)
            </span>
            <span>Click any relationship edge to inspect or adjudicate</span>
          </div>

          {loading && !graph ? (
            <div className="p-10 text-center text-sm text-slate-500">Loading lineage graph...</div>
          ) : !graph || graph.parties.length === 0 ? (
            <div className="p-10 text-center text-sm text-slate-500">
              No parties or lineage relationships found for this parcel. Link legal instruments first, then click{' '}
              <strong>Synthesize Candidate Lineage</strong>.
            </div>
          ) : (
            <div className="overflow-x-auto p-3 bg-slate-50/40">
              <svg
                width={layout.width}
                height={layout.height}
                viewBox={`0 0 ${layout.width} ${layout.height}`}
                role="img"
                aria-label="Ownership lineage graph visualization showing party nodes and transaction edges"
                className="mx-auto"
              >
                <defs>
                  {Object.entries(EDGE_STATUS_STYLES).map(([statusKey, style]) => (
                    <marker
                      key={statusKey}
                      id={`arrow-${statusKey}`}
                      markerWidth="10"
                      markerHeight="7"
                      refX="9"
                      refY="3.5"
                      orient="auto"
                    >
                      <polygon points="0 0, 10 3.5, 0 7" fill={style.stroke} />
                    </marker>
                  ))}
                </defs>

                {/* Render Edges */}
                {graph.relationships.map((rel, idx) => {
                  const src = layout.partyMap.get(rel.source_party_id);
                  const tgt = layout.partyMap.get(rel.target_party_id);
                  if (!src || !tgt) return null;

                  const style = EDGE_STATUS_STYLES[rel.hypothesis_status] || EDGE_STATUS_STYLES.PROPOSED;
                  const isSelected = selectedRelId === rel.id;
                  const isBackward = src.x >= tgt.x;
                  const x1 = src.x + 85;
                  const y1 = src.y;
                  const x2 = tgt.x - 85;
                  const y2 = tgt.y;

                  // Curve backward/cyclic or stacked edges so they remain clearly distinguishable
                  const curveOffset = isBackward ? -60 - (idx % 3) * 20 : ((idx % 3) - 1) * 18;
                  const midX = (x1 + x2) / 2;
                  const midY = (y1 + y2) / 2 + curveOffset;
                  const d =
                    src.id === tgt.id
                      ? `M ${src.x} ${src.y - 24} C ${src.x - 50} ${src.y - 80}, ${src.x + 50} ${src.y - 80}, ${src.x} ${src.y - 24}`
                      : `M ${x1} ${y1} Q ${midX} ${midY} ${x2} ${y2}`;

                  return (
                    <g
                      key={rel.id}
                      role="button"
                      tabIndex={0}
                      aria-label={`${rel.relationship_type} from ${src.full_name} to ${tgt.full_name}, status ${rel.hypothesis_status}`}
                      onClick={() => setSelectedRelId(rel.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setSelectedRelId(rel.id);
                        }
                      }}
                      className="cursor-pointer focus:outline-none"
                    >
                      <path
                        d={d}
                        fill="none"
                        stroke={style.stroke}
                        strokeWidth={isSelected ? 3.5 : 2}
                        strokeDasharray={style.dash}
                        opacity={rel.hypothesis_status === 'REJECTED' ? 0.45 : 0.95}
                        markerEnd={`url(#arrow-${EDGE_STATUS_STYLES[rel.hypothesis_status] ? rel.hypothesis_status : 'PROPOSED'})`}
                      />
                      <rect
                        x={midX - 54}
                        y={midY - 12}
                        width={108}
                        height={22}
                        rx={6}
                        fill={isSelected ? '#0f172a' : '#ffffff'}
                        stroke={style.stroke}
                        strokeWidth={isSelected ? 1.8 : 1}
                      />
                      <text
                        x={midX}
                        y={midY + 3}
                        textAnchor="middle"
                        fontSize="9.5"
                        fontWeight="600"
                        fill={isSelected ? '#ffffff' : '#1e293b'}
                      >
                        {rel.document_number || rel.relationship_type.slice(0, 14)}
                      </text>
                    </g>
                  );
                })}

                {/* Render Nodes */}
                {layout.nodes.map((node) => (
                  <g key={node.id} transform={`translate(${node.x - 85}, ${node.y - 26})`}>
                    <rect
                      width={170}
                      height={52}
                      rx={8}
                      fill="#ffffff"
                      stroke="#cbd5e1"
                      strokeWidth={1.5}
                    />
                    <text x={10} y={19} fontSize="11" fontWeight="700" fill="#0f172a">
                      {node.full_name.length > 22 ? `${node.full_name.slice(0, 20)}…` : node.full_name}
                    </text>
                    <text x={10} y={35} fontSize="9.5" fill="#475569">
                      {node.party_role}
                      {node.id_proof_masked ? ` • ${node.id_proof_masked}` : ''}
                    </text>
                  </g>
                ))}
              </svg>
            </div>
          )}
        </div>

        {/* Relationship Inspector & Adjudication Panel */}
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-col justify-between">
          {!selectedRel ? (
            <div className="text-center text-xs text-slate-500 py-10">
              <HelpCircle className="w-8 h-8 text-slate-300 mx-auto mb-2" />
              <p>Select a relationship edge on the lineage graph or list below to inspect and adjudicate.</p>
            </div>
          ) : (
            <div className="space-y-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Relationship Edge Inspector
                  </span>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                      (EDGE_STATUS_STYLES[selectedRel.hypothesis_status] || EDGE_STATUS_STYLES.PROPOSED).badge
                    }`}
                  >
                    {selectedRel.hypothesis_status}
                  </span>
                </div>
                <h4 className="text-sm font-bold text-slate-900 mt-1">
                  {selectedRel.relationship_type.replace(/_/g, ' ')}
                </h4>
              </div>

              <div className="bg-slate-50 rounded-lg p-3 border border-slate-200 space-y-1.5 text-xs">
                <div>
                  <span className="text-slate-500">Document:</span>{' '}
                  <span className="font-medium text-slate-800">
                    {selectedRel.instrument_type || 'N/A'} ({selectedRel.document_number || 'Unrecorded'})
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Transaction Date:</span>{' '}
                  <span className="font-medium text-slate-800">{selectedRel.transaction_date || 'N/A'}</span>
                </div>
                <div>
                  <span className="text-slate-500">Branch / Confidence:</span>{' '}
                  <span className="font-medium text-slate-800">
                    {selectedRel.interpretation_branch_id} ({Math.round(selectedRel.confidence_score * 100)}%)
                  </span>
                </div>
                {selectedRel.is_gap_bridge && (
                  <div className="text-amber-700 font-medium">
                    Synthetic Gap-Bridge Edge (requires human evidentiary verification)
                  </div>
                )}
              </div>

              {canEditLineageAndEncumbrance ? (
                <form onSubmit={handleAdjudicate} className="space-y-3 border-t border-slate-100 pt-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Adjudication Decision
                    </label>
                    <select
                      aria-label="Adjudication decision"
                      value={adjDecision}
                      onChange={(e) => setAdjDecision(e.target.value as HypothesisStatus)}
                      className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs bg-white"
                    >
                      <option value="ACCEPTED">ACCEPTED (Confirmed Documentary Link)</option>
                      <option value="PROPOSED">PROPOSED (Pending Review)</option>
                      <option value="ALTERNATIVE">ALTERNATIVE (Competing Interpretation)</option>
                      <option value="DISPUTED">DISPUTED (Conflicting Claim)</option>
                      <option value="REJECTED">REJECTED (Invalid / Erroneous Link)</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Interpretation Branch
                    </label>
                    <input
                      type="text"
                      value={adjBranch}
                      onChange={(e) => setAdjBranch(e.target.value)}
                      placeholder="MAIN, BRANCH_A, BRANCH_B"
                      className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Reviewer Rationale (Mandatory Audit Trail)
                    </label>
                    <textarea
                      rows={3}
                      value={adjNotes}
                      onChange={(e) => setAdjNotes(e.target.value)}
                      placeholder="Record documentary recitals, SRO ref, or objection reasoning..."
                      className="w-full border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs"
                      required
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={adjSubmitting}
                    className="w-full py-2 px-3 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50 transition"
                  >
                    {adjSubmitting ? 'Recording Decision...' : 'Save Adjudication Decision'}
                  </button>
                </form>
              ) : (
                <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-lg p-3">
                  Read-only access mode. Reviewers, Officers, Supervisors, or Admins may adjudicate relationships.
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Presumptive Candidate Owners & Title Gap Findings */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 mb-2">
            Candidate Interest Holders (Non-Conclusive Lineage Derivation)
          </h3>
          {graph?.presumptive_current_owners && graph.presumptive_current_owners.length > 0 ? (
            <div className="space-y-2.5">
              {graph.presumptive_current_owners.map((o, i) => (
                <div key={`${o.party_name}-${i}`} className="p-3 rounded-lg border border-slate-200 bg-slate-50 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900">{o.party_name}</span>
                    <span className="font-semibold text-slate-700">
                      Share: {(o.share * 100).toFixed(1)}% {o.is_disputed && '(DISPUTED)'}
                    </span>
                  </div>
                  <div className="text-slate-600 mt-1">Basis: {o.basis_transaction} • Branch: {o.branch_id}</div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500">No candidate owners resolved from examined records.</p>
          )}
          {graph?.disclaimer && (
            <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded p-2.5 mt-3">
              {graph.disclaimer}
            </p>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 mb-2">
            Detected Lineage Gaps & Chronology Anomalies ({gaps.length})
          </h3>
          {gaps.length === 0 ? (
            <div className="text-xs text-emerald-700 bg-emerald-50 border border-emerald-200 rounded p-3 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4" />
              <span>Zero structural chain gaps detected across the {searchWindowYears}-year examined window.</span>
            </div>
          ) : (
            <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
              {gaps.map((g, idx) => (
                <div key={idx} className="p-3 rounded-lg border border-slate-200 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900 flex items-center gap-1.5">
                      <ShieldAlert className="w-3.5 h-3.5 text-amber-600" />
                      {g.title}
                    </span>
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded border ${SEVERITY_BADGE[g.severity] || SEVERITY_BADGE.MEDIUM}`}>
                      {g.severity}
                    </span>
                  </div>
                  <p className="text-slate-600">{g.description}</p>
                  <p className="text-slate-500 italic">Recommendation: {g.recommendation}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Accessible Relationship Edge Table (Keyboard-friendly alternative & summary) */}
      {graph && graph.relationships.length > 0 && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-2.5 border-b border-slate-100 bg-slate-50 text-xs font-bold text-slate-700">
            All Lineage Edges ({graph.relationships.length})
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500 uppercase text-[10px] border-b border-slate-200">
                <tr>
                  <th className="px-4 py-2">Instrument</th>
                  <th className="px-4 py-2">Type</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">Branch</th>
                  <th className="px-4 py-2">Date</th>
                  <th className="px-4 py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {graph.relationships.map((r) => (
                  <tr
                    key={r.id}
                    className={selectedRelId === r.id ? 'bg-slate-100 font-medium' : 'hover:bg-slate-50'}
                  >
                    <td className="px-4 py-2">{r.document_number || 'Unrecorded'}</td>
                    <td className="px-4 py-2">{r.relationship_type}</td>
                    <td className="px-4 py-2">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded border font-semibold ${
                          (EDGE_STATUS_STYLES[r.hypothesis_status] || EDGE_STATUS_STYLES.PROPOSED).badge
                        }`}
                      >
                        {r.hypothesis_status}
                      </span>
                    </td>
                    <td className="px-4 py-2">{r.interpretation_branch_id}</td>
                    <td className="px-4 py-2">{r.transaction_date || 'N/A'}</td>
                    <td className="px-4 py-2">
                      <button
                        type="button"
                        onClick={() => setSelectedRelId(r.id)}
                        className="text-emerald-700 hover:underline font-semibold"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
