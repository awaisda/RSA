import uuid
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from decimal import Decimal


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('admin', 'Administrator'),
        ('manager', 'Sales Manager'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    phone = models.CharField(max_length=20, blank=True)
    # Permanent unique account identifier (Requirement: UUID-based manager ID)
    account_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # ─── Configurable permissions (Admin-managed) ────────────────────────────
    can_edit_price = models.BooleanField(default=False,
        help_text="Manager may override the standard selling price of a product.")
    max_price_reduction_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'),
        help_text="Maximum % below the standard selling price allowed when editing price.")
    can_discount_percentage = models.BooleanField(default=False,
        help_text="Manager may apply percentage discounts.")
    can_discount_fixed = models.BooleanField(default=False,
        help_text="Manager may apply fixed-amount discounts.")
    max_discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'),
        help_text="Maximum percentage discount allowed.")
    max_discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'),
        help_text="Maximum fixed discount amount allowed.")
    approval_required_on_limit = models.BooleanField(default=True,
        help_text="When limits are exceeded, create a pending approval request instead of rejecting.")

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def is_admin(self):
        return self.role == 'admin'


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        # Preserve role from instance if it was already set elsewhere (e.g. admin panel)
        UserProfile.objects.get_or_create(user=instance)


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    if hasattr(instance, 'profile'):
        instance.profile.save()
    else:
        UserProfile.objects.create(user=instance)


class AuditLog(models.Model):
    """Append-only log of sensitive actions. Never stores secrets or tokens."""
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=100)
    model_name = models.CharField(max_length=100, blank=True)
    object_id = models.CharField(max_length=100, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    details = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.action} — {self.object_repr} — {self.created_at:%Y-%m-%d %H:%M}"


def log_action(user, action, obj=None, details=''):
    """Centralised, never-failing audit logging helper."""
    try:
        AuditLog.objects.create(
            user=user if getattr(user, 'is_authenticated', False) else None,
            action=action,
            model_name=obj.__class__.__name__ if obj is not None else '',
            object_id=str(obj.pk) if obj is not None and obj.pk is not None else '',
            object_repr=str(obj)[:255] if obj is not None else '',
            details=details,
        )
    except Exception:
        # Auditing must never break the business flow.
        pass


# ─── Centralised role helpers (used by views, API and services) ─────────────

def is_admin(user):
    """Backend-enforced admin check: superuser OR explicit profile role."""
    if not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    return getattr(getattr(user, 'profile', None), 'role', '') == 'admin'
