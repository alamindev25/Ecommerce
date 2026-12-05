# Ponnoala E-Commerce Platform — Production & Scaling Guide

## Key High-Concurrency Improvements
1. **Database & Connection Pooling**:
   - Supports **PostgreSQL 16** in production with `CONN_MAX_AGE=600` and `CONN_HEALTH_CHECKS=True`.
   - Local SQLite automatically enables **WAL mode** (`journal_mode=WAL`, `busy_timeout=5000`) to prevent write-lock bottlenecks.
   - Composite database indexes on `Product(category, is_active)`, `Product(brand, is_active)`, `Customer(user, -is_default)`, and `OrderPlaced(user, -ordered_date)`.
2. **Caching & Query Optimization**:
   - **Redis** cache (`django-redis`) with connection pooling (`max_connections=100`) and `cached_db` sessions in production (automatic `LocMemCache` fallback locally).
   - Homepage catalog sections are cached and auto-invalidated via Django signals on product/review updates.
   - `select_related`, database aggregation (`Avg`, `Count`, `Sum`), and `Paginator` (12 items/page) prevent N+1 queries and unbounded payload sizes.
3. **Atomic Inventory & Order Safety**:
   - `place_order_for_user` runs inside `@transaction.atomic` and acquires `select_for_update()` row locks ordered by `product_id`, preventing overselling and database deadlocks during flash sales or concurrent checkouts.
   - Order cancellation atomically restores product stock.
4. **Security & Traffic Protection**:
   - Secrets (`DJANGO_SECRET_KEY`, SMTP credentials, DB passwords) loaded via `.env` / environment variables.
   - All state-changing endpoints (`pluscart`, `minuscart`, `removecart`, `toggle-wishlist`, `cancel-order`, `delete-address`) require `POST` + CSRF token and `@login_required`.
   - Cache-backed rate limiting on auth, review, cart, and checkout endpoints, plus Nginx rate-limiting & gzip compression.
   - Load balancer health check endpoint at `/health/`.

## Local Development Run
```powershell
cd "c:\office work\Ecommerce\Ecommerce"
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver
```

## Production Run (Docker + Gunicorn + Nginx + PostgreSQL + Redis)
1. Copy `.env.example` to `.env` and fill in strong secrets:
   ```bash
   cp .env.example .env
   ```
2. Launch all services:
   ```bash
   docker compose up -d --build
   ```
3. Create an admin superuser:
   ```bash
   docker compose exec web python manage.py createsuperuser
   ```
