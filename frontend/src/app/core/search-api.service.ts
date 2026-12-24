import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

export interface SearchResult {
  doc_id: number;
  score: number;
  title: string;
  snippet: string;
  category: string | null;
}

export interface SearchResponse {
  query: string;
  results: SearchResult[];
  took_ms: number;
  total_candidates: number;
  fuzzy_applied: boolean;
}

export interface SuggestResponse {
  prefix: string;
  suggestions: string[];
}

export interface StatsResponse {
  document_count: number;
  vocabulary_size: number;
  avg_document_length: number;
  index_size_bytes: number;
}

export interface RebuildResponse {
  documents_indexed: number;
  took_ms: number;
}

const API_BASE = '/api';

/**
 * HTTP service wrapping the backend's search/suggest/stats/rebuild
 * endpoints (docs/api-design.md). Returns plain `Observable`s so
 * components can compose them with `switchMap`/`debounceTime` for
 * cancellation of outdated requests.
 */
@Injectable({ providedIn: 'root' })
export class SearchApiService {
  constructor(private readonly http: HttpClient) {}

  search(query: string, k = 10, fuzzy = true, category: string | null = null): Observable<SearchResponse> {
    let params = new HttpParams().set('q', query).set('k', k).set('fuzzy', fuzzy);
    if (category) {
      params = params.set('category', category);
    }
    return this.http.get<SearchResponse>(`${API_BASE}/search`, { params });
  }

  suggest(prefix: string, limit = 10): Observable<SuggestResponse> {
    const params = new HttpParams().set('prefix', prefix).set('limit', limit);
    return this.http.get<SuggestResponse>(`${API_BASE}/suggest`, { params });
  }

  stats(): Observable<StatsResponse> {
    return this.http.get<StatsResponse>(`${API_BASE}/stats`);
  }

  rebuildIndex(): Observable<RebuildResponse> {
    return this.http.post<RebuildResponse>(`${API_BASE}/index/rebuild`, {});
  }
}
