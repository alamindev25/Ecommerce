import uuid
from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count, F
from django.utils import timezone

from .models import CATEGORY_CHOICES, Banner, Cart, Coupon, Customer, OrderPlaced, Product
from .signals import invalidate_catalog_cache

SHIPPING_CHARGE = 70.0
FREE_SHIPPING_THRESHOLD = 5000.0


class StockError(ValueError):
    """Raised when requested quantity exceeds available product stock."""


def get_home_banners() -> list[Banner]:
    """Fetch and cache active hero banners uploaded from Django Admin."""
    cached = cache.get('home_banners')
    if cached is not None:
        return cached
    banners = list(Banner.objects.filter(is_active=True).order_by('display_order', '-id'))
    cache.set('home_banners', banners, timeout=300)
    return banners


def get_home_catalog_sections() -> dict:
    """Fetch and cache active products grouped by category for high-traffic homepage loads."""
    cached = cache.get('home_catalog_sections')
    if cached is not None:
        return cached

    products = list(
        Product.objects.filter(is_active=True)
        .annotate(avg_rating=Avg('reviews__rating'), review_count=Count('reviews'))
        .order_by('-is_featured', '-id')
    )

    grouped = {code: [] for code, _ in CATEGORY_CHOICES}
    featured = []
    for product in products:
        if product.category in grouped:
            grouped[product.category].append(product)
        if product.is_featured:
            featured.append(product)

    if not featured:
        featured = products[:8]

    result = {
        'gentspants': grouped['GP'],
        'sares': grouped['S'],
        'borkhs': grouped['BK'],
        'lehengas': grouped['L'],
        'babyfashions': grouped['BF'],
        'featured_products': featured[:8],
    }
    cache.set('home_catalog_sections', result, timeout=300)
    return result


def calculate_cart_summary(cart_items, coupon: Coupon | None = None) -> dict:
    subtotal = round(sum(item.quantity * item.product.discounted_price for item in cart_items), 2)
    total_items = sum(item.quantity for item in cart_items)

    discount_amount = 0.0
    applied_coupon = None
    if coupon and coupon.is_valid_for(subtotal):
        discount_amount = round(subtotal * (coupon.discount_percent / 100.0), 2)
        applied_coupon = coupon

    discounted_subtotal = max(0.0, round(subtotal - discount_amount, 2))
    if subtotal == 0:
        shipping = 0.0
    elif discounted_subtotal >= FREE_SHIPPING_THRESHOLD:
        shipping = 0.0
    else:
        shipping = SHIPPING_CHARGE

    total_amount = round(discounted_subtotal + shipping, 2)
    free_shipping_remaining = max(0.0, round(FREE_SHIPPING_THRESHOLD - discounted_subtotal, 2))

    return {
        'amount': subtotal,
        'discount_amount': discount_amount,
        'discounted_subtotal': discounted_subtotal,
        'shipping': shipping,
        'totalamount': total_amount,
        'total_items': total_items,
        'free_shipping_remaining': free_shipping_remaining,
        'applied_coupon': applied_coupon,
    }


@transaction.atomic
def add_product_to_cart(user, product_id: int, quantity: int = 1) -> Cart:
    quantity = max(1, int(quantity))
    product = Product.objects.select_for_update().get(pk=product_id, is_active=True)
    if product.stock < 1:
        raise StockError(f'"{product.title}" is currently out of stock.')

    cart_item, created = Cart.objects.select_for_update().get_or_create(
        user=user,
        product=product,
        defaults={'quantity': min(quantity, product.stock)},
    )
    if not created:
        new_qty = cart_item.quantity + quantity
        if new_qty > product.stock:
            cart_item.quantity = product.stock
            cart_item.save(update_fields=['quantity', 'updated_at'])
            raise StockError(f'Only {product.stock} unit(s) of "{product.title}" available in stock.')
        cart_item.quantity = new_qty
        cart_item.save(update_fields=['quantity', 'updated_at'])
    elif quantity > product.stock:
        raise StockError(f'Only {product.stock} unit(s) of "{product.title}" available in stock.')

    return cart_item


@transaction.atomic
def update_cart_quantity(user, product_id: int, delta: int, coupon: Coupon | None = None) -> dict:
    cart_item = Cart.objects.select_for_update().select_related('product').get(user=user, product_id=product_id)
    new_qty = cart_item.quantity + delta

    if delta > 0 and new_qty > cart_item.product.stock:
        raise StockError(f'Maximum available stock ({cart_item.product.stock}) reached.')

    if new_qty < 1:
        cart_item.delete()
        item_qty = 0
        item_total = 0.0
    else:
        cart_item.quantity = new_qty
        cart_item.save(update_fields=['quantity', 'updated_at'])
        item_qty = cart_item.quantity
        item_total = cart_item.total_cost

    remaining_items = list(Cart.objects.filter(user=user).select_related('product'))
    summary = calculate_cart_summary(remaining_items, coupon=coupon)
    summary['quantity'] = item_qty
    summary['item_total'] = item_total
    return summary


@transaction.atomic
def remove_cart_item(user, product_id: int, coupon: Coupon | None = None) -> dict:
    Cart.objects.filter(user=user, product_id=product_id).delete()
    remaining_items = list(Cart.objects.filter(user=user).select_related('product'))
    return calculate_cart_summary(remaining_items, coupon=coupon)


@transaction.atomic
def place_order_for_user(
    user,
    customer_id: int,
    payment_method: str = 'COD',
    transaction_id: str = '',
    coupon: Coupon | None = None,
) -> tuple[str, list[OrderPlaced]]:
    """
    Atomically validate stock with row-level locks (ordered by product ID to prevent deadlocks),
    deduct inventory, snapshot unit prices, create OrderPlaced records, and clear the cart.
    """
    customer = Customer.objects.get(pk=customer_id, user=user)
    cart_items = list(Cart.objects.select_for_update().filter(user=user).select_related('product'))
    if not cart_items:
        raise ValueError('Your cart is empty.')

    product_ids = sorted({item.product_id for item in cart_items})
    locked_products = {
        p.id: p
        for p in Product.objects.select_for_update().filter(id__in=product_ids).order_by('id')
    }

    for item in cart_items:
        product = locked_products[item.product_id]
        if not product.is_active:
            raise StockError(f'"{product.title}" is no longer available.')
        if item.quantity > product.stock:
            raise StockError(f'Insufficient stock for "{product.title}" (available: {product.stock}).')

    summary = calculate_cart_summary(cart_items, coupon=coupon)
    discount_factor = 1.0
    if summary['amount'] > 0 and summary['discount_amount'] > 0:
        discount_factor = summary['discounted_subtotal'] / summary['amount']

    order_number = f"PNL-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    payment_status = 'Paid' if payment_method in {'Bkash', 'Nagad', 'Card'} and transaction_id.strip() else 'Pending'

    created_orders = []
    for idx, item in enumerate(cart_items):
        product = locked_products[item.product_id]
        Product.objects.filter(pk=product.pk).update(stock=F('stock') - item.quantity)

        effective_unit_price = round(product.discounted_price * discount_factor, 2)
        order = OrderPlaced.objects.create(
            order_number=order_number,
            user=user,
            customer=customer,
            product=product,
            quantity=item.quantity,
            unit_price=effective_unit_price,
            shipping_charge=summary['shipping'] if idx == 0 else 0.0,
            payment_method=payment_method,
            payment_status=payment_status,
            transaction_id=transaction_id.strip(),
            status='Pending',
        )
        created_orders.append(order)

    Cart.objects.filter(user=user).delete()
    invalidate_catalog_cache()
    return order_number, created_orders


@transaction.atomic
def cancel_order_for_user(user, order_id: int) -> OrderPlaced:
    order = OrderPlaced.objects.select_for_update().select_related('product').get(pk=order_id, user=user)
    if order.status not in {'Pending', 'Accepted'}:
        raise ValueError(f'Order in "{order.status}" state cannot be cancelled.')

    order.status = 'Cancel'
    order.save(update_fields=['status', 'updated_at'])
    Product.objects.filter(pk=order.product_id).update(stock=F('stock') + order.quantity)
    invalidate_catalog_cache()
    return order
