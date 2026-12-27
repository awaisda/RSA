"""
Centralised sales business logic.

Every entry point — web POS, REST API, admin actions — MUST funnel through
`create_sale`, `approve_sale`, `reject_sale` and `refund_sale` so that the
permission checks, backend recalculation, stock locking and audit logging
can never be bypassed via a different request path.

All monetary maths use Decimal. Client-submitted prices/discounts/totals are
never trusted; every value is recomputed and validated here.
"""
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.utils import timezone
from django.core.mail import send_mail
from django.conf import settings

from accounts.models import is_admin, log_action
from inventory.models import Product, StockAdjustment
from .models import SaleTransaction, SaleItem, Customer

TWO = Decimal('0.01')


def _quant(value):
    return Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)


class SaleValidationError(Exception):
    """Raised when a proposed sale is not allowed (hard rejection)."""


def admin_recipient_emails():
    from django.contrib.auth.models import get_user_model
    User = get_user_model()
    configured = getattr(settings, 'SALES_APPROVAL_NOTIFY_EMAILS', None)
    if configured:
        return list(configured)
    return [
        u.email for u in User.objects.select_related('profile')
        .filter(is_active=True).exclude(email='')
        if is_admin(u)
    ]


def _notify_admins(subject, body):
    """Best-effort email to all admins. Never breaks the flow."""
    if not getattr(settings, 'SALES_APPROVAL_NOTIFICATIONS', True):
        return
    try:
        recipients = admin_recipient_emails()
        if recipients:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL,
                      recipients, fail_silently=True)
    except Exception:
        pass


def _manager_limits(profile):
    return {
        'can_edit_price': profile.can_edit_price,
        'max_price_reduction_pct': Decimal(profile.max_price_reduction_pct),
        'can_discount_percentage': profile.can_discount_percentage,
        'can_discount_fixed': profile.can_discount_fixed,
        'max_discount_pct': Decimal(profile.max_discount_pct),
        'max_discount_amount': Decimal(profile.max_discount_amount),
        'approval_required_on_limit': profile.approval_required_on_limit,
    }


def build_sale_plan(user, items_data, txn_discount, notes='', customer=None,
                    transaction_date=None):
    """
    Validate a proposed sale and compute EVERYTHING server-side.

    items_data: list of dicts:
        {'product_id', 'quantity', 'price': optional override,
         'discount_type': 'none'|'percentage'|'amount', 'discount_value': x}

    Returns dict:
        line_items, subtotal, item_discount_total, txn_discount_amount,
        total_discount, final_payable, violations (list), status_hint
    Raises SaleValidationError on hard rejections.
    """
    if not getattr(user, 'is_authenticated', False):
        raise SaleValidationError('Authentication required.')

    admin = is_admin(user)
    profile = getattr(user, 'profile', None)
    if not profile:
        raise SaleValidationError('User profile missing.')
    limits = _manager_limits(profile)

    if not items_data:
        raise SaleValidationError('No items in sale.')

    date_ref = transaction_date or timezone.now().date()
    txn_discount_dec = _quant(txn_discount if txn_discount not in (None, '') else 0)
    if txn_discount_dec < 0:
        raise SaleValidationError('Discount cannot be negative.')

    line_items = []
    subtotal = Decimal('0.00')
    item_discount_total = Decimal('0.00')
    violations = []

    for entry in items_data:
        try:
            product = Product.objects.get(pk=int(entry.get('product_id')))
        except (TypeError, ValueError, Product.DoesNotExist):
            raise SaleValidationError('Unknown product in sale items.')

        if not product.is_active:
            raise SaleValidationError(f'"{product.name}" is inactive and cannot be sold.')

        try:
            quantity = int(entry.get('quantity'))
        except (TypeError, ValueError):
            raise SaleValidationError(f'Invalid quantity for {product.name}.')
        if quantity < 1:
            raise SaleValidationError(f'Quantity for {product.name} must be at least 1.')

        # ── Selling price: never trusted from the client blindly ────────────
        standard_price = _quant(product.unit_price)
        price_override = entry.get('price')
        selling_price = standard_price
        if price_override not in (None, ''):
            override_dec = _quant(price_override)
            if not admin:
                if override_dec != standard_price:
                    if not limits['can_edit_price']:
                        raise SaleValidationError(
                            f'You are not authorised to change selling prices ({product.name}).')
                    if override_dec > standard_price:
                        raise SaleValidationError(
                            f'Selling price cannot exceed standard price ({product.name}).')
                    if standard_price > 0:
                        reduction_pct = (standard_price - override_dec) / standard_price * 100
                        if reduction_pct > limits['max_price_reduction_pct']:
                            violations.append(
                                f'Price reduction for {product.name} ({reduction_pct.quantize(Decimal("0.01"))}%) '
                                f'exceeds allowed {limits["max_price_reduction_pct"]}%.')
            selling_price = override_dec

        gross = _quant(selling_price * quantity)

        # ── Item discount ────────────────────────────────────────────────────
        d_type = (entry.get('discount_type') or 'none').lower()
        d_value = entry.get('discount_value')
        d_value_dec = _quant(d_value if d_value not in (None, '') else 0)
        line_discount = Decimal('0.00')
        if d_type == 'percentage':
            if not admin and not limits['can_discount_percentage']:
                raise SaleValidationError('You are not authorised to apply percentage discounts.')
            if d_value_dec < 0 or d_value_dec > 100:
                raise SaleValidationError(f'Percentage discount for {product.name} must be 0–100%.')
            if not admin and d_value_dec > limits['max_discount_pct']:
                violations.append(
                    f'Percentage discount for {product.name} ({d_value_dec}%) exceeds '
                    f'allowed {limits["max_discount_pct"]}%.')
            line_discount = _quant(gross * d_value_dec / 100)
        elif d_type == 'amount':
            if not admin and not limits['can_discount_fixed']:
                raise SaleValidationError('You are not authorised to apply fixed discounts.')
            if d_value_dec < 0:
                raise SaleValidationError(f'Discount for {product.name} cannot be negative.')
            if not admin and d_value_dec > limits['max_discount_amount']:
                violations.append(
                    f'Fixed discount for {product.name} ({d_value_dec}) exceeds '
                    f'allowed {limits["max_discount_amount"]}.')
            line_discount = d_value_dec
        elif d_type != 'none':
            raise SaleValidationError('Invalid discount type.')

        line_discount = min(line_discount, gross)  # never negative line
        subtotal += _quant(standard_price * quantity)
        item_discount_total += line_discount

        line_items.append({
            'product': product,
            'quantity': quantity,
            'selling_price': selling_price,
            'standard_price': standard_price,
            'discount': line_discount,
            'gross': gross,
        })

    # ── Transaction-level discount validation ────────────────────────────────
    if txn_discount_dec > 0 and not admin:
        if txn_discount_dec > limits['max_discount_amount']:
            violations.append(
                f'Transaction discount {txn_discount_dec} exceeds your allowed '
                f'maximum amount {limits["max_discount_amount"]}.')

    total_discount = item_discount_total + txn_discount_dec
    final_payable = max(Decimal('0.00'), subtotal - total_discount)

    # ── Global cap: total discount never exceeds subtotal ────────────────────
    if total_discount > subtotal:
        raise SaleValidationError('Total discount cannot exceed the sale subtotal.')

    status_hint = 'pending' if violations else 'completed'
    return {
        'line_items': line_items,
        'subtotal': subtotal,
        'item_discount_total': item_discount_total,
        'txn_discount': txn_discount_dec,
        'total_discount': total_discount,
        'final_payable': final_payable,
        'violations': violations,
        'status': status_hint,
    }


@db_transaction.atomic
def create_sale(user, items_data, txn_discount=None, notes='', customer_id=None,
                transaction_date=None, notify=True):
    """
    Create a sale. Completed sales deduct stock immediately (row-locked).
    Sales exceeding limits become 'pending' and DO NOT touch stock until
    an admin approves them (stock is deducted at approval time).
    """
    plan = build_sale_plan(user, items_data, txn_discount, notes=notes,
                           transaction_date=transaction_date)

    customer_obj = None
    if customer_id:
        try:
            customer_obj = Customer.objects.get(pk=customer_id)
        except (Customer.DoesNotExist, ValueError, TypeError):
            pass

    status = plan['status']

    txn = SaleTransaction.objects.create(
        recorded_by=user,
        discount=plan['txn_discount'],
        notes=notes,
        status=status,
        customer=customer_obj,
        approval_reason=' | '.join(plan['violations']) if plan['violations'] else '',
        sale_date=transaction_date or timezone.now().date(),
    )

    # ── Line items + stock deduction (row-locked, inside one transaction) ────
    for line in plan['line_items']:
        if status == 'completed':
            product = Product.objects.select_for_update().get(pk=line['product'].pk)
            if product.stock_quantity < line['quantity']:
                # Atomic block rolls back everything created so far.
                raise SaleValidationError(
                    f'Insufficient stock for {product.name}. Available: {product.stock_quantity}')
            product.stock_quantity -= line['quantity']
            product.save(update_fields=['stock_quantity'])
        SaleItem.objects.create(
            transaction=txn,
            product=line['product'],
            quantity=line['quantity'],
            unit_price=line['selling_price'],
            original_unit_price=line['standard_price'],
            item_discount=line['discount'],
        )

    log_action(user, 'sale_created', txn,
               details=f"status={status}; total={plan['final_payable']}; "
                       f"violations={plan.get('violations') or '-'}")

    if status == 'pending' and notify:
        _notify_admins(
            'RSA: Sale approval request',
            f"{user.username} submitted sale {txn.transaction_id} which exceeds their "
            f"permissions:\n{txn.approval_reason or '-'}\nFinal payable: {plan['final_payable']}\n"
            f"Review: /sales/{txn.pk}/",
        )

    return txn, plan


@db_transaction.atomic
def approve_sale(txn, admin_user, note=''):
    """Approve a pending sale: validate stock again (row-locked) then deduct."""
    if not txn or not is_admin(admin_user):
        raise SaleValidationError('Only an administrator can approve sales.')
    if txn.status != 'pending':
        raise SaleValidationError('Only pending sales can be approved.')

    for item in txn.items.all():
        product = Product.objects.select_for_update().get(pk=item.product_id)
        if product.stock_quantity < item.quantity:
            raise SaleValidationError(
                f'Cannot approve: insufficient stock for {product.name} '
                f'(needed {item.quantity}, available {product.stock_quantity}). '
                f'Shipment/stock must be added first.')

    for item in txn.items.all():
        product = Product.objects.select_for_update().get(pk=item.product_id)
        product.stock_quantity -= item.quantity
        product.save(update_fields=['stock_quantity'])

    txn.status = 'completed'
    txn.approved_by = admin_user
    txn.approved_at = timezone.now()
    txn.approval_reason = f"Approved: {note}" if note else 'Approved'
    txn.save(update_fields=['status', 'approved_by', 'approved_at', 'approval_reason'])

    from .models import SaleApprovalAudit
    SaleApprovalAudit.objects.create(transaction=txn, action='approved',
                                     by_user=admin_user, note=note)
    log_action(admin_user, 'sale_approved', txn, details=note)
    return txn


@db_transaction.atomic
def reject_sale(txn, admin_user, note=''):
    if not is_admin(admin_user):
        raise SaleValidationError('Only an administrator can reject sales.')
    if txn.status != 'pending':
        raise SaleValidationError('Only pending sales can be rejected.')
    txn.status = 'rejected'
    txn.rejected_by = admin_user
    txn.rejected_at = timezone.now()
    txn.approval_reason = f"Rejected: {note}" if note else 'Rejected'
    txn.save(update_fields=['status', 'rejected_by', 'rejected_at', 'approval_reason'])

    from .models import SaleApprovalAudit
    SaleApprovalAudit.objects.create(transaction=txn, action='rejected',
                                     by_user=admin_user, note=note)
    log_action(admin_user, 'sale_rejected', txn, details=note)
    return txn


@db_transaction.atomic
def refund_sale(txn, admin_user):
    """Full refund: restore stock + StockAdjustment('return') rows + audit."""
    if not is_admin(admin_user):
        raise SaleValidationError('Only an administrator can refund sales.')
    if txn.status == 'refunded':
        raise SaleValidationError('This sale is already refunded.')
    if txn.status != 'completed':
        raise SaleValidationError('Only completed sales can be refunded.')

    for item in txn.items.all():
        product = Product.objects.select_for_update().get(pk=item.product_id)
        product.stock_quantity += item.quantity
        product.save(update_fields=['stock_quantity'])
        StockAdjustment.objects.create(
            product=product, adjustment_type='return',
            quantity_change=item.quantity,
            note=f"Refund of {txn.transaction_id}",
            adjusted_by=admin_user,
        )

    txn.status = 'refunded'
    txn.save(update_fields=['status'])
    log_action(admin_user, 'sale_refunded', txn)
    return txn
