import { Component } from '@angular/core';

@Component({
  selector: 'ql-root',
  template: `
    <nav>
      <a routerLink="/search">Search</a>
      <a routerLink="/documents">Documents</a>
      <a routerLink="/analytics">Analytics</a>
      <a routerLink="/benchmark">Benchmark</a>
    </nav>
    <router-outlet></router-outlet>
  `,
})
export class AppComponent {
  title = 'QueryLens';
}
