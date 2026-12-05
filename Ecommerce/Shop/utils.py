from functools import wraps
import logging

from django.core.cache import cache
from django.http import HttpResponse

logger = logging.getLogger(__name__)


def get_client_ip(request) -> str:
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', 'unknown')


def rate_limit(key_prefix: str, limit: int = 30, window: int = 60, methods: tuple[str, ...] = ('POST',)):
    """Cache-backed fixed-window rate limiter to protect sensitive endpoints under traffic spikes."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if methods and request.method not in methods:
                return view_func(request, *args, **kwargs)

            identifier = f"user:{request.user.pk}" if request.user.is_authenticated else f"ip:{get_client_ip(request)}"
            cache_key = f"rl:{key_prefix}:{identifier}"
            try:
                count = cache.get(cache_key, 0)
                if count >= limit:
                    return HttpResponse(
                        'Too many requests. Please wait a moment and try again.',
                        status=429,
                    )
                if count == 0:
                    cache.set(cache_key, 1, timeout=window)
                else:
                    try:
                        cache.incr(cache_key)
                    except ValueError:
                        cache.set(cache_key, count + 1, timeout=window)
            except Exception as exc:
                logger.warning('Rate limit cache check failed: %s', exc)

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
