import { Component, OnInit, computed, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { ApiService, Cake, Filling, Testimonial } from '../../services/api.service';
import { SanitizeHtmlPipe } from '../../pipes/sanitize-html.pipe';
import { ImagePreviewDialogComponent } from '../../shared/image-preview-dialog/image-preview-dialog.component';

@Component({
  selector: 'app-home',
  standalone: true,
  imports: [DatePipe, RouterLink, SanitizeHtmlPipe],
  templateUrl: './home.component.html',
  styleUrls: ['./home.component.scss']
})
export class HomeComponent implements OnInit {
  readonly cakes = signal<Cake[]>([]);
  readonly fillings = signal<Filling[]>([]);
  readonly testimonials = signal<Testimonial[]>([]);

  readonly cakesLoading = signal(true);
  readonly fillingsLoading = signal(true);
  readonly testimonialsLoading = signal(true);

  readonly cakesError = signal<string | null>(null);
  readonly fillingsError = signal<string | null>(null);
  readonly testimonialsError = signal<string | null>(null);

  readonly placeholderImage = '/images/placeholder-cake.jpg';
  readonly skeletonItems = [1, 2, 3];
  readonly stars = [1, 2, 3, 4, 5];

  readonly reviewViewModel = computed(() => this.testimonials().map(review => {
    const parts = this.splitTestimonial(review.text);
    return { ...review, heading: parts.heading, body: parts.body };
  }));

  readonly cakesLoop = computed(() => [...this.cakes(), ...this.cakes()]);
  readonly fillingsLoop = computed(() => [...this.fillings(), ...this.fillings()]);
  readonly reviewsLoop = computed(() => [...this.reviewViewModel(), ...this.reviewViewModel()]);

  private readonly jumpUntil = new WeakMap<HTMLElement, number>();

  constructor(private apiService: ApiService, private dialog: MatDialog) { }

  ngOnInit(): void {
    this.loadCakes();
    this.loadFillings();
    this.loadTestimonials();
  }

  loadCakes(): void {
    this.cakesLoading.set(true);
    this.cakesError.set(null);

    this.apiService.getFeaturedCakes().subscribe({
      next: (data: Cake[]) => {
        this.cakes.set(data || []);
        this.cakesLoading.set(false);
      },
      error: () => {
        this.cakesError.set('Не удалось загрузить рекомендованные торты');
        this.cakesLoading.set(false);
      }
    });
  }

  loadFillings(): void {
    this.fillingsLoading.set(true);
    this.fillingsError.set(null);

    this.apiService.getAvailableFillings().subscribe({
      next: (data: Filling[]) => {
        this.fillings.set(data || []);
        this.fillingsLoading.set(false);
      },
      error: () => {
        this.fillingsError.set('Не удалось загрузить каталог начинок');
        this.fillingsLoading.set(false);
      }
    });
  }

  loadTestimonials(): void {
    this.testimonialsLoading.set(true);
    this.testimonialsError.set(null);

    this.apiService.getHomePageTestimonials(6).subscribe({
      next: (data: Testimonial[]) => {
        this.testimonials.set(data || []);
        this.testimonialsLoading.set(false);
      },
      error: () => {
        this.testimonialsError.set('Не удалось загрузить отзывы');
        this.testimonialsLoading.set(false);
      }
    });
  }

  getCakeImageUrl(cake: Cake): string {
    return this.apiService.getCakeImageUrl(cake.imageUrl || cake.thumbnailUrl) || this.placeholderImage;
  }

  getFillingImageUrl(fileName: string): string {
    return this.apiService.getFillingImageUrl(fileName) || this.placeholderImage;
  }

  handleImageError(event: Event): void {
    const image = event.target as HTMLImageElement;
    if (!image.src.endsWith(this.placeholderImage)) {
      image.src = this.placeholderImage;
    }
  }

  openImagePreview(imageUrl: string, alt: string): void {
    if (!imageUrl || imageUrl === this.placeholderImage) return;

    this.dialog.open(ImagePreviewDialogComponent, {
      data: { imageUrl, alt },
      panelClass: 'image-preview-dialog'
    });
  }

  splitTestimonial(text: string): { heading: string; body: string } {
    const source = (text || '').trim();
    const plain = source.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();

    if (!plain) {
      return { heading: '', body: '' };
    }

    const match = plain.match(/^(.{1,60}?)([.!?]|$)/);

    if (!match) {
      return { heading: '', body: plain };
    }

    const heading = match[1].trim();
    const body = plain
      .slice(match[0].length)
      .replace(/^[.!?]+\s*/, '')
      .trim();

    return { heading, body };
  }

  scrollTrack(track: HTMLElement, direction: -1 | 1): void {
    const card = track.firstElementChild as HTMLElement | null;
    if (!card) return;

    const gap = parseFloat(getComputedStyle(track).columnGap || '0') || 0;
    const step = card.offsetWidth + gap;
    const half = track.scrollWidth / 2;

    if (direction < 0 && track.scrollLeft <= 1 && half > track.clientWidth) {
      this.jumpUntil.set(track, performance.now() + 400);
      track.scrollLeft = half;
    }

    track.scrollBy({ left: step * direction, behavior: 'smooth' });
  }

  loopTrack(event: Event): void {
    const track = event.target as HTMLElement;
    const guard = this.jumpUntil.get(track) ?? 0;

    if (performance.now() < guard) return;

    const half = track.scrollWidth / 2;

    if (half <= track.clientWidth) return;

    if (track.scrollLeft >= half) {
      track.scrollLeft -= half;
    }
  }
}
