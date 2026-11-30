/**
 * LandGov AI — Frontend API and Domain Type Definitions.
 *
 * Strictly mirrors backend schemas from Phases 1 through 9.
 */

export type UserRole =
  | 'ADMIN'
  | 'SUPERVISOR'
  | 'REVENUE_OFFICER'
  | 'OFFICER'
  | 'REVIEWER'
  | 'VIEWER'
  | 'AUDITOR';

export interface User {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  department?: string | null;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  user: User;
}

export type DocumentStatus =
  | 'UPLOADED'
  | 'DECOMPOSED'
  | 'PREPROCESSED'
  | 'OCR_COMPLETE'
  | 'PENDING_REVIEW'
  | 'PARTIALLY_REVIEWED'
  | 'VERIFIED'
  | 'REJECTED'
  | 'FAILED';

export type DocumentType =
  | 'PATTA_CHITTA'
  | 'SETTLEMENT_REGISTER'
  | 'FMB_SKETCH'
  | 'ACQUISITION_GAZETTE_SEC11'
  | 'KHASRA'
  | 'UNCLASSIFIED';

export interface Document {
  id: string;
  file_number?: string | null;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  document_type: string;
  processing_status: DocumentStatus;
  total_pages: number;
  source_id?: string | null;
  uploaded_by_user_id?: string | null;
  created_at: string;
  updated_at?: string;
  tags?: string[];
}

export interface DocumentPage {
  id: string;
  document_id: string;
  page_number: number;
  width_pixels: number;
  height_pixels: number;
  dpi: number;
  raw_page_image_path?: string;
  is_blank?: boolean;
  blur_score?: number | null;
  skew_angle?: number | null;
  contrast_score?: number | null;
  brightness_score?: number | null;
  resolution_dpi?: number | null;
  overall_quality_passed?: boolean | null;
  enhancement_recommendation?: string | null;
}

export interface OCRToken {
  token: string;
  bbox: number[];
  confidence: number;
  language?: string;
}

export interface OCRResult {
  id: string;
  page_id: string;
  ocr_engine: string;
  ocr_engine_version: string;
  extracted_raw_text: string;
  token_bounding_boxes: OCRToken[];
  average_confidence: number;
  processed_at: string;
}

export interface ExtractedField {
  id: string;
  document_id: string;
  page_id: string;
  field_key: string;
  raw_field_value: string;
  confidence_score: number;
  bounding_box: { bbox?: number[]; [key: string]: any };
  extractor_version: string;
  extracted_at: string;
}

export interface VerifiedField {
  id: string;
  document_id: string;
  extracted_field_id?: string | null;
  review_record_id: string;
  field_key: string;
  verified_value: string;
  previous_value?: string | null;
  is_altered_by_human: boolean;
  verified_at: string;
}

export type ReviewDecision = 'APPROVE' | 'CORRECT' | 'REJECT' | 'FLAGGED' | 'UNREADABLE';

export interface ReviewRecord {
  id: string;
  document_id: string;
  reviewer_user_id: string;
  review_decision: string;
  reviewer_remarks?: string | null;
  review_duration_seconds?: number | null;
  created_at: string;
}

export interface ReviewQueueItem {
  document_id: string;
  original_filename: string;
  document_type: string;
  processing_status: string;
  total_pages: number;
  unreviewed_field_count: number;
  confidence_score: number;
  priority_score: number;
  uploaded_at: string;
}

export interface ReviewQueueResponse {
  total_count: number;
  page: number;
  page_size: number;
  total_pages: number;
  items: ReviewQueueItem[];
}

export interface AlternativeCandidate {
  value: string;
  confidence: number;
  method: string;
}

export interface FieldReviewDetail {
  field_id: string;
  document_id: string;
  page_number: number;
  field_key: string;
  current_value: string;
  is_verified: boolean;
  verification_decision?: string | null;
  verified_value?: string | null;
  confidence_score: number;
  bounding_box: { bbox?: number[]; [key: string]: any };
  evidence_snippet?: string | null;
  alternative_candidates?: AlternativeCandidate[];
}

export interface DocumentReviewStatusResponse {
  document_id: string;
  processing_status: string;
  total_fields: number;
  verified_fields: number;
  pending_fields: number;
  completion_percentage: number;
  current_version: number;
  can_finalize: boolean;
}

export interface DocumentVersionResponse {
  id: string;
  document_id: string;
  version_number: number;
  version_type: string;
  change_summary: string;
  created_by_user_id?: string | null;
  created_at: string;
}

export interface SearchHit {
  document_id: string;
  file_number?: string | null;
  original_filename: string;
  document_type: string;
  processing_status: string;
  matched_field: string;
  matched_value: string;
  matched_field_tier: 'HUMAN_VERIFIED' | 'MACHINE_EXTRACTED' | 'RAW_OCR' | 'DOCUMENT_METADATA' | 'ORGANIZATIONAL_TAG';
  is_verified: boolean;
  verified_value?: string | null;
  source_page?: number | null;
  confidence_score?: number | null;
  text_snippet: string;
  score: number;
  created_at: string;
  tags: string[];
}

export interface SearchResponse {
  query?: string | null;
  total_hits: number;
  page: number;
  page_size: number;
  total_pages: number;
  hits: SearchHit[];
  filters_applied: Record<string, any>;
}

export interface SearchSuggestionItem {
  text: string;
  category: string;
  document_count: number;
}

export interface SearchSuggestionsResponse {
  query: string;
  suggestions: SearchSuggestionItem[];
}

export interface SystemTagSummaryItem {
  tag_name: string;
  usage_count: number;
}

export interface SystemTagsResponse {
  total_distinct_tags: number;
  tags: SystemTagSummaryItem[];
}

export interface DocumentTagsResponse {
  document_id: string;
  total_tags: number;
  tags: string[];
}

export interface IntegrityCheckResponse {
  document_id: string;
  expected_sha256: string;
  actual_sha256: string;
  is_valid: boolean;
  file_size_bytes: number;
  verified_at: string;
}

export interface ApiError {
  code: string;
  message: string;
  details?: Record<string, any>;
  timestamp?: string;
}

// ============================================================================
// Module 2: Title Verification, Encumbrance & Lineage Reconciliation Types
// ============================================================================

export interface PropertyIdentifier {
  id: string;
  property_id: string;
  identifier_type: string;
  identifier_value: string;
  effective_from_year?: number | null;
  effective_to_year?: number | null;
  source_document_id?: string | null;
  notes?: string | null;
  created_at: string;
}

export interface Property {
  id: string;
  normalized_parcel_id: string;
  state_code: string;
  district_name: string;
  taluk_name: string;
  village_code: string;
  village_name: string;
  survey_number: string;
  subdivision_number?: string | null;
  total_extent_sq_meters?: number | string | null;
  current_land_use: string;
  parent_property_id?: string | null;
  created_at: string;
  updated_at: string;
  identifiers: PropertyIdentifier[];
}

export interface PropertyListResponse {
  items: Property[];
  total: number;
  skip: number;
  limit: number;
}

export interface PropertyCreatePayload {
  state_code: string;
  district_name: string;
  taluk_name: string;
  village_code: string;
  village_name: string;
  survey_number: string;
  subdivision_number?: string | null;
  total_extent_sq_meters?: number | null;
  current_land_use?: string;
}

export interface InstrumentParty {
  id: string;
  legal_instrument_id: string;
  canonical_party_id?: string | null;
  canonical_match_status: string;
  canonical_match_basis?: string | null;
  canonical_confidence_score?: number | string | null;
  party_role: string;
  party_order: number;
  full_name: string;
  alias_names: string[];
  relation_type?: string | null;
  relative_name?: string | null;
  address?: string | null;
  id_proof_type?: string | null;
  id_proof_masked?: string | null;
  is_minor: boolean;
  guardian_name?: string | null;
  share_fraction: number | string;
  created_at: string;
}

export interface PropertySchedule {
  id: string;
  legal_instrument_id: string;
  property_id?: string | null;
  schedule_designation: string;
  extent_stated: number | string;
  unit_of_measure: string;
  extent_sq_meters: number | string;
  north_boundary: string;
  south_boundary: string;
  east_boundary: string;
  west_boundary: string;
  linear_measurements: Record<string, any>;
  created_at: string;
}

export interface LegalInstrument {
  id: string;
  property_id?: string | null;
  document_id: string;
  instrument_type: string;
  registration_status: string;
  document_number: string;
  book_number: string;
  sro_name: string;
  sro_code?: string | null;
  execution_date: string;
  registration_date?: string | null;
  consideration_amount?: number | string | null;
  market_value?: number | string | null;
  stamp_duty_paid?: number | string | null;
  recitals_summary?: string | null;
  is_verified: boolean;
  created_at: string;
  updated_at: string;
  parties: InstrumentParty[];
  schedules: PropertySchedule[];
}

export interface InstrumentListResponse {
  items: LegalInstrument[];
  total: number;
  skip: number;
  limit: number;
}

export type HypothesisStatus = 'PROPOSED' | 'ACCEPTED' | 'REJECTED' | 'DISPUTED' | 'ALTERNATIVE';

export interface LineagePartyNode {
  id: string;
  full_name: string;
  party_role: string;
  canonical_party_id?: string | null;
  alias_names: string[];
  id_proof_masked?: string | null;
  share_fraction?: number | null;
}

export interface LineageRelationship {
  id: string;
  source_party_id: string;
  target_party_id: string;
  transaction_id: string;
  relationship_type: string;
  hypothesis_status: HypothesisStatus;
  interpretation_branch_id: string;
  confidence_score: number;
  is_gap_bridge: boolean;
  reviewed_by_user_id?: string | null;
  reviewed_at?: string | null;
  reviewer_notes?: string | null;
  transaction_date?: string | null;
  document_number?: string | null;
  instrument_type?: string | null;
}

export interface PresumptiveOwner {
  party_id?: string | null;
  party_name: string;
  share: number;
  basis_transaction: string;
  branch_id: string;
  confidence: number;
  is_disputed: boolean;
  evidence_status: string;
  statutory_disclaimer: string;
}

export interface LineageGraphResponse {
  property_id: string;
  search_window_years: number;
  parties: LineagePartyNode[];
  relationships: LineageRelationship[];
  presumptive_current_owners: PresumptiveOwner[];
  branches: string[];
  has_cycles: boolean;
  disclaimer: string;
  evidence_coverage_notes: string;
}

export interface LineageSynthesizeResponse {
  property_id: string;
  search_window_years: number;
  relationships_synthesized: number;
  status: string;
  branches: string[];
  cycles_detected: boolean;
  undocumented_gaps: Record<string, any>[];
  disclaimer: string;
}

export interface LineageGapFinding {
  gap_type: string;
  severity: string;
  title: string;
  description: string;
  evidence_context: Record<string, any>;
  recommendation: string;
}

export interface RelationshipAdjudicateResponse {
  relationship: LineageRelationship;
  message: string;
}

export interface EncumbrancePropertyAllocation {
  id: string;
  property_id: string;
  parcel_charge_status: string;
  allocated_amount?: number | null;
  release_transaction_id?: string | null;
  release_date?: string | null;
}

export interface EncumbranceRecord {
  id: string;
  property_id?: string | null;
  ec_source_document_id: string;
  ec_type: string;
  search_period_start: string;
  search_period_end: string;
  originating_transaction_id?: string | null;
  charge_nature: string;
  charge_status: string;
  claimant_name: string;
  encumbered_amount?: number | null;
  released_amount?: number | null;
  remaining_amount?: number | null;
  discharge_transaction_id?: string | null;
  discharge_date?: string | null;
  notes?: string | null;
  created_at: string;
  encumbrance_properties: EncumbrancePropertyAllocation[];
}

export interface EncumbranceDiscrepancyFinding {
  category: string;
  severity: string;
  title: string;
  description: string;
  evidence_context: Record<string, any>;
  recommendation: string;
}

export interface FinancialLiabilitySummary {
  total_encumbered_principal: number;
  total_released_principal: number;
  estimated_remaining_principal: number;
  balance_status: string;
  balance_determination_notes: string;
  statutory_disclaimer: string;
}

export interface PropertyEncumbranceAnalysisResponse {
  property_id: string;
  search_period_start?: string | null;
  search_period_end?: string | null;
  active_charges_count: number;
  discharged_charges_count: number;
  unmatched_charges_count: number;
  disputed_charges_count: number;
  charges: EncumbranceRecord[];
  discrepancies: EncumbranceDiscrepancyFinding[];
  financial_liability_summary: FinancialLiabilitySummary;
  disclaimer: string;
}

export interface CorrelateDischargeResponse {
  charge: EncumbranceRecord;
  message: string;
}

export interface ReconciliationRecord {
  id: string;
  property_id: string;
  reconciliation_type: string;
  discrepancy_category: string;
  severity: string;
  status: 'UNRESOLVED' | 'EXPLAINED' | 'RESOLVED' | 'WAIVED';
  legal_instrument_id?: string | null;
  revenue_document_id?: string | null;
  registered_value?: string | null;
  revenue_value?: string | null;
  variance_percentage?: number | null;
  legal_implication: string;
  explanation?: string | null;
  resolved_by_user_id?: string | null;
  resolved_at?: string | null;
  created_at: string;
}

export interface ReconciliationDiscrepancySummary {
  total: number;
  critical: number;
  high: number;
  medium: number;
  low: number;
  unresolved: number;
  resolved: number;
  waived: number;
  missing_evidence_count: number;
  contradictory_discrepancy_count: number;
}

export interface EvidenceCoverageSummary {
  total_instruments_examined: number;
  total_revenue_documents_examined: number;
  total_encumbrance_records_examined: number;
  search_window_years: number;
  search_window_basis: string;
  search_start_date?: string | null;
  search_end_date?: string | null;
  missing_document_types: string[];
  coverage_notes: string;
}

export interface PropertyReconciliationResponse {
  property_id: string;
  total_discrepancies: number;
  unresolved_count: number;
  resolved_count: number;
  waived_count: number;
  discrepancies: ReconciliationRecord[];
  discrepancy_summary: ReconciliationDiscrepancySummary;
  coverage_summary: EvidenceCoverageSummary;
  statutory_disclaimers: string;
}

export interface ReconciliationResolveResponse {
  record: ReconciliationRecord;
  message: string;
}

export type AnalyticalClassification =
  | 'NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS'
  | 'POTENTIAL_ISSUES_REQUIRING_REVIEW'
  | 'SIGNIFICANT_DOCUMENTARY_DISCREPANCIES'
  | 'INSUFFICIENT_EVIDENCE'
  | 'UNRESOLVED_CONFLICTS';

export interface TitleExaminationReport {
  id: string;
  property_id: string;
  report_reference_no: string;
  search_period_years: number;
  search_start_date: string;
  search_end_date: string;
  analytical_classification: AnalyticalClassification | string;
  title_integrity_index: number;
  score_methodology_notice: string;
  examined_records_coverage: Record<string, any>;
  examination_limitations: string;
  red_flags: Array<{
    severity: string;
    code: string;
    description: string;
    legal_implication?: string | null;
    source_reference?: string | null;
  }>;
  current_presumptive_owners: Array<{
    name: string;
    share: number;
    root_deed?: string | null;
    acquisition_date?: string | null;
    is_disputed?: boolean;
    statutory_disclaimer?: string;
  }>;
  active_encumbrances_summary: Record<string, any>;
  reconciliation_summary: Record<string, any>;
  statutory_disclaimers: string;
  prepared_by_user_id: string;
  approved_by_user_id?: string | null;
  approved_at?: string | null;
  created_at: string;
}

export interface TitleReportListResponse {
  items: TitleExaminationReport[];
  total: number;
}

export interface TitleReportExportResponse {
  report_reference_no: string;
  property_id: string;
  export_format: 'MARKDOWN' | 'TEXT' | 'JSON';
  content: string;
  generated_at: string;
}
