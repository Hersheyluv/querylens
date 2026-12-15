import { NgModule } from '@angular/core';
import { BrowserModule } from '@angular/platform-browser';
import { HttpClientModule } from '@angular/common/http';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { RouterModule, Routes } from '@angular/router';

import { AppComponent } from './app.component';

/**
 * Route map for the four main workspaces. Each feature module/component is
 * a skeleton in Phase 2; full implementations land in Phase 7.
 */
const routes: Routes = [
  { path: '', redirectTo: 'search', pathMatch: 'full' },
  { path: 'search', loadChildren: () => import('./search/search.module').then((m) => m.SearchModule) },
  { path: 'documents', loadChildren: () => import('./documents/documents.module').then((m) => m.DocumentsModule) },
  { path: 'analytics', loadChildren: () => import('./analytics/analytics.module').then((m) => m.AnalyticsModule) },
  { path: 'benchmark', loadChildren: () => import('./benchmark/benchmark.module').then((m) => m.BenchmarkModule) },
];

@NgModule({
  declarations: [AppComponent],
  imports: [BrowserModule, HttpClientModule, FormsModule, ReactiveFormsModule, RouterModule.forRoot(routes)],
  bootstrap: [AppComponent],
})
export class AppModule {}
