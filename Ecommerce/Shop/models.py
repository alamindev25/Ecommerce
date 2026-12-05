from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

DIVISION_CHOICES = (
    ('Dhaka', 'Dhaka'),
    ('Rangpur', 'Rangpur'),
    ('Rajshahi', 'Rajshahi'),
    ('Khulna', 'Khulna'),
    ('Barishal', 'Barishal'),
    ('Chattogram', 'Chattogram'),
    ('Mymensingh', 'Mymensingh'),
    ('Sylhet', 'Sylhet'),
)

CATEGORY_CHOICES = (
    ('L', 'Lehenga'),
    ('S', 'Saree'),
    ('GP', 'Gents Pant'),
    ('BK', 'Borkha'),
    ('BF', 'Baby Fashion'),
)

STATUS_CHOICE = (
    ('Pending', 'Pending'),
    ('Accepted', 'Accepted'),
    ('Packed', 'Packed'),
    ('On the Way', 'On the Way'),
    ('Delivered', 'Delivered'),
    ('Cancel', 'Cancel'),
)

PAYMENT_METHOD_CHOICES = (
    ('COD', 'Cash on Delivery'),
    ('Bkash', 'bKash'),
    ('Nagad', 'Nagad'),
    ('Card', 'Debit / Credit Card'),
)

PAYMENT_STATUS_CHOICES = (
    ('Pending', 'Pending'),
    ('Paid', 'Paid'),
    ('Failed', 'Failed'),
)


class Customer(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='addresses')
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=20, blank=True, default='')
    division = models.CharField(choices=DIVISION_CHOICES, max_length=50)
    district = models.CharField(max_length=200)
    thana = models.CharField(max_length=50)
    villorroad = models.CharField(max_length=150)
    zipcode = models.IntegerField()
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [
            models.Index(fields=['user', '-is_default']),
        ]

    def __str__(self):
        return f"{self.name} ({self.district})"


class Product(models.Model):
    title = models.CharField(max_length=100, db_index=True)
    selling_price = models.FloatField()
    discounted_price = models.FloatField(db_index=True)
    description = models.TextField()
    brand = models.CharField(max_length=100, db_index=True)
    category = models.CharField(choices=CATEGORY_CHOICES, max_length=2, db_index=True)
    product_image = models.ImageField(upload_to='productimg')
    stock = models.PositiveIntegerField(default=25)
    is_active = models.BooleanField(default=True, db_index=True)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=['category', 'is_active']),
            models.Index(fields=['brand', 'is_active']),
        ]
        ordering = ['-id']

    @property
    def discount_percent(self) -> int:
        if self.selling_price > 0 and self.discounted_price < self.selling_price:
            return round(((self.selling_price - self.discounted_price) / self.selling_price) * 100)
        return 0

    @property
    def in_stock(self) -> bool:
        return self.is_active and self.stock > 0

    def __str__(self):
        return self.title


class Cart(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='cart_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='unique_user_product_cart'),
        ]

    @property
    def total_cost(self) -> float:
        return round(self.quantity * self.product.discounted_price, 2)

    def __str__(self):
        return f"{self.user.username} - {self.product.title} ({self.quantity})"


class Wishlist(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='wishlist_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='wishlisted_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='unique_user_product_wishlist'),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} -> {self.product.title}"


class Review(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'product'], name='unique_user_product_review'),
        ]
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.product.title} - {self.rating}★ by {self.user.username}"


class Coupon(models.Model):
    code = models.CharField(max_length=30, unique=True)
    discount_percent = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(90)])
    min_amount = models.FloatField(default=0.0)
    active = models.BooleanField(default=True)
    valid_until = models.DateTimeField(null=True, blank=True)

    def is_valid_for(self, amount: float) -> bool:
        if not self.active:
            return False
        if self.valid_until and timezone.now() > self.valid_until:
            return False
        return amount >= self.min_amount

    def __str__(self):
        return f"{self.code} ({self.discount_percent}% off)"


class OrderPlaced(models.Model):
    order_number = models.CharField(max_length=32, db_index=True, default='')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='orders')
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.FloatField(default=0.0)
    shipping_charge = models.FloatField(default=70.0)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='COD')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='Pending')
    transaction_id = models.CharField(max_length=100, blank=True, default='')
    ordered_date = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status = models.CharField(max_length=50, choices=STATUS_CHOICE, default='Pending')

    class Meta:
        indexes = [
            models.Index(fields=['user', '-ordered_date']),
            models.Index(fields=['status', '-ordered_date']),
        ]
        ordering = ['-ordered_date']

    @property
    def total_cost(self) -> float:
        price = self.unit_price if self.unit_price > 0 else self.product.discounted_price
        return round(self.quantity * price, 2)

    def __str__(self):
        return f"Order {self.order_number or self.id} ({self.status})"


class Banner(models.Model):
    title = models.CharField(
        max_length=150,
        blank=True,
        default='',
        help_text='Optional headline shown over the banner image (leave blank for graphic-only banners).',
    )
    subtitle = models.CharField(max_length=255, blank=True, default='')
    badge_text = models.CharField(max_length=50, blank=True, default='')
    button_text = models.CharField(max_length=50, blank=True, default='Shop Collection')
    link_url = models.CharField(
        max_length=255,
        blank=True,
        default='/shop/',
        help_text='Destination URL when clicked (e.g. /shop/ or /category/L/).',
    )
    image = models.ImageField(upload_to='banners')
    display_order = models.PositiveIntegerField(default=0, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['display_order', '-id']
        indexes = [
            models.Index(fields=['is_active', 'display_order']),
        ]

    def __str__(self):
        return self.title or f"Banner #{self.id}"
