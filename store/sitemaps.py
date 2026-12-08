from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Product


class ProductSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return Product.objects.filter(available=True).order_by('pk')

    def lastmod(self, item):
        return item.updated_at


class StaticSitemap(Sitemap):
    priority = 0.6
    changefreq = 'monthly'
    pages = ['home', 'product_list']
    info_pages = ['about', 'contact', 'faq', 'shipping', 'returns', 'cancellation', 'privacy', 'terms']

    def items(self):
        return self.pages + self.info_pages

    def location(self, item):
        if item in self.info_pages:
            return reverse('information_page', args=[item])
        return reverse(item)
