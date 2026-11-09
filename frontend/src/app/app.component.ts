import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterOutlet, Router, NavigationEnd } from '@angular/router';
import { NavbarComponent } from './components/navbar/navbar.component';
import { FooterComponent } from './components/footer/footer.component';
import { ScrollToTopComponent } from './shared/scroll-to-top/scroll-to-top.component';
import { filter } from 'rxjs/operators';
import { AuthService } from './core/auth.service';
import { SeoService } from './core/seo/seo.service';
import { StructuredDataService } from './core/seo/structured-data.service';
import { resolveSeo } from './core/seo/seo.config';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, RouterOutlet, NavbarComponent, FooterComponent, ScrollToTopComponent],
  templateUrl: './app.component.html',
  styleUrls: ['./app.component.scss']
})

export class AppComponent implements OnInit {
  title = 'Eltorto';

  constructor(
    public router: Router,
    private authService: AuthService,
    private seoService: SeoService,
    private structuredDataService: StructuredDataService
  ) { }

  get showFooter(): boolean {
    return !this.router.url.startsWith('/admin') &&
      this.router.url !== '/login';
  }

  ngOnInit() {
    this.authService.initializeAuthState();
    this.applySeo(this.router.url);
    this.structuredDataService.init();

    this.router.events.pipe(
      filter(event => event instanceof NavigationEnd)
    ).subscribe((event: NavigationEnd) => {
      this.applySeo(event.urlAfterRedirects);
      this.scrollToTop();
    });

    this.scrollToTop();

    window.addEventListener('load', () => {
      this.scrollToTop();
    });
  }

  private applySeo(url: string): void {
    this.seoService.apply(resolveSeo(url));
  }

  private scrollToTop() {
    setTimeout(() => {
      window.scrollTo({
        top: 0,
        left: 0,
        behavior: 'smooth'
      });
    }, 100);
  }
}
