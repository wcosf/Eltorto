import { Component, OnInit, AfterViewInit, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { ApiService, Cake, Category, PaginatedResponse } from '../../services/api.service';
import { ImagePreviewDialogComponent } from '../../shared/image-preview-dialog/image-preview-dialog.component';

@Component({
  selector: 'app-portfolio',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './portfolio.component.html',
  styleUrls: ['./portfolio.component.scss']
})
export class PortfolioComponent implements OnInit, AfterViewInit {
  categories: Category[] = [];
  allCakes: Cake[] = [];
  cakes: Cake[] = [];
  skeletons = [1, 2, 3, 4, 5, 6];
  selectedCategory: string = 'all';
  isLoading = false;
  error: string | null = null;

  readonly navbarHeight = 74;

  currentPage = 1;
  pageSize = 24;
  totalPages = 0;
  totalItems = 0;

  placeholderImage = '/images/placeholder-cake.jpg';

  constructor(public apiService: ApiService, private dialog: MatDialog, private router: Router) { }

  ngOnInit(): void {
    this.loadCategories();
    this.loadAllCakes();
  }

  ngAfterViewInit(): void {
    setTimeout(() => this.checkVisibility(), 100);
  }

  @HostListener('window:scroll', ['$event'])
  onScroll(): void {
    this.checkVisibility();
  }

  checkVisibility(): void {
    const elements = document.querySelectorAll('.animate-on-scroll');
    const windowHeight = window.innerHeight;
    const triggerPoint = 100;

    elements.forEach(element => {
      const rect = element.getBoundingClientRect();
      if (rect.top < windowHeight - triggerPoint) {
        element.classList.add('visible');
      }
    });
  }

  loadCategories(): void {
    this.apiService.getCategories().subscribe({
      next: (categories) => {
        if (categories && Array.isArray(categories) && categories.length > 0) {
          this.categories = categories.sort((a, b) => a.sortOrder - b.sortOrder);
        } else {
          this.categories = [];
        }
      },
      error: () => {
        this.categories = [];
      }
    });
  }

  loadAllCakes(): void {
    this.isLoading = true;
    this.error = null;

    if (this.selectedCategory === 'all') {
      this.apiService.getCakesPaged(1, 1000).subscribe({
        next: (response: PaginatedResponse<Cake>) => {
          this.allCakes = response?.items || [];
          this.totalItems = this.allCakes.length;
          this.updatePagination();
          this.isLoading = false;
          setTimeout(() => this.checkVisibility(), 100);
        },
        error: () => {
          this.error = 'Не удалось загрузить портфолио';
          this.isLoading = false;
        }
      });
    } else {
      this.apiService.getCakesByCategory(this.selectedCategory, 1, 1000).subscribe({
        next: (cakes: Cake[]) => {
          this.allCakes = cakes || [];
          this.totalItems = this.allCakes.length;
          this.updatePagination();
          this.isLoading = false;
          setTimeout(() => this.checkVisibility(), 100);
        },
        error: () => {
          this.error = 'Не удалось загрузить торты категории';
          this.isLoading = false;
        }
      });
    }
  }

  updatePagination(): void {
    this.totalPages = Math.ceil(this.totalItems / this.pageSize);

    if (this.currentPage > this.totalPages && this.totalPages > 0) {
      this.currentPage = 1;
    }

    const startIndex = (this.currentPage - 1) * this.pageSize;
    const endIndex = startIndex + this.pageSize;
    this.cakes = this.allCakes.slice(startIndex, endIndex);
  }

  filterByCategory(categorySlug: string): void {
    this.selectedCategory = categorySlug;
    this.currentPage = 1;
    this.loadAllCakes();
  }

  resetFilter(): void {
    this.selectedCategory = 'all';
    this.currentPage = 1;
    this.loadAllCakes();
  }

  changePage(page: number): void {
    if (page < 1 || page > this.totalPages) return;
    this.currentPage = page;
    this.updatePagination();

    setTimeout(() => {
      const galleryElement = document.querySelector('.portfolio-grid-section');
      if (!galleryElement) return;

      const filters = document.querySelector('.filters-section');
      const filtersHeight = filters ? filters.getBoundingClientRect().height : 0;
      const top = galleryElement.getBoundingClientRect().top + window.scrollY - this.navbarHeight - filtersHeight;

      window.scrollTo({ top, behavior: 'smooth' });
    }, 100);
  }

  get visibleFrom(): number {
    return (this.currentPage - 1) * this.pageSize + 1;
  }

  get visibleTo(): number {
    return Math.min(this.currentPage * this.pageSize, this.totalItems);
  }

  getPageNumbers(): number[] {
    if (!this.totalPages || this.totalPages <= 0) return [];

    const pages: number[] = [];
    const maxVisible = 5;
    let start = Math.max(1, this.currentPage - Math.floor(maxVisible / 2));
    let end = Math.min(this.totalPages, start + maxVisible - 1);

    if (end - start + 1 < maxVisible) {
      start = Math.max(1, end - maxVisible + 1);
    }

    for (let i = start; i <= end; i++) {
      pages.push(i);
    }
    return pages;
  }

  getCakeImageUrl(cake: Cake): string {
    const fileName = cake.imageUrl || cake.thumbnailUrl;
    return this.apiService.getCakeImageUrl(fileName);
  }

  handleImageError(event: any): void {
    if (event.target.src !== this.placeholderImage) {
      event.target.src = this.placeholderImage;
      event.target.onerror = null;
    }
  }

  openImagePreview(imageUrl: string, alt: string): void {
    if (!imageUrl) return;
    this.dialog.open(ImagePreviewDialogComponent, {
      data: { imageUrl, alt },
      panelClass: 'image-preview-dialog'
    });
  }

  orderCake(cake: Cake): void {
    this.router.navigate(['/order'], { queryParams: { cake: cake.id } }).then(() => {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }
}
