import { Component } from '@angular/core';
import { FormControl } from '@angular/forms';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { Observable, combineLatest, of } from 'rxjs';
import { catchError, debounceTime, distinctUntilChanged, map, startWith, switchMap } from 'rxjs/operators';

import { SearchApiService, SearchResponse, SearchResult } from '../core/search-api.service';

/**
 * Search Workspace: debounced, request-cancelling search box wired to the
 * real `/api/search` and `/api/suggest` endpoints.
 *
 * - `queryControl.valueChanges` is piped through `debounceTime` (250ms) and
 *   `distinctUntilChanged` so a request fires only once typing settles.
 * - `switchMap` into the HTTP call means a new keystroke's request
 *   unsubscribes/cancels whatever previous request was still in flight --
 *   satisfying "cancels outdated requests" without manual bookkeeping.
 * - Autocomplete suggestions are driven from the same debounced stream via
 *   a parallel `/suggest` call.
 */
@Component({
  selector: 'ql-search',
  template: `
    <div class="search-workspace">
      <h1>QueryLens</h1>
      <input
        class="search-box"
        type="text"
        placeholder="Search the corpus..."
        [formControl]="queryControl"
        autocomplete="off"
      />

      <ul class="suggestions" *ngIf="(suggestions$ | async)?.length && (queryControl.value ?? '').length > 0">
        <li *ngFor="let s of suggestions$ | async" (click)="applySuggestion(s)">{{ s }}</li>
      </ul>

      <ng-container *ngIf="searchState$ | async as state">
        <p class="meta" *ngIf="state.response as r">
          {{ r.total_candidates }} candidate(s), {{ r.results.length }} shown in {{ r.took_ms.toFixed(2) }}ms
          <span *ngIf="r.fuzzy_applied">(fuzzy matching applied)</span>
        </p>
        <p class="error" *ngIf="state.error">{{ state.error }}</p>

        <ul class="results" *ngIf="state.response">
          <li *ngFor="let result of state.response.results" class="result">
            <div class="result-title">{{ result.title }}</div>
            <div class="result-snippet" [innerHTML]="highlight(result.snippet)"></div>
            <div class="result-meta">
              score: {{ result.score.toFixed(3) }}
              <span *ngIf="result.category"> · {{ result.category }}</span>
            </div>
          </li>
        </ul>

        <p *ngIf="state.response && state.response.results.length === 0 && (queryControl.value ?? '').length > 0">
          No results for "{{ state.response.query }}".
        </p>
      </ng-container>
    </div>
  `,
  styles: [
    `
      .search-workspace { max-width: 640px; margin: 2rem auto; padding: 0 1rem; }
      .search-box { width: 100%; font-size: 1.1rem; padding: 0.6rem; box-sizing: border-box; }
      .suggestions { list-style: none; margin: 0; padding: 0; border: 1px solid #ddd; }
      .suggestions li { padding: 0.3rem 0.6rem; cursor: pointer; }
      .suggestions li:hover { background: #f0f0f0; }
      .results { list-style: none; margin: 1rem 0; padding: 0; }
      .result { border-bottom: 1px solid #eee; padding: 0.75rem 0; }
      .result-title { font-weight: 600; }
      .result-snippet { color: #333; }
      .result-snippet ::ng-deep mark { background: #ffe58f; }
      .result-meta { color: #888; font-size: 0.85rem; }
      .meta { color: #666; font-size: 0.9rem; }
      .error { color: #c0392b; }
    `,
  ],
})
export class SearchComponent {
  queryControl = new FormControl('');

  private readonly debouncedQuery$ = this.queryControl.valueChanges.pipe(
    startWith(this.queryControl.value),
    map((q) => (q ?? '').trim()),
    debounceTime(250),
    distinctUntilChanged(),
  );

  readonly suggestions$: Observable<string[]> = this.debouncedQuery$.pipe(
    switchMap((q) => {
      if (!q) {
        return of<string[]>([]);
      }
      return this.searchApi.suggest(q, 5).pipe(
        map((r) => r.suggestions),
        catchError(() => of<string[]>([])),
      );
    }),
  );

  readonly searchState$: Observable<{ response: SearchResponse | null; error: string | null }> =
    this.debouncedQuery$.pipe(
      switchMap((q) => {
        if (!q) {
          return of({ response: null, error: null });
        }
        return this.searchApi.search(q).pipe(
          map((response) => ({ response, error: null })),
          catchError(() => of({ response: null, error: 'Search request failed.' })),
        );
      }),
    );

  constructor(private readonly searchApi: SearchApiService, private readonly sanitizer: DomSanitizer) {}

  applySuggestion(term: string): void {
    this.queryControl.setValue(term);
  }

  highlight(snippet: string): SafeHtml {
    // Snippet already contains escaped text from the backend except for
    // the `<mark>` tags it deliberately inserts, so this is safe to render.
    return this.sanitizer.bypassSecurityTrustHtml(snippet);
  }
}
