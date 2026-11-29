import { PORTFOLIO_CATEGORIES } from '../../content/portfolio-categories';

export interface SeoPageConfig {
  title: string;
  description: string;
  canonicalPath: string;
  robots?: string;
  ogType?: string;
  imagePath?: string;
}

export const SEO_PAGES: Record<string, SeoPageConfig> = {
  home: {
    title: 'Торты на заказ в Новосибирске — кондитерская Eltorto',
    description: 'Авторские торты на заказ в Новосибирске: детские, свадебные и корпоративные. Более 500 дизайнов, натуральные начинки, доставка по городу. Оставьте заявку на сайте.',
    canonicalPath: '/'
  },
  portfolio: {
    title: 'Портфолио тортов на заказ — Eltorto, Новосибирск',
    description: 'Более 500 авторских тортов с фото: детские, свадебные, праздничные и корпоративные. Выберите дизайн и закажите с доставкой по Новосибирску.',
    canonicalPath: '/portfolio'
  },
  fillings: {
    title: 'Начинки для торта на заказ — Eltorto, Новосибирск',
    description: 'Натуральные начинки для торта: сметанные, шоколадные, ягодные и фруктовые. Подберите вкус к дизайну и закажите торт с доставкой по Новосибирску.',
    canonicalPath: '/fillings'
  },
  order: {
    title: 'Заказать торт в Новосибирске — форма заказа | Eltorto',
    description: 'Оставьте заявку на торт: выберите дизайн, вес и начинку. Перезвоним, уточним детали и доставим по Новосибирску в удобное время.',
    canonicalPath: '/order'
  },
  reviews: {
    title: 'Отзывы о тортах Eltorto — Новосибирск',
    description: 'Реальные отзывы клиентов о тортах Eltorto: фото, оценки, сроки и доставка. Более 28 отзывов. Оставьте свой отзыв на сайте.',
    canonicalPath: '/reviews'
  },
  login: {
    title: 'Вход в админ-панель — Eltorto',
    description: 'Служебная страница для сотрудников кондитерской студии Eltorto.',
    canonicalPath: '/login',
    robots: 'noindex, nofollow'
  },
  notFound: {
    title: 'Страница не найдена — Eltorto',
    description: 'Запрошенная страница не найдена. Вернитесь на главную или откройте портфолио.',
    canonicalPath: '/',
    robots: 'noindex, follow'
  },
  admin: {
    title: 'Админ-панель — Eltorto',
    description: 'Служебный раздел кондитерской студии Eltorto.',
    canonicalPath: '/admin',
    robots: 'noindex, nofollow'
  }
};

export function resolveSeo(url: string): SeoPageConfig {
  const path = url.split('?')[0].split('#')[0].replace(/\/+$/, '') || '/';

  if (path === '/') {
    return SEO_PAGES['home'];
  }

  if (path.startsWith('/portfolio/')) {
    const slug = path.split('/')[2];
    const category = PORTFOLIO_CATEGORIES[slug];

    if (category) {
      return {
        title: category.metaTitle,
        description: category.metaDescription,
        canonicalPath: `/portfolio/${slug}`
      };
    }

    return {
      title: 'Торты на заказ в Новосибирске — Eltorto',
      description: 'Авторские торты на заказ в Новосибирске: дизайн, натуральные начинки и доставка. Каталог кондитерской Eltorto.',
      canonicalPath: `/portfolio/${slug}`
    };
  }

  const segment = path.split('/')[1];
  return SEO_PAGES[segment] ?? SEO_PAGES['notFound'];
}
