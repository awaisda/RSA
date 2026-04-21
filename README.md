# RSA Retail Inventory & Sales Management System

A Production-ready, premium Django application for managing retail business inventory, staff roles, and sales transactions.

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
- Products: `/inventory/products/`
- Reports: `/reports/`
- User Management: `/accounts/users/` (Admin only)
