# RSA Retail Inventory & Sales Management System

A Production-ready, premium Django application for managing retail business inventory, staff roles, and sales transactions.

**V2 Upgrade Highlights** (admin-controlled multi-manager retail system):

- **Robust RBAC**: Admin + Sales Manager roles enforced on every page *and* REST API endpoint — backend checks, not just UI hiding.
- **Protected Primary Admin**: The first admin account can never be deleted, deactivated, or demoted.
- **Manager Account Management**: Create/edit/activate/deactivate managers with a permanent UUID **Account ID**, permission checkboxes and numeric limits.
- **Per-Manager Permissions**: price-override rights, max price-reduction %, % discount rights + max %, fixed discount rights + max amount, and "ask approval on limit exceed".
- **Discount Approval Workflow**: Over-limit sales become `pending`, stock is untouched; admins approve/reject (who/when recorded, audited, email notifications).
- **Server-side Sale Engine** (`sales/services.py`): all prices, discounts, subtotals and totals recalculated with `Decimal` from database values — client numbers never trusted. Completed sales deduct stock with row-locking (`select_for_update`); failed sales roll back completely.
- **Unique Invoice Numbers**: `INV-YYYYMMDD-####` for every sale, back-filled onto historical rows.
- **Customer Module + Professional Invoices**: customer records selectable in POS; printable receipt + WeasyPrint PDF invoice.
- **Gmail Password Reset**: `/login/reset/` flow via Django's secure tokens plus an admin "send reset email" action.
- **Role-scoped Reports**: managers see only their own sales everywhere — sales list, reports, analytics, dashboard — including the API.
- **Audit Logging**: account changes, approvals, permissions, resets and refunds recorded in `AuditLog`.

## Features

- **Role-Based Access Control**: Separate permissions for Administrators and Sales Managers.
- **Inventory Management**: Full CRUD for Categories and Products with auto-generating SKUs.
- **Stock Movement Audit**: Real-time stock adjustments (Restock, Damage, Returns) with a full history log.
- **Smart Low Stock Alerts**: Automatic detection and dashboard notifications for items below threshold.
- **Interactive Point of Sale (POS)**: Dynamic sales recording with multiple line items and real-time total calculations.
- **Reporting Suite**:
  - Filterable Sales, Inventory, and Stock Movement reports.
  - **Excel Export**: High-quality Excel files with `openpyxl`.
  - **PDF Export**: Professional PDF reports with `WeasyPrint`.
- **Premium UI**: Modern dark-sidebar dashboard using Bootstrap 5 and custom styling.

## Tech Stack

- **Backend**: Django 5.0+, Python 3.13.5
- **Frontend**: Bootstrap 5, Bootstrap Icons, Vanilla JavaScript
- **Reporting**: openpyxl (Excel), WeasyPrint (PDF)
- **Database**: SQLite (Development) / MySQL (Production Ready)

## Quick Start Setup

1. **Clone the repository** (if applicable).
2. **Create and Activate Virtual Environment**:
   ```powershell
   python -m venv venv
   .\venv\Scripts\activate
   ```
3. **Install Dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
   *Note: For PDF Export on Windows, you must have the GTK+ libraries installed for WeasyPrint.*

4. **Setup Environment**:
   - Copy `.env.example` to `.env`.
   - Update settings if using MySQL.

5. **Run Migrations & Seed Data**:
   ```powershell
   python manage.py migrate
   python manage.py seed_data
   ```

6. **Start Development Server**:
   ```powershell
   python manage.py runserver
   ```

## Default Credentials

- **Admin Account**:
  - Username: `admin`
  - Password: `admin123`
- **Sales Manager Account**:
  - Username: `manager`
  - Password: `manager123`

## URL Path Overview

- Dashboard: `/dashboard/`
- Sales: `/sales/`
- New Sale (POS): `/sales/new/`
- Sales Approval Queue: `/sales/approvals/` (Admin only)
- Customers: `/sales/customers/`
- Invoice PDF: `/sales/<id>/invoice-pdf/`
- Products: `/inventory/products/`
- Reports: `/reports/`
- Analytics: `/analytics/`
- User Management: `/accounts/users/` (Admin only)
- Password Reset: `/login/reset/`

## Deployment Notes

- **PDF invoices (WeasyPrint)** need native GTK+ 3 libraries.
  - Windows: install the "GTK3 runtime" installer from tscherfer/gtk-win builds, then log off/on.
  - Linux: `apt-get install libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf2.0-0 libffi-dev`.
  Until the libraries are available, the invoice PDF endpoint returns a friendly 503 telling users to use the printable receipt (`/sales/<id>/receipt/`) and print → Save as PDF from the browser.
- **Gmail SMTP**: put your Gmail address + 16-character **App Password** in `.env` (`EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`). Never commit `.env`.
- Change the seeded admin/manager passwords before real use.
