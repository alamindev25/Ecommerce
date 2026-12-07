from io import BytesIO
import shutil
import tempfile
from PIL import Image

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Banner, Cart, Coupon, Customer, OrderPlaced, Product, Review, Wishlist
from .services import StockError, cancel_order_for_user, place_order_for_user

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix='ponnoala_test_media_')


def _make_test_image(name='test.jpg') -> SimpleUploadedFile:
    buf = BytesIO()
    Image.new('RGB', (60, 60), color=(15, 81, 50)).save(buf, format='JPEG')
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type='image/jpeg')


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class EcommercePlatformTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.user = User.objects.create_user(username='alice', email='alice@example.com', password='StrongPass123!')
        self.other_user = User.objects.create_user(username='bob', email='bob@example.com', password='StrongPass123!')

        self.lehenga = Product.objects.create(
            title='Royal Bridal Lehenga',
            selling_price=4000,
            discounted_price=2500,
            description='Embroidered bridal lehenga.',
            brand='pakija',
            category='L',
            product_image=_make_test_image('lehenga.jpg'),
            stock=5,
            is_featured=True,
        )
        self.saree = Product.objects.create(
            title='Jamdani Saree',
            selling_price=2200,
            discounted_price=1800,
            description='Traditional handloom jamdani.',
            brand='ponnoala',
            category='S',
            product_image=_make_test_image('saree.jpg'),
            stock=10,
        )
        self.cheap_lehenga = Product.objects.create(
            title='Festive Light Lehenga',
            selling_price=1800,
            discounted_price=1400,
            description='Lightweight party lehenga.',
            brand='ponnoala',
            category='L',
            product_image=_make_test_image('lehenga_light.jpg'),
            stock=3,
        )
        self.customer = Customer.objects.create(
            user=self.user,
            name='Alice Rahman',
            phone='01700000000',
            division='Dhaka',
            district='Dhaka',
            thana='Dhanmondi',
            villorroad='Road 5, House 12',
            zipcode=1205,
            is_default=True,
        )

    def test_health_endpoint(self):
        resp = self.client.get(reverse('health'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'ok')

    def test_homepage_renders_lehengas_and_categories(self):
        resp = self.client.get(reverse('home'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Royal Bridal Lehenga')
        self.assertContains(resp, 'Jamdani Saree')

    def test_shop_search_and_legacy_lehenga_filters(self):
        resp = self.client.get(reverse('shop'), {'q': 'Jamdani'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Jamdani Saree')
        self.assertNotContains(resp, 'Royal Bridal Lehenga')

        resp_below = self.client.get(reverse('lehengaitem', args=['below']))
        self.assertContains(resp_below, 'Festive Light Lehenga')
        self.assertNotContains(resp_below, 'Royal Bridal Lehenga')

        resp_above = self.client.get(reverse('lehengaitem', args=['above']))
        self.assertContains(resp_above, 'Royal Bridal Lehenga')
        self.assertNotContains(resp_above, 'Festive Light Lehenga')

    def test_product_detail_404_for_missing_product(self):
        resp = self.client.get(reverse('product-detail', args=[999999]))
        self.assertEqual(resp.status_code, 404)

    def test_protected_routes_require_login(self):
        for route in ['profile', 'address', 'checkout', 'orders', 'wishlist']:
            resp = self.client.get(reverse(route))
            self.assertEqual(resp.status_code, 302)
            self.assertIn('/accounts/login/', resp['Location'])

    def test_guest_cart_add_update_and_merge_on_login(self):
        # Guest adds item to cart without logging in
        resp = self.client.post(reverse('add-to-cart'), {'prod_id': self.lehenga.id, 'quantity': 1})
        self.assertRedirects(resp, reverse('showcart'))

        cart_page = self.client.get(reverse('showcart'))
        self.assertEqual(cart_page.status_code, 200)
        self.assertContains(cart_page, self.lehenga.title)

        # Guest increments quantity via AJAX POST
        plus_resp = self.client.post(reverse('pluscart'), {'prod_id': self.lehenga.id})
        self.assertEqual(plus_resp.status_code, 200)
        self.assertEqual(plus_resp.json()['quantity'], 2)

        # Logging in automatically merges guest session cart into DB Cart
        logged_in = self.client.login(username='alice', password='StrongPass123!')
        self.assertTrue(logged_in)
        db_cart = Cart.objects.get(user=self.user, product=self.lehenga)
        self.assertEqual(db_cart.quantity, 2)
        self.assertNotIn('cart', self.client.session)

    def test_cart_add_plus_minus_remove_and_coupon(self):
        Coupon.objects.create(code='SAVE10', discount_percent=10, min_amount=1000, active=True)
        self.client.force_login(self.user)

        # Add item
        resp = self.client.post(reverse('add-to-cart'), {'prod_id': self.lehenga.id, 'quantity': 1})
        self.assertRedirects(resp, reverse('showcart'))
        self.assertEqual(Cart.objects.get(user=self.user, product=self.lehenga).quantity, 1)

        # Plus cart via AJAX POST
        plus_resp = self.client.post(reverse('pluscart'), {'prod_id': self.lehenga.id})
        self.assertEqual(plus_resp.status_code, 200)
        self.assertEqual(plus_resp.json()['quantity'], 2)
        self.assertEqual(plus_resp.json()['amount'], 5000.0)
        # Subtotal 5000 unlocks free shipping
        self.assertEqual(plus_resp.json()['shipping'], 0.0)

        # Apply coupon
        self.client.post(reverse('apply-coupon'), {'coupon_code': 'SAVE10'})
        cart_page = self.client.get(reverse('showcart'))
        self.assertEqual(cart_page.context['discount_amount'], 500.0)

        # Minus cart
        minus_resp = self.client.post(reverse('minuscart'), {'prod_id': self.lehenga.id})
        self.assertEqual(minus_resp.json()['quantity'], 1)

        # Remove cart
        rem_resp = self.client.post(reverse('removecart'), {'prod_id': self.lehenga.id})
        self.assertEqual(rem_resp.status_code, 200)
        self.assertEqual(Cart.objects.filter(user=self.user).count(), 0)

    def test_atomic_checkout_deducts_stock_and_cancel_restores_stock(self):
        Cart.objects.create(user=self.user, product=self.lehenga, quantity=2)
        order_number, orders = place_order_for_user(self.user, self.customer.id, payment_method='COD')

        self.assertTrue(order_number.startswith('PNL-'))
        self.assertEqual(len(orders), 1)
        self.lehenga.refresh_from_db()
        self.assertEqual(self.lehenga.stock, 3)
        self.assertEqual(Cart.objects.filter(user=self.user).count(), 0)

        # Cancel restores stock
        cancel_order_for_user(self.user, orders[0].id)
        self.lehenga.refresh_from_db()
        self.assertEqual(self.lehenga.stock, 5)
        orders[0].refresh_from_db()
        self.assertEqual(orders[0].status, 'Cancel')

    def test_checkout_rolls_back_on_insufficient_stock(self):
        Cart.objects.create(user=self.user, product=self.cheap_lehenga, quantity=99)
        with self.assertRaises(StockError):
            place_order_for_user(self.user, self.customer.id)

        self.cheap_lehenga.refresh_from_db()
        self.assertEqual(self.cheap_lehenga.stock, 3)
        self.assertEqual(OrderPlaced.objects.count(), 0)
        self.assertEqual(Cart.objects.filter(user=self.user).count(), 1)

    def test_wishlist_and_reviews(self):
        self.client.force_login(self.user)

        # Toggle wishlist on
        resp = self.client.post(
            reverse('toggle-wishlist'),
            {'prod_id': self.saree.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['added'])
        self.assertTrue(Wishlist.objects.filter(user=self.user, product=self.saree).exists())

        # Submit review
        rev_resp = self.client.post(
            reverse('product-detail', args=[self.saree.id]),
            {'rating': 5, 'comment': 'Beautiful Jamdani quality!'},
        )
        self.assertEqual(rev_resp.status_code, 302)
        self.assertEqual(Review.objects.filter(product=self.saree).count(), 1)

    def test_user_cannot_delete_other_users_address(self):
        self.client.force_login(self.other_user)
        self.client.post(reverse('delete-address', args=[self.customer.id]))
        self.assertTrue(Customer.objects.filter(pk=self.customer.id).exists())

    def test_admin_banners_render_and_invalidate_cache(self):
        # Prime cache with no banners (fallback static slides)
        resp_initial = self.client.get(reverse('home'))
        self.assertContains(resp_initial, 'Elevate Your Everyday Style')

        active_banner = Banner.objects.create(
            title='Eid Mega Sale',
            subtitle='Up to 50% off bridal wear',
            badge_text='EID SPECIAL',
            image=_make_test_image('eid_banner.jpg'),
            display_order=1,
            is_active=True,
        )
        Banner.objects.create(
            title='Hidden Draft Banner',
            image=_make_test_image('hidden_banner.jpg'),
            display_order=2,
            is_active=False,
        )

        resp_updated = self.client.get(reverse('home'))
        self.assertContains(resp_updated, 'Eid Mega Sale')
        self.assertContains(resp_updated, active_banner.image.url)
        self.assertNotContains(resp_updated, 'Hidden Draft Banner')
