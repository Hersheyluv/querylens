import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

export interface DocumentSummary {
  doc_id: number;
  title: string;
  category: string | null;
  created_at: string;
}

export interface DocumentListResponse {
  documents: DocumentSummary[];
  page: number;
  page_size: number;
  total: number;
}

export interface DocumentPayload {
  title: string;
  body: string;
  category?: string;
}

const API_BASE = '/api';

/**
 * HTTP service wrapping the backend's `/api/documents` CRUD endpoints
 * (docs/api-design.md), used by the Document Explorer.
 */
@Injectable({ providedIn: 'root' })
export class DocumentsApiService {
  constructor(private readonly http: HttpClient) {}

  list(page = 1, pageSize = 20): Observable<DocumentListResponse> {
    const params = new HttpParams().set('page', page).set('page_size', pageSize);
    return this.http.get<DocumentListResponse>(`${API_BASE}/documents`, { params });
  }

  create(payload: DocumentPayload): Observable<{ doc_id: number }> {
    return this.http.post<{ doc_id: number }>(`${API_BASE}/documents`, payload);
  }

  update(docId: number, payload: DocumentPayload): Observable<{ doc_id: number }> {
    return this.http.put<{ doc_id: number }>(`${API_BASE}/documents/${docId}`, payload);
  }

  delete(docId: number): Observable<void> {
    return this.http.delete<void>(`${API_BASE}/documents/${docId}`);
  }
}
