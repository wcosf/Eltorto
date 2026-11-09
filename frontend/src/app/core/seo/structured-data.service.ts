import { DOCUMENT, isPlatformBrowser } from '@angular/common';
import { Inject, Injectable, PLATFORM_ID } from '@angular/core';
import { ApiService, ContactSettings } from '../../services/api.service';

@Injectable({ providedIn: 'root' })
export class StructuredDataService {
  private readonly baseUrl = 'https://eltorto.ru';
  private initialized = false;

  constructor(
    private readonly apiService: ApiService,
    @Inject(DOCUMENT) private readonly document: Document,
    @Inject(PLATFORM_ID) private readonly platformId: object
  ) { }

  init(): void {
    if (this.initialized || !isPlatformBrowser(this.platformId)) {
      return;
    }

    this.initialized = true;

    this.apiService.getContacts().subscribe({
      next: contacts => this.injectBakery(contacts),
      error: () => { }
    });
  }

  private injectBakery(contacts: ContactSettings): void {
    const scriptId = 'ld-bakery';
    const data = this.buildBakery(contacts);
    let script = this.document.getElementById(scriptId) as HTMLScriptElement | null;

    if (!script) {
      script = this.document.createElement('script');
      script.id = scriptId;
      script.type = 'application/ld+json';
      this.document.head.appendChild(script);
    }

    script.textContent = JSON.stringify(data);
  }

  private buildBakery(contacts: ContactSettings): Record<string, unknown> {
    const streetAddress = (contacts.address ?? '')
      .replace(/\b\d{6}\b/g, '')
      .replace(/^г\.?\s*Новосибирск,?\s*/i, '')
      .replace(/^Новосибирск,?\s*/i, '')
      .replace(/^[,\s]+/, '')
      .trim();

    const address: Record<string, unknown> = {
      '@type': 'PostalAddress',
      addressLocality: 'Новосибирск',
      addressRegion: 'Новосибирская область',
      addressCountry: 'RU'
    };

    if (streetAddress) {
      address['streetAddress'] = streetAddress;
    }

    const data: Record<string, unknown> = {
      '@context': 'https://schema.org',
      '@type': 'Bakery',
      '@id': `${this.baseUrl}/#bakery`,
      name: 'Eltorto',
      url: `${this.baseUrl}/`,
      logo: `${this.baseUrl}/images/logo/logo-icon.png`,
      image: `${this.baseUrl}/og-default.jpg`,
      telephone: contacts.phone,
      email: contacts.email,
      address,
      areaServed: {
        '@type': 'City',
        name: 'Новосибирск'
      },
      openingHoursSpecification: [
        {
          '@type': 'OpeningHoursSpecification',
          dayOfWeek: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
          opens: '08:00',
          closes: '20:00'
        }
      ],
      sameAs: ['https://vk.com/eltorto_ru', 'https://t.me/ElTortonsk']
    };

    if (contacts.mapUrl) {
      data['hasMap'] = contacts.mapUrl;
    }

    return data;
  }
}
