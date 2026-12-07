from django.db.models import Sum
from .models import CATEGORY_CHOICES, Cart, Wishlist


def shop_context(request):
    """Provide global navigation categories and live cart/wishlist counts for all visitors."""
    cart_count = 0
    wishlist_count = 0
    if request.user.is_authenticated:
        cart_agg = Cart.objects.filter(user=request.user).aggregate(total=Sum('quantity'))
        cart_count = cart_agg['total'] or 0
        wishlist_count = Wishlist.objects.filter(user=request.user).count()
    else:
        raw_cart = request.session.get('cart', {})
        cart_count = sum(int(q) for q in raw_cart.values() if str(q).isdigit())

    return {
        'cart_count': cart_count,
        'wishlist_count': wishlist_count,
        'nav_categories': CATEGORY_CHOICES,
    }
