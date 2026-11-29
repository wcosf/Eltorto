import { Component, OnInit, AfterViewInit, HostListener, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { Subscription } from 'rxjs';
import { ApiService, Cake, Category, PaginatedResponse } from '../../services/api.service';
import { ImagePreviewDialogComponent } from '../../shared/image-preview-dialog/image-preview-dialog.component';
import { SeoService } from '../../core/seo/seo.service';
import { StructuredDataService } from '../../core/seo/structured-data.service';
import { PORTFOLIO_CATEGORIES, PortfolioCategoryContent } from '../../content/portfolio-categories';

@Component({
  selector: 'app-portfolio',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './portfolio.component.html',
  styleUrls: ['./portfolio.component.scss']
})
export class PortfolioComponent implements OnInit, AfterViewInit, OnDestroy {
  categories: Category[] = [];
  cakes: Cake[] = [];
  skeletons = [1, 2, 3, 4, 5, 6];
  selectedCategory: string = 'all';
  categoryContent: PortfolioCategoryContent | null = null;
  dynamicCategoryName = '';
  isLoading = false;
  error: string | null = null;

  readonly navbarHeight = 74;
  private readonly baseUrl = 'https://eltorto.ru';
  private routeSubscription?: Subscription;

  currentPage = 1;
  pageSize = 24;
  totalPages = 0;
  totalItems = 0;

  placeholderImage = '/images/placeholder-cake.jpg';

  constructor(
    public apiService: ApiService,
    private dialog: MatDialog,
    private router: Router,
    private route: ActivatedRoute,
    private seoService: SeoService,
    private structuredData: StructuredDataService
  ) { }

  ngOnInit(): void {
    this.loadCategories();
    this.routeSubscription = this.route.paramMap.subscribe(params => {
      this.applyCategory(params.get('category') ?? 'all');
    });
  }

  ngAfterViewInit(): void {
    setTimeout(() => this.checkVisibility(), 100);
  }

  ngOnDestroy(): void {
    this.routeSubscription?.unsubscribe();
    this.structuredData.clearBreadcrumbs();
    this.structuredData.clearFaq();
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

  get pageTitle(): string {
    if (this.categoryContent) {
      return this.categoryContent.h1;
    }

    if (this.selectedCategory !== 'all') {
      return this.dynamicCategoryName
        ? `${this.dynamicCategoryName} на заказ в Новосибирске`
        : 'Торты на заказ в Новосибирске';
    }

    return 'Наше портфолио';
  }

  get pageLead(): string {
    if (this.categoryContent) {
      return this.categoryContent.lead;
    }

    if (this.selectedCategory !== 'all') {
      return this.dynamicCategoryName
        ? `${this.dynamicCategoryName} от Eltorto: авторский дизайн, натуральные начинки и доставка по Новосибирску.`
        : 'Авторские торты на заказ в Новосибирске: дизайн, натуральные начинки и доставка.';
    }

    return 'Вдохновляйтесь нашими работами и воплощайте свои идеи';
  }

  get designText(): string | null {
    return this.categoryContent?.designText ?? null;
  }

  loadCategories(): void {
    this.apiService.getCategories().subscribe({
      next: (categories) => {
        this.categories = (categories ?? []).sort((a, b) => a.sortOrder - b.sortOrder);
        this.syncCategory();
      },
      error: () => {
        this.categories = [];
      }
    });
  }

  private applyCategory(slug: string): void {
    this.currentPage = 1;
    this.structuredData.clearBreadcrumbs();
    this.structuredData.clearFaq();

    if (slug === 'all') {
      this.selectedCategory = 'all';
      this.categoryContent = null;
      this.dynamicCategoryName = '';
      this.loadCakes();
      return;
    }

    this.selectedCategory = slug;
    this.categoryContent = PORTFOLIO_CATEGORIES[slug] ?? null;
    this.dynamicCategoryName = this.categoryContent?.name
      ?? this.categories.find(category => category.slug === slug)?.name
      ?? '';

    if (this.categoryContent) {
      this.setBreadcrumbs(this.categoryContent.name, slug);
    }

    this.syncCategory();
    this.loadCakes();
  }

  private syncCategory(): void {
    if (this.selectedCategory === 'all') {
      return;
    }

    const category = this.categories.find(item => item.slug === this.selectedCategory);

    if (!category) {
      if (this.categories.length > 0 && !this.categoryContent) {
        this.router.navigate(['/portfolio'], { replaceUrl: true });
      }
      return;
    }

    if (!this.categoryContent) {
      this.dynamicCategoryName = category.name;
      this.seoService.apply({
        title: `${category.name} на заказ в Новосибирске — Eltorto`,
        description: `${category.name} на заказ в Новосибирске: авторский дизайн, натуральные начинки и доставка по городу. Каталог кондитерской Eltorto.`,
        canonicalPath: `/portfolio/${category.slug}`
      });
    }

    this.setBreadcrumbs(category.name, category.slug);
  }

  private setBreadcrumbs(name: string, slug: string): void {
    this.structuredData.setBreadcrumbs([
      { name: 'Главная', url: `${this.baseUrl}/` },
      { name: 'Портфолио', url: `${this.baseUrl}/portfolio` },
      { name, url: `${this.baseUrl}/portfolio/${slug}` }
    ]);
  }

  private loadCakes(): void {
    this.isLoading = true;
    this.error = null;

    this.apiService.getCakesPaged(this.currentPage, this.pageSize, this.selectedCategory).subscribe({
      next: (response: PaginatedResponse<Cake>) => {
        this.cakes = response?.items ?? [];
        this.totalItems = response?.totalCount ?? 0;
        this.totalPages = response?.totalPages ?? 0;
        this.isLoading = false;
        setTimeout(() => this.checkVisibility(), 100);
      },
      error: () => {
        this.error = 'Не удалось загрузить портфолио';
        this.isLoading = false;
      }
    });
  }

  changePage(page: number): void {
    if (page < 1 || page > this.totalPages || page === this.currentPage) {
      return;
    }

    this.currentPage = page;
    this.loadCakes();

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
    return this.totalItems === 0 ? 0 : (this.currentPage - 1) * this.pageSize + 1;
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
