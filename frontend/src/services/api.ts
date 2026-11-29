/**
 * LandGov AI — Centralized REST API Service.
 *
 * Implements typed HTTP requests communicating with backend /api/v1 endpoints,
 * automatically injecting institutional authentication headers and parsing
 * Phase 0 standardized error schemas.
 */

import {
  Document,
  DocumentPage,
  DocumentReviewStatusResponse,
  DocumentTagsResponse,
  DocumentVersionResponse,
  ExtractedField,
  IntegrityCheckResponse,
  OCRResult,
  ReviewDecision,
  ReviewQueueResponse,
  ReviewRecord,
  SearchResponse,
  SearchSuggestionsResponse,
  SystemTagsResponse,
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
}

export const api = new ApiClient();
