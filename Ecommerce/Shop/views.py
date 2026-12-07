import logging
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.http import require_POST

from .forms import CustomerProfileForm, CustomerRegistrationForm, ReviewForm
from .models import CATEGORY_CHOICES, Cart, Coupon, Customer, OrderPlaced, Product, Review, Wishlist
from .services import (
    StockError,
    add_product_to_cart,
    add_product_to_session_cart,
    calculate_cart_summary,
    cancel_order_for_user,
    get_home_banners,
    get_home_catalog_sections,
    get_session_cart_items,
    place_order_for_user,
    remove_cart_item,
    remove_session_cart_item,
    update_cart_quantity,
    update_session_cart_quantity,
)
from .utils import rate_limit

logger = logging.getLogger(__name__)

CATEGORY_MAP = dict(CATEGORY_CHOICES)
CATEGORY_SLUG_MAP = {
    'lehenga': 'L',
    'saree': 'S',
    'gents-pant': 'GP',
    'borkha': 'BK',
    'baby-fashion': 'BF',
}


def _get_session_coupon(request) -> Coupon | None:
    code = request.session.get('coupon_code')
    if not code:
        return None
    coupon = Coupon.objects.filter(code__iexact=code, active=True).first()
    if not coupon:
        request.session.pop('coupon_code', None)
    return coupon


def health_check(request):
    """Lightweight health check endpoint for load balancers and container orchestrators."""
    db_ok = False
    cache_ok = False
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        db_ok = True
    except Exception as exc:
        logger.error('Healthcheck DB error: %s', exc)

    try:
        cache.set('healthcheck_ping', 'ok', timeout=10)
        cache_ok = cache.get('healthcheck_ping') == 'ok'
    except Exception as exc:
        logger.error('Healthcheck cache error: %s', exc)

    status_code = 200 if (db_ok and cache_ok) else 503
    return JsonResponse(
        {
            'status': 'ok' if status_code == 200 else 'degraded',
            'database': 'ok' if db_ok else 'error',
            'cache': 'ok' if cache_ok else 'error',
        },
        status=status_code,
    )


class ProductView(View):
    def get(self, request):
        sections = get_home_catalog_sections()
        banners = get_home_banners()
        wishlist_ids = set()
        if request.user.is_authenticated:
            wishlist_ids = set(
                Wishlist.objects.filter(user=request.user).values_list('product_id', flat=True)
            )
        context = {
            **sections,
            'banners': banners,
            'wishlist_ids': wishlist_ids,
        }
        return render(request, 'Shop/home.html', context)


class ShopCatalogView(View):
    """Unified, paginated product catalog with search, category, brand, price, and sort filters."""

    def get(self, request, cat_code=None, data=None):
        qs = Product.objects.filter(is_active=True).annotate(
            avg_rating=Avg('reviews__rating'),
            review_count=Count('reviews'),
        )

        # Category filter from URL path or query param
        category = cat_code or request.GET.get('category', '').strip()
        if category in CATEGORY_SLUG_MAP:
            category = CATEGORY_SLUG_MAP[category]
        if category in CATEGORY_MAP:
            qs = qs.filter(category=category)
        else:
            category = ''

        # Search query
        query = request.GET.get('q', '').strip()
        if query:
            qs = qs.filter(
                Q(title__icontains=query)
                | Q(brand__icontains=query)
                | Q(description__icontains=query)
            )

        # Brand filter (also supports legacy /lehenga/<brand|below|above>)
        brand = request.GET.get('brand', '').strip()
        if data in {'below', 'above'}:
            if data == 'below':
                qs = qs.filter(discounted_price__lt=2000)
            else:
                qs = qs.filter(discounted_price__gte=2000)
        elif data:
            brand = data

        if brand:
            qs = qs.filter(brand__iexact=brand)

        # Numeric price bounds
        min_price = request.GET.get('min_price', '').strip()
        max_price = request.GET.get('max_price', '').strip()
        if min_price.isdigit():
            qs = qs.filter(discounted_price__gte=float(min_price))
        if max_price.isdigit():
            qs = qs.filter(discounted_price__lte=float(max_price))

        # Sorting
        sort = request.GET.get('sort', 'newest').strip()
        if sort == 'price_asc':
            qs = qs.order_by('discounted_price', '-id')
        elif sort == 'price_desc':
            qs = qs.order_by('-discounted_price', '-id')
        elif sort == 'rating':
            qs = qs.order_by('-avg_rating', '-review_count', '-id')
        else:
            sort = 'newest'
            qs = qs.order_by('-is_featured', '-id')

        # Distinct brands for sidebar filter
        brand_qs = Product.objects.filter(is_active=True)
        if category:
            brand_qs = brand_qs.filter(category=category)
        brands = list(brand_qs.values_list('brand', flat=True).distinct().order_by('brand'))

        paginator = Paginator(qs, 12)
        page_obj = paginator.get_page(request.GET.get('page'))

        wishlist_ids = set()
        if request.user.is_authenticated:
            wishlist_ids = set(
                Wishlist.objects.filter(user=request.user).values_list('product_id', flat=True)
            )

        return render(
            request,
            'Shop/shop.html',
            {
                'page_obj': page_obj,
                'products': page_obj.object_list,
                'categories': CATEGORY_CHOICES,
                'active_category': category,
                'active_category_name': CATEGORY_MAP.get(category, 'All Products'),
                'brands': brands,
                'active_brand': brand,
                'query': query,
                'min_price': min_price,
                'max_price': max_price,
                'sort': sort,
                'legacy_filter': data or '',
                'wishlist_ids': wishlist_ids,
                'total_results': paginator.count,
            },
        )


def lehenga(request, data=None):
    return ShopCatalogView.as_view()(request, cat_code='L', data=data)


class ProductDetail(View):
    def get(self, request, pk):
        product = get_object_or_404(Product, pk=pk, is_active=True)
        reviews = list(product.reviews.select_related('user').all())
        avg_rating = round(sum(r.rating for r in reviews) / len(reviews), 1) if reviews else 0

        in_cart = False
        in_wishlist = False
        user_review = None
        if request.user.is_authenticated:
            in_cart = Cart.objects.filter(user=request.user, product=product).exists()
            in_wishlist = Wishlist.objects.filter(user=request.user, product=product).exists()
            user_review = next((r for r in reviews if r.user_id == request.user.id), None)

        related_products = list(
            Product.objects.filter(category=product.category, is_active=True)
            .exclude(pk=product.pk)
            .annotate(avg_rating=Avg('reviews__rating'), review_count=Count('reviews'))[:4]
        )

        return render(
            request,
            'Shop/productdetail.html',
            {
                'product': product,
                'reviews': reviews,
                'avg_rating': avg_rating,
                'review_count': len(reviews),
                'in_cart': in_cart,
                'in_wishlist': in_wishlist,
                'user_review': user_review,
                'review_form': ReviewForm(instance=user_review),
                'related_products': related_products,
            },
        )

    @method_decorator(login_required)
    @method_decorator(rate_limit('review', limit=15, window=60))
    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk, is_active=True)
        existing = Review.objects.filter(user=request.user, product=product).first()
        form = ReviewForm(request.POST, instance=existing)
        if form.is_valid():
            review = form.save(commit=False)
            review.user = request.user
            review.product = product
            review.save()
            messages.success(request, 'Thank you! Your review has been saved.')
        else:
            messages.error(request, 'Please provide a valid rating and comment.')
        return redirect('product-detail', pk=product.pk)


@rate_limit('cart_add', limit=60, window=60)
def add_to_cart(request):
    product_id = request.POST.get('prod_id') or request.GET.get('prod_id')
    qty_raw = request.POST.get('quantity') or request.GET.get('quantity') or '1'
    buy_now = (request.POST.get('buy_now') or request.GET.get('buy_now')) == '1'

    if not product_id or not str(product_id).isdigit():
        return redirect('shop')

    try:
        quantity = max(1, int(qty_raw))
    except ValueError:
        quantity = 1

    try:
        if request.user.is_authenticated:
            add_product_to_cart(request.user, int(product_id), quantity=quantity)
        else:
            add_product_to_session_cart(request.session, int(product_id), quantity=quantity)
        if not buy_now:
            messages.success(request, 'Product added to your cart.')
    except Product.DoesNotExist:
        messages.error(request, 'Product not found or unavailable.')
        return redirect('shop')
    except StockError as exc:
        messages.warning(request, str(exc))

    return redirect('checkout' if buy_now else 'showcart')


def show_cart(request):
    if request.user.is_authenticated:
        cart_items = list(Cart.objects.filter(user=request.user).select_related('product').order_by('-updated_at'))
    else:
        cart_items = get_session_cart_items(request.session)

    coupon = _get_session_coupon(request)
    summary = calculate_cart_summary(cart_items, coupon=coupon)
    if coupon and not summary['applied_coupon']:
        request.session.pop('coupon_code', None)

    return render(
        request,
        'Shop/addtocart.html',
        {
            'carts': cart_items,
            **summary,
        },
    )


@require_POST
@rate_limit('cart_mutate', limit=120, window=60)
def plus_cart(request):
    prod_id = request.POST.get('prod_id')
    coupon = _get_session_coupon(request)
    try:
        if request.user.is_authenticated:
            summary = update_cart_quantity(request.user, int(prod_id), delta=1, coupon=coupon)
        else:
            summary = update_session_cart_quantity(request.session, int(prod_id), delta=1, coupon=coupon)
        return JsonResponse(
            {
                'quantity': summary['quantity'],
                'item_total': summary['item_total'],
                'amount': summary['amount'],
                'discount_amount': summary['discount_amount'],
                'shipping': summary['shipping'],
                'totalamount': summary['totalamount'],
                'total_items': summary['total_items'],
            }
        )
    except StockError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except (Cart.DoesNotExist, Product.DoesNotExist, TypeError, ValueError):
        return JsonResponse({'error': 'Cart item not found.'}, status=404)


@require_POST
@rate_limit('cart_mutate', limit=120, window=60)
def minus_cart(request):
    prod_id = request.POST.get('prod_id')
    coupon = _get_session_coupon(request)
    try:
        if request.user.is_authenticated:
            summary = update_cart_quantity(request.user, int(prod_id), delta=-1, coupon=coupon)
        else:
            summary = update_session_cart_quantity(request.session, int(prod_id), delta=-1, coupon=coupon)
        return JsonResponse(
            {
                'quantity': summary['quantity'],
                'item_total': summary['item_total'],
                'amount': summary['amount'],
                'discount_amount': summary['discount_amount'],
                'shipping': summary['shipping'],
                'totalamount': summary['totalamount'],
                'total_items': summary['total_items'],
            }
        )
    except (Cart.DoesNotExist, Product.DoesNotExist, TypeError, ValueError):
        return JsonResponse({'error': 'Cart item not found.'}, status=404)


@require_POST
@rate_limit('cart_mutate', limit=120, window=60)
def remove_cart(request):
    prod_id = request.POST.get('prod_id')
    coupon = _get_session_coupon(request)
    try:
        if request.user.is_authenticated:
            summary = remove_cart_item(request.user, int(prod_id), coupon=coupon)
        else:
            summary = remove_session_cart_item(request.session, int(prod_id), coupon=coupon)
        return JsonResponse(
            {
                'amount': summary['amount'],
                'discount_amount': summary['discount_amount'],
                'shipping': summary['shipping'],
                'totalamount': summary['totalamount'],
                'total_items': summary['total_items'],
            }
        )
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Invalid product ID.'}, status=400)


@require_POST
def apply_coupon(request):
    code = request.POST.get('coupon_code', '').strip()
    if not code:
        request.session.pop('coupon_code', None)
        messages.info(request, 'Coupon removed.')
        return redirect('showcart')

    if request.user.is_authenticated:
        cart_items = list(Cart.objects.filter(user=request.user).select_related('product'))
    else:
        cart_items = get_session_cart_items(request.session)

    subtotal = sum(item.quantity * item.product.discounted_price for item in cart_items)
    coupon = Coupon.objects.filter(code__iexact=code).first()

    if coupon and coupon.is_valid_for(subtotal):
        request.session['coupon_code'] = coupon.code
        messages.success(request, f'Coupon "{coupon.code}" applied ({coupon.discount_percent}% off)!')
    elif coupon:
        messages.warning(request, f'Coupon "{coupon.code}" requires a minimum order of Tk. {coupon.min_amount:.0f}.')
    else:
        messages.error(request, 'Invalid or expired coupon code.')
    return redirect('showcart')


class CheckoutView(LoginRequiredMixin, View):
    def get(self, request):
        cart_items = list(Cart.objects.filter(user=request.user).select_related('product'))
        if not cart_items:
            messages.info(request, 'Add some products to your cart before checking out.')
            return redirect('shop')

        addresses = list(Customer.objects.filter(user=request.user).order_by('-is_default', '-id'))
        coupon = _get_session_coupon(request)
        summary = calculate_cart_summary(cart_items, coupon=coupon)

        return render(
            request,
            'Shop/checkout.html',
            {
                'addresses': addresses,
                'cart_items': cart_items,
                'address_form': CustomerProfileForm(),
                **summary,
            },
        )

    @method_decorator(rate_limit('checkout', limit=15, window=60))
    def post(self, request):
        action = request.POST.get('action', 'place_order')

        if action == 'add_address':
            form = CustomerProfileForm(request.POST)
            if form.is_valid():
                addr = form.save(commit=False)
                addr.user = request.user
                if addr.is_default:
                    Customer.objects.filter(user=request.user).update(is_default=False)
                addr.save()
                messages.success(request, 'Shipping address added.')
            else:
                messages.error(request, 'Please check the address fields and try again.')
            return redirect('checkout')

        cust_id = request.POST.get('custid')
        payment_method = request.POST.get('payment_method', 'COD')
        transaction_id = request.POST.get('transaction_id', '').strip()

        if not cust_id:
            messages.error(request, 'Please select or add a delivery address.')
            return redirect('checkout')

        if payment_method in {'Bkash', 'Nagad', 'Card'} and not transaction_id:
            messages.error(request, f'Please enter the Transaction ID for {payment_method} payment.')
            return redirect('checkout')

        coupon = _get_session_coupon(request)
        try:
            order_number, _ = place_order_for_user(
                user=request.user,
                customer_id=int(cust_id),
                payment_method=payment_method,
                transaction_id=transaction_id,
                coupon=coupon,
            )
            request.session.pop('coupon_code', None)
            messages.success(request, f'Order {order_number} placed successfully!')
            return redirect('orders')
        except Customer.DoesNotExist:
            messages.error(request, 'Selected delivery address was not found.')
        except (StockError, ValueError) as exc:
            messages.error(request, str(exc))
        return redirect('checkout')


class OrdersView(LoginRequiredMixin, View):
    def get(self, request):
        orders = list(
            OrderPlaced.objects.filter(user=request.user)
            .select_related('product', 'customer')
            .order_by('-ordered_date')
        )
        return render(request, 'Shop/orders.html', {'orders': orders})


@login_required
@require_POST
def cancel_order(request, pk):
    try:
        order = cancel_order_for_user(request.user, pk)
        messages.success(request, f'Order {order.order_number or order.id} has been cancelled and stock restored.')
    except OrderPlaced.DoesNotExist:
        messages.error(request, 'Order not found.')
    except ValueError as exc:
        messages.warning(request, str(exc))
    return redirect('orders')


class WishlistView(LoginRequiredMixin, View):
    def get(self, request):
        items = list(
            Wishlist.objects.filter(user=request.user)
            .select_related('product')
            .order_by('-created_at')
        )
        return render(request, 'Shop/wishlist.html', {'wishlist_items': items})


@login_required
@require_POST
@rate_limit('wishlist', limit=60, window=60)
def toggle_wishlist(request):
    prod_id = request.POST.get('prod_id')
    product = get_object_or_404(Product, pk=prod_id, is_active=True)
    existing = Wishlist.objects.filter(user=request.user, product=product)
    if existing.exists():
        existing.delete()
        added = False
    else:
        Wishlist.objects.create(user=request.user, product=product)
        added = True

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        count = Wishlist.objects.filter(user=request.user).count()
        return JsonResponse({'added': added, 'wishlist_count': count})

    messages.info(request, 'Added to wishlist.' if added else 'Removed from wishlist.')
    return redirect(request.POST.get('next') or request.META.get('HTTP_REFERER') or 'wishlist')


class CustomerRegistrationView(View):
    def get(self, request):
        if request.user.is_authenticated:
            return redirect('profile')
        return render(request, 'Shop/customerregistration.html', {'form': CustomerRegistrationForm()})

    @method_decorator(rate_limit('register', limit=10, window=60))
    def post(self, request):
        form = CustomerRegistrationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Account created successfully! You can now log in.')
            return redirect('login')
        return render(request, 'Shop/customerregistration.html', {'form': form})


class CustomerProfileView(LoginRequiredMixin, View):
    def get(self, request):
        form = CustomerProfileForm()
        return render(request, 'Shop/profile.html', {'form': form, 'active': 'btn-primary'})

    def post(self, request):
        form = CustomerProfileForm(request.POST)
        if form.is_valid():
            customer = form.save(commit=False)
            customer.user = request.user
            if customer.is_default:
                Customer.objects.filter(user=request.user).update(is_default=False)
            customer.save()
            messages.success(request, 'Address saved to your profile successfully!')
            return redirect('address')
        return render(request, 'Shop/profile.html', {'form': form, 'active': 'btn-primary'})


@login_required
def address(request):
    addresses = list(Customer.objects.filter(user=request.user).order_by('-is_default', '-id'))
    return render(request, 'Shop/address.html', {'add': addresses, 'active': 'btn-primary'})


@login_required
@require_POST
def delete_address(request, pk):
    Customer.objects.filter(pk=pk, user=request.user).delete()
    messages.info(request, 'Address deleted.')
    return redirect('address')


@login_required
@require_POST
def set_default_address(request, pk):
    addr = get_object_or_404(Customer, pk=pk, user=request.user)
    Customer.objects.filter(user=request.user).update(is_default=False)
    addr.is_default = True
    addr.save(update_fields=['is_default'])
    messages.success(request, 'Default delivery address updated.')
    return redirect('address')
