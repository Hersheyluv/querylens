import { NgModule } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule, Routes } from '@angular/router';
import { ReactiveFormsModule } from '@angular/forms';

import { BenchmarkComponent } from './benchmark.component';

const routes: Routes = [{ path: '', component: BenchmarkComponent }];

@NgModule({
  declarations: [BenchmarkComponent],
  imports: [CommonModule, ReactiveFormsModule, RouterModule.forChild(routes)],
})
export class BenchmarkModule {}
