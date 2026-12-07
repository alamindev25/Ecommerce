from django.contrib.auth.signals import user_logged_in
from django.core.cache import cache
from django.db.backends.signals import connection_created
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Banner, Product, Review


def configure_sqlite_wal(sender, connection, **kwargs):
    """Enable WAL mode and busy timeout for SQLite to handle concurrent traffic cleanly."""
    if connection.vendor == 'sqlite':
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA journal_mode=WAL;')
            cursor.execute('PRAGMA synchronous=NORMAL;')
            cursor.execute('PRAGMA busy_timeout=5000;')
            cursor.execute('PRAGMA temp_store=MEMORY;')


connection_created.connect(configure_sqlite_wal)


def invalidate_catalog_cache():
    cache.delete('home_catalog_sections')
    cache.delete('shop_brands_list')


@receiver(post_save, sender=Product)
@receiver(post_delete, sender=Product)
@receiver(post_save, sender=Review)
@receiver(post_delete, sender=Review)
def on_product_or_review_change(sender, **kwargs):
    invalidate_catalog_cache()


@receiver(post_save, sender=Banner)
@receiver(post_delete, sender=Banner)
def on_banner_change(sender, **kwargs):
    cache.delete('home_banners')


@receiver(user_logged_in)
def on_user_login_merge_cart(sender, request, user, **kwargs):
    from .services import merge_session_cart_to_user

    if request and hasattr(request, 'session'):
        merge_session_cart_to_user(user, request.session)
