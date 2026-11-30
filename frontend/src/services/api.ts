/**
 * LandGov AI — Centralized REST API Service.
 *
 * Implements typed HTTP requests communicating with backend /api/v1 endpoints,
 * automatically injecting institutional authentication headers and parsing
 * Phase 0 standardized error schemas.
 */

import {
  CorrelateDischargeResponse,
  Document,
  DocumentPage,
  DocumentReviewStatusResponse,
  DocumentTagsResponse,
  DocumentVersionResponse,
  EncumbranceRecord,
  ExtractedField,
  InstrumentListResponse,
  IntegrityCheckResponse,
  LegalInstrument,
  LineageGapFinding,
  LineageGraphResponse,
  LineageSynthesizeResponse,
  OCRResult,
  Property,
  PropertyCreatePayload,
  PropertyEncumbranceAnalysisResponse,
  PropertyListResponse,
  PropertyReconciliationResponse,
  RelationshipAdjudicateResponse,
  ReconciliationResolveResponse,
  ReviewDecision,
  ReviewQueueResponse,
  ReviewRecord,
  SearchResponse,
  SearchSuggestionsResponse,
  SystemTagsResponse,
  TitleExaminationReport,
  TitleReportExportResponse,
  TitleReportListResponse,
  TokenResponse,
  User,
  VerifiedField,
} from '../types/api';

const API_BASE = '/api/v1';

class ApiClient {
  private currentUserId: string | null = null;
  private token: string | null = null;

  setUserId(userId: string | null) {
    this.currentUserId = userId;
  }

  getUserId(): string | null {
    return this.currentUserId;
  }

  setToken(token: string | null) {
    this.token = token;
    if (token) {
      localStorage.setItem('landgov_access_token', token);
    } else {
      localStorage.removeItem('landgov_access_token');
    }
  }

  getToken(): string | null {
    if (!this.token) {
      this.token = localStorage.getItem('landgov_access_token');
    }
    return this.token;
  }

  private getHeaders(contentType: string | null = 'application/json'): HeadersInit {
    const headers: Record<string, string> = {};
    if (contentType) {
      headers['Content-Type'] = contentType;
    }
    const token = this.getToken();
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    if (this.currentUserId) {
      headers['X-User-Id'] = this.currentUserId;
    }
    return headers;
  }

  private async handleResponse<T>(response: Response): Promise<T> {
    if (!response.ok) {
      let errorData;
      try {
        errorData = await response.json();
      } catch {
        errorData = { error: { code: 'HTTP_ERROR', message: response.statusText } };
      }
      const err = errorData.error || errorData;
      const error = new Error(err.message || 'An unexpected API error occurred.');
      (error as any).code = err.code || 'API_ERROR';
      (error as any).status = response.status;
      (error as any).details = err.details || {};
      throw error;
    }
    return response.json();
  }

  // --- Authentication Endpoints ---
  async login(username: string, password: string): Promise<TokenResponse> {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
    const data = await this.handleResponse<TokenResponse>(res);
    this.setToken(data.access_token);
    this.setUserId(data.user.id);
    return data;
  }

  async getMe(): Promise<User> {
    const res = await fetch(`${API_BASE}/auth/me`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse<User>(res);
  }

  async refreshToken(): Promise<TokenResponse> {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: 'POST',
      headers: this.getHeaders(),
    });
    const data = await this.handleResponse<TokenResponse>(res);
    this.setToken(data.access_token);
    return data;
  }

  // --- Health Endpoints ---
  async checkHealth(): Promise<{ status: string; app: string; version: string }> {
    const res = await fetch(`${API_BASE}/health`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async checkDatabaseHealth(): Promise<{ status: string; database: string }> {
    const res = await fetch(`${API_BASE}/health/database`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Document Endpoints ---
  async getDocuments(params: {
    page?: number;
    page_size?: number;
    document_type?: string;
    status?: string;
    sha256?: string;
  } = {}): Promise<{ total: number; page: number; page_size: number; total_pages: number; items: Document[] }> {
    const q = new URLSearchParams();
    if (params.page) q.set('page', params.page.toString());
    if (params.page_size) q.set('page_size', params.page_size.toString());
    if (params.document_type) q.set('document_type', params.document_type);
    if (params.status) q.set('status', params.status);
    if (params.sha256) q.set('sha256', params.sha256);

    const res = await fetch(`${API_BASE}/documents?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getDocument(documentId: string): Promise<Document> {
    const res = await fetch(`${API_BASE}/documents/${documentId}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async uploadDocument(formData: FormData): Promise<Document> {
    const res = await fetch(`${API_BASE}/documents`, {
      method: 'POST',
      headers: this.getHeaders(null), // multipart/form-data sets boundary automatically
      body: formData,
    });
    return this.handleResponse(res);
  }

  getOriginalDownloadUrl(documentId: string): string {
    return `${API_BASE}/documents/${documentId}/original`;
  }

  async verifyIntegrity(documentId: string): Promise<IntegrityCheckResponse> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/verify-integrity`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Page & Image Viewing ---
  async getDocumentPages(documentId: string): Promise<{ document_id: string; total_pages: number; pages: DocumentPage[] }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/pages`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getDocumentPage(documentId: string, pageNumber: number): Promise<DocumentPage> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/pages/${pageNumber}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  getPageImageUrl(documentId: string, pageNumber: number): string {
    return `${API_BASE}/documents/${documentId}/pages/${pageNumber}/image`;
  }

  getEnhancedImageUrl(documentId: string, pageNumber: number): string {
    return `${API_BASE}/documents/${documentId}/pages/${pageNumber}/enhanced`;
  }

  // --- OCR Endpoints ---
  async getOCRResults(documentId: string): Promise<{ document_id: string; ocr_results: OCRResult[] }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/ocr`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Field Extraction Endpoints ---
  async getExtractedFields(documentId: string): Promise<{ document_id: string; total_fields: number; fields: ExtractedField[] }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/fields`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Review & Verification Endpoints ---
  async getReviewQueue(params: {
    status?: string;
    document_type?: string;
    skip?: number;
    limit?: number;
  } = {}): Promise<ReviewQueueResponse> {
    const q = new URLSearchParams();
    if (params.status) q.set('status', params.status);
    if (params.document_type) q.set('document_type', params.document_type);
    if (params.skip !== undefined) q.set('skip', params.skip.toString());
    if (params.limit !== undefined) q.set('limit', params.limit.toString());

    const res = await fetch(`${API_BASE}/reviews/queue?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getDocumentReviewStatus(documentId: string): Promise<DocumentReviewStatusResponse> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/review-status`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async submitDocumentReview(
    documentId: string,
    payload: {
      overall_decision: string;
      remarks?: string;
      version: number;
      field_corrections?: Array<{
        extracted_field_id: string;
        action: ReviewDecision;
        corrected_value?: string;
        remarks?: string;
      }>;
    }
  ): Promise<{ message: string; review_record_id: string; new_status: string; new_version: number }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/reviews`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  async patchFieldVerification(
    fieldId: string,
    payload: {
      decision: ReviewDecision;
      corrected_value?: string;
      remarks?: string;
    }
  ): Promise<VerifiedField> {
    const res = await fetch(`${API_BASE}/fields/${fieldId}/verification`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  async getVerifiedFields(documentId: string): Promise<{ document_id: string; verified_fields: VerifiedField[] }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/verified-fields`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getDocumentVersions(documentId: string): Promise<{ document_id: string; total_versions: number; versions: DocumentVersionResponse[] }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/versions`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getReviewHistory(documentId: string): Promise<{ document_id: string; reviews: ReviewRecord[] }> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/reviews`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Search & Tag Endpoints ---
  async search(params: {
    q?: string;
    survey_no?: string;
    patta_no?: string;
    village?: string;
    taluk?: string;
    district?: string;
    state?: string;
    owner_name?: string;
    status?: string;
    document_type?: string;
    date_from?: string;
    date_to?: string;
    tag?: string;
    is_verified_only?: boolean;
    sort_by?: string;
    page?: number;
    page_size?: number;
  }): Promise<SearchResponse> {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        q.set(k, v.toString());
      }
    });

    const res = await fetch(`${API_BASE}/search?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getSuggestions(prefix: string, limit = 10): Promise<SearchSuggestionsResponse> {
    const q = new URLSearchParams({ q: prefix, limit: limit.toString() });
    const res = await fetch(`${API_BASE}/search/suggestions?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getDocumentTags(documentId: string): Promise<DocumentTagsResponse> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/tags`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async addDocumentTags(documentId: string, tags: string[]): Promise<DocumentTagsResponse> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/tags`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ tags }),
    });
    return this.handleResponse(res);
  }

  async removeDocumentTag(documentId: string, tagName: string): Promise<DocumentTagsResponse> {
    const res = await fetch(`${API_BASE}/documents/${documentId}/tags/${encodeURIComponent(tagName)}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getSystemTags(): Promise<SystemTagsResponse> {
    const res = await fetch(`${API_BASE}/tags`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Module 2: Property Parcel Endpoints ---
  async listProperties(params: {
    state_code?: string;
    district?: string;
    village?: string;
    survey_no?: string;
    skip?: number;
    limit?: number;
  } = {}): Promise<PropertyListResponse> {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        q.set(k, v.toString());
      }
    });
    const res = await fetch(`${API_BASE}/properties/?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getProperty(propertyId: string): Promise<Property> {
    const res = await fetch(`${API_BASE}/properties/${propertyId}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async registerProperty(payload: PropertyCreatePayload): Promise<Property> {
    const res = await fetch(`${API_BASE}/properties/`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  // --- Module 2: Legal Instrument Endpoints ---
  async listInstrumentsByProperty(
    propertyId: string,
    skip = 0,
    limit = 50
  ): Promise<InstrumentListResponse> {
    const q = new URLSearchParams({
      property_id: propertyId,
      skip: skip.toString(),
      limit: limit.toString(),
    });
    const res = await fetch(`${API_BASE}/instruments/?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getInstrument(instrumentId: string): Promise<LegalInstrument> {
    const res = await fetch(`${API_BASE}/instruments/${instrumentId}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  // --- Module 2: Lineage Engine Endpoints ---
  async synthesizeLineage(
    propertyId: string,
    searchWindowYears = 30
  ): Promise<LineageSynthesizeResponse> {
    const q = new URLSearchParams({
      search_window_years: searchWindowYears.toString(),
    });
    const res = await fetch(`${API_BASE}/lineage/${propertyId}/synthesize?${q.toString()}`, {
      method: 'POST',
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getLineageGraph(
    propertyId: string,
    branchId = 'ALL',
    includeRejected = false,
    searchWindowYears = 30
  ): Promise<LineageGraphResponse> {
    const q = new URLSearchParams({
      branch_id: branchId,
      include_rejected: includeRejected.toString(),
      search_window_years: searchWindowYears.toString(),
    });
    const res = await fetch(`${API_BASE}/lineage/${propertyId}?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async getLineageGaps(
    propertyId: string,
    searchWindowYears = 30
  ): Promise<LineageGapFinding[]> {
    const q = new URLSearchParams({
      search_window_years: searchWindowYears.toString(),
    });
    const res = await fetch(`${API_BASE}/lineage/${propertyId}/gaps?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async adjudicateLineageRelationship(
    propertyId: string,
    payload: {
      relationship_id: string;
      decision: string;
      interpretation_branch_id?: string | null;
      reviewer_notes: string;
    }
  ): Promise<RelationshipAdjudicateResponse> {
    const res = await fetch(`${API_BASE}/lineage/${propertyId}/adjudicate-relationship`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  // --- Module 2: Encumbrance Endpoints ---
  async getEncumbranceAnalysis(propertyId: string): Promise<PropertyEncumbranceAnalysisResponse> {
    const res = await fetch(`${API_BASE}/encumbrances/${propertyId}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async correlateDischarge(
    chargeId: string,
    payload: {
      discharge_transaction_id: string;
      discharge_date?: string | null;
      released_amount?: number | null;
      release_property_id?: string | null;
      is_full_discharge?: boolean;
      notes?: string | null;
    }
  ): Promise<CorrelateDischargeResponse> {
    const res = await fetch(`${API_BASE}/encumbrances/${chargeId}/correlate-discharge`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  async adjudicateEncumbrance(
    chargeId: string,
    payload: {
      decision: string;
      reviewer_notes: string;
      remaining_amount_override?: number | null;
    }
  ): Promise<EncumbranceRecord> {
    const res = await fetch(`${API_BASE}/encumbrances/${chargeId}/adjudicate`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  // --- Module 2: Reconciliation Endpoints ---
  async executeCrossVerification(
    propertyId: string,
    searchWindowYears = 30
  ): Promise<PropertyReconciliationResponse> {
    const res = await fetch(`${API_BASE}/reconciliation/${propertyId}/cross-verify`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ search_window_years: searchWindowYears }),
    });
    return this.handleResponse(res);
  }

  async getPropertyReconciliation(
    propertyId: string,
    statusFilter?: string
  ): Promise<PropertyReconciliationResponse> {
    const q = new URLSearchParams();
    if (statusFilter && statusFilter !== 'ALL') {
      q.set('status', statusFilter);
    }
    const query = q.toString() ? `?${q.toString()}` : '';
    const res = await fetch(`${API_BASE}/reconciliation/${propertyId}${query}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async resolveDiscrepancy(
    discrepancyId: string,
    payload: {
      status: 'RESOLVED' | 'EXPLAINED' | 'WAIVED';
      explanation: string;
    }
  ): Promise<ReconciliationResolveResponse> {
    const res = await fetch(`${API_BASE}/reconciliation/${discrepancyId}/resolve`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  // --- Module 2: Title Examination Report Endpoints ---
  async generateTitleReport(payload: {
    property_id: string;
    search_period_years?: number;
    include_disputed?: boolean;
    extent_variance_threshold?: number;
  }): Promise<TitleExaminationReport> {
    const res = await fetch(`${API_BASE}/title-reports/generate`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(payload),
    });
    return this.handleResponse(res);
  }

  async getTitleReportsByProperty(
    propertyId: string,
    limit = 50,
    offset = 0
  ): Promise<TitleReportListResponse> {
    const q = new URLSearchParams({
      limit: limit.toString(),
      offset: offset.toString(),
    });
    const res = await fetch(`${API_BASE}/title-reports/property/${propertyId}?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }

  async approveTitleReport(
    reportId: string,
    notes: string
  ): Promise<TitleExaminationReport> {
    const res = await fetch(`${API_BASE}/title-reports/${reportId}/approve`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ notes }),
    });
    return this.handleResponse(res);
  }

  async exportTitleReport(
    reportId: string,
    format: 'MARKDOWN' | 'TEXT' | 'JSON' = 'MARKDOWN'
  ): Promise<TitleReportExportResponse> {
    const q = new URLSearchParams({ format });
    const res = await fetch(`${API_BASE}/title-reports/${reportId}/export?${q.toString()}`, {
      headers: this.getHeaders(),
    });
    return this.handleResponse(res);
  }
}

export const api = new ApiClient();
