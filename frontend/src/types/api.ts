/**
 * LandGov AI — Frontend API and Domain Type Definitions.
 *
 * Strictly mirrors backend schemas from Phases 1 through 9.
 */

export type UserRole = 'ADMIN' | 'REVENUE_OFFICER' | 'REVIEWER' | 'AUDITOR';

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
