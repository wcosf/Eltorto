import { DOCUMENT, isPlatformBrowser } from '@angular/common';
import { Inject, Injectable, PLATFORM_ID } from '@angular/core';
import { Meta, Title } from '@angular/platform-browser';
import { SeoPageConfig } from './seo.config';

@Injectable({ providedIn: 'root' })
export class SeoService {
  private readonly baseUrl = 'https://eltorto.ru';
  private readonly defaultImage = '/og-default.jpg';
  private readonly defaultRobots = 'index, follow, max-image-preview:large';

  constructor(
    private readonly titleService: Title,
    private readonly metaService: Meta,
    @Inject(DOCUMENT) private readonly document: Document,
    @Inject(PLATFORM_ID) private readonly platformId: object
  ) { }

  apply(config: SeoPageConfig): void {
    if (!isPlatformBrowser(this.platformId)) {
      return;
    }

    const canonicalUrl = `${this.baseUrl}${config.canonicalPath}`;
    const imageUrl = `${this.baseUrl}${config.imagePath ?? this.defaultImage}`;
    const robots = config.robots ?? this.defaultRobots;

    this.titleService.setTitle(config.title);
    this.metaService.updateTag({ name: 'description', content: config.description });
    this.metaService.updateTag({ name: 'robots', content: robots });
    this.metaService.updateTag({ property: 'og:type', content: config.ogType ?? 'website' });
    this.metaService.updateTag({ property: 'og:site_name', content: 'Eltorto' });
    this.metaService.updateTag({ property: 'og:locale', content: 'ru_RU' });
    this.metaService.updateTag({ property: 'og:title', content: config.title });
    this.metaService.updateTag({ property: 'og:description', content: config.description });
    this.metaService.updateTag({ property: 'og:url', content: canonicalUrl });
    this.metaService.updateTag({ property: 'og:image', content: imageUrl });
    this.metaService.updateTag({ name: 'twitter:card', content: 'summary_large_image' });
    this.metaService.updateTag({ name: 'twitter:title', content: config.title });
    this.metaService.updateTag({ name: 'twitter:description', content: config.description });
    this.metaService.updateTag({ name: 'twitter:image', content: imageUrl });

    this.setCanonical(canonicalUrl);
  }

  private setCanonical(href: string): void {
    let link = this.document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');

    if (!link) {
      link = this.document.createElement('link');
      link.setAttribute('rel', 'canonical');
      this.document.head.appendChild(link);
    }

    link.setAttribute('href', href);
  }
}
