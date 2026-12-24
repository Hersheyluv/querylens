import { Component, OnInit } from '@angular/core';
import { FormBuilder, Validators } from '@angular/forms';

import { DocumentSummary, DocumentsApiService } from '../core/documents-api.service';

/**
 * Document Explorer: CRUD over the corpus, triggering incremental index
 * updates on the backend (`IncrementalIndexer` via `/api/documents`).
 */
@Component({
  selector: 'ql-documents',
  template: `
    <div class="documents-workspace">
      <h1>Document Explorer</h1>

      <form [formGroup]="form" (ngSubmit)="submit()" class="document-form">
        <input formControlName="title" placeholder="Title" />
        <textarea formControlName="body" placeholder="Body text" rows="4"></textarea>
        <input formControlName="category" placeholder="Category (optional)" />
        <div class="form-actions">
          <button type="submit" [disabled]="form.invalid">
            {{ editingDocId === null ? 'Create document' : 'Save changes' }}
          </button>
          <button type="button" *ngIf="editingDocId !== null" (click)="cancelEdit()">Cancel</button>
        </div>
      </form>

      <p class="error" *ngIf="errorMessage">{{ errorMessage }}</p>

      <table class="document-table" *ngIf="documents.length">
        <thead>
          <tr>
            <th>ID</th>
            <th>Title</th>
            <th>Category</th>
            <th>Created</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr *ngFor="let doc of documents">
            <td>{{ doc.doc_id }}</td>
            <td>{{ doc.title }}</td>
            <td>{{ doc.category || '—' }}</td>
            <td>{{ doc.created_at }}</td>
            <td>
              <button type="button" (click)="startEdit(doc)">Edit</button>
              <button type="button" (click)="remove(doc.doc_id)">Delete</button>
            </td>
          </tr>
        </tbody>
      </table>

      <p *ngIf="!documents.length">No documents indexed yet.</p>
      <p class="meta">{{ total }} total document(s)</p>
    </div>
  `,
  styles: [
    `
      .documents-workspace { max-width: 800px; margin: 2rem auto; padding: 0 1rem; }
      .document-form { display: flex; flex-direction: column; gap: 0.5rem; margin-bottom: 1.5rem; }
      .document-form input, .document-form textarea { padding: 0.5rem; font-size: 1rem; }
      .form-actions { display: flex; gap: 0.5rem; }
      .document-table { width: 100%; border-collapse: collapse; }
      .document-table th, .document-table td { text-align: left; padding: 0.4rem; border-bottom: 1px solid #eee; }
      .error { color: #c0392b; }
      .meta { color: #666; font-size: 0.85rem; }
    `,
  ],
})
export class DocumentsComponent implements OnInit {
  documents: DocumentSummary[] = [];
  total = 0;
  editingDocId: number | null = null;
  errorMessage: string | null = null;

  form = this.fb.nonNullable.group({
    title: ['', Validators.required],
    body: ['', Validators.required],
    category: [''],
  });

  constructor(private readonly fb: FormBuilder, private readonly documentsApi: DocumentsApiService) {}

  ngOnInit(): void {
    this.reload();
  }

  reload(): void {
    this.documentsApi.list().subscribe({
      next: (response) => {
        this.documents = response.documents;
        this.total = response.total;
      },
      error: () => {
        this.errorMessage = 'Failed to load documents.';
      },
    });
  }

  submit(): void {
    if (this.form.invalid) {
      return;
    }
    const payload = this.form.getRawValue();
    const request =
      this.editingDocId === null
        ? this.documentsApi.create(payload)
        : this.documentsApi.update(this.editingDocId, payload);

    request.subscribe({
      next: () => {
        this.errorMessage = null;
        this.cancelEdit();
        this.reload();
      },
      error: () => {
        this.errorMessage = 'Failed to save document.';
      },
    });
  }

  startEdit(doc: DocumentSummary): void {
    this.editingDocId = doc.doc_id;
    this.form.patchValue({ title: doc.title, category: doc.category ?? '' });
  }

  cancelEdit(): void {
    this.editingDocId = null;
    this.form.reset({ title: '', body: '', category: '' });
  }

  remove(docId: number): void {
    this.documentsApi.delete(docId).subscribe({
      next: () => this.reload(),
      error: () => {
        this.errorMessage = 'Failed to delete document.';
      },
    });
  }
}
