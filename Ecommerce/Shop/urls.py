from django.contrib.auth import views as auth_views
from django.urls import path

from Shop import views
from .forms import LoginForm, MyPasswordChangeForm, MyPasswordReset, MySetPasswordForm

urlpatterns = [
    path('health/', views.health_check, name='health'),
    path('', views.ProductView.as_view(), name='home'),
    path('shop/', views.ShopCatalogView.as_view(), name='shop'),
    path('category/<str:cat_code>/', views.ShopCatalogView.as_view(), name='category'),
    path('product-detail/<int:pk>/', views.ProductDetail.as_view(), name='product-detail'),
    path('lehenga/', views.lehenga, name='lehenga'),
    path('lehenga/<slug:data>/', views.lehenga, name='lehengaitem'),

    # Cart & Checkout
    path('add-to-cart/', views.add_to_cart, name='add-to-cart'),
    path('cart/', views.show_cart, name='showcart'),
    path('pluscart/', views.plus_cart, name='pluscart'),
    path('minuscart/', views.minus_cart, name='minuscart'),
    path('removecart/', views.remove_cart, name='removecart'),
    path('apply-coupon/', views.apply_coupon, name='apply-coupon'),
    path('checkout/', views.CheckoutView.as_view(), name='checkout'),

    # Orders & Wishlist
    path('orders/', views.OrdersView.as_view(), name='orders'),
    path('orders/<int:pk>/cancel/', views.cancel_order, name='cancel-order'),
    path('wishlist/', views.WishlistView.as_view(), name='wishlist'),
    path('wishlist/toggle/', views.toggle_wishlist, name='toggle-wishlist'),

    # Profile & Addresses
    path('profile/', views.CustomerProfileView.as_view(), name='profile'),
    path('address/', views.address, name='address'),
    path('address/<int:pk>/delete/', views.delete_address, name='delete-address'),
    path('address/<int:pk>/default/', views.set_default_address, name='set-default-address'),

    # Authentication
    path('registration/', views.CustomerRegistrationView.as_view(), name='customerregistration'),
    path(
        'accounts/login/',
        auth_views.LoginView.as_view(
            template_name='Shop/login.html',
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name='login',
    ),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    path(
        'passwordchange/',
        auth_views.PasswordChangeView.as_view(
            template_name='Shop/passwordchange.html',
            form_class=MyPasswordChangeForm,
            success_url='/passwordchangedone/',
        ),
        name='passwordchange',
    ),
    path(
        'passwordchangedone/',
        auth_views.PasswordChangeDoneView.as_view(template_name='Shop/passwordchangedone.html'),
        name='passwordchangedone',
    ),
    path(
        'password_reset/',
        auth_views.PasswordResetView.as_view(
            template_name='Shop/password_reset.html',
            form_class=MyPasswordReset,
        ),
        name='password_reset',
    ),
    path(
        'password_reset/done/',
        auth_views.PasswordResetDoneView.as_view(template_name='Shop/password_reset_done.html'),
        name='password_reset_done',
    ),
    path(
        'password_reset_confirm/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='Shop/password_reset_confirm.html',
            form_class=MySetPasswordForm,
        ),
        name='password_reset_confirm',
    ),
    path(
        'password_reset_complete/',
        auth_views.PasswordResetCompleteView.as_view(template_name='Shop/password_reset_complete.html'),
        name='password_reset_complete',
    ),
]
