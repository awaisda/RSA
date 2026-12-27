from django.shortcuts import render, redirect, get_object_or_404
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash
from django.core.mail import send_mail
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.template.loader import render_to_string
from django.db.models import Q
from django.utils.decorators import method_decorator
from django.urls import reverse_lazy
from django.contrib.auth.models import User

from .models import UserProfile, AuditLog, log_action, is_admin
from .decorators import admin_required
from sales.models import SaleTransaction


def _manager_list():
    """All manager accounts (excludes the Django admin/primary admin)."""
    return UserProfile.objects.select_related('user').exclude(role='admin')


def _primary_admin():
    return UserProfile.objects.filter(role='admin').order_by('user__date_joined').first()


def _audit_view(request):
    """Latest audit entries for the admin dashboard side panel."""
    return AuditLog.objects.select_related('user').all()[:30]


@method_decorator(admin_required, name='dispatch')
class UserListView(LoginRequiredMixin, ListView):
    model = UserProfile
    template_name = 'accounts/user_list.html'
    context_object_name = 'profiles'

    def get_queryset(self):
        qs = UserProfile.objects.select_related('user').order_by('-created_at')
        search = self.request.GET.get('search', '').strip()
        role = self.request.GET.get('role', '')
        if search:
            qs = qs.filter(
                Q(user__username__icontains=search) |
                Q(user__email__icontains=search) |
                Q(account_id__icontains=search) |
                Q(user__first_name__icontains=search)
            )
        if role in ('admin', 'manager'):
            qs = qs.filter(role=role)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        profiles = self.get_queryset()
        ctx['total_managers'] = profiles.filter(role='manager').count()
        ctx['active_managers'] = profiles.filter(role='manager', user__is_active=True).count()
        ctx['inactive_managers'] = ctx['total_managers'] - ctx['active_managers']
        ctx['audit_logs'] = _audit_view(self.request)
        ctx['search'] = self.request.GET.get('search', '')
        ctx['primary_admin_id'] = _primary_admin().user_id if _primary_admin() else None
        return ctx


@method_decorator(admin_required, name='dispatch')
class UserCreateView(LoginRequiredMixin, View):
    template_name = 'accounts/user_form.html'

    def get(self, request):
        context = {
            'all_permissions': _PERMISSION_FIELDS,
            'primary_admin_id': _primary_admin().user_id if _primary_admin() else None,
        }
        return render(request, self.template_name, context)

    def post(self, request):
        username = (request.POST.get('username') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        phone = (request.POST.get('phone') or '').strip()
        role = request.POST.get('role', 'manager')

        errors = []
        # Role can only be manager OR admin, and only admins may create admins.
        if role not in ('manager', 'admin'):
            errors.append('Invalid role.')
        if role == 'manager':
            # Requirement §2: managers never create/modify other privileges etc.
            if not is_admin(request.user):
                errors.append('Only the administrator may create accounts.')
        if not username or len(username) > 150:
            errors.append('A valid username (max 150 characters) is required.')
        if User.objects.filter(username__iexact=username).exists():
            errors.append('Username already taken.')
        if email:
            if User.objects.filter(email__iexact=email).exists():
                errors.append('Email address already in use.')
        if len(password) < 8 or password.isnumeric():
            errors.append('Password is too weak (min 8 characters, not only digits).')

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, self.template_name, {
                'all_permissions': _PERMISSION_FIELDS,
                'primary_admin_id': _primary_admin().user_id if _primary_admin() else None,
            })

        user = User.objects.create_user(
            username=username, email=email, password=password,
            first_name=first_name, last_name=last_name,
        )
        profile = user.profile
        profile.role = role
        profile.phone = phone
        if role == 'manager':
            for field in _PERMISSION_FIELDS:
                setattr(profile, field, self._form_flag(field))
        profile.save()

        log_action(request.user, 'account_created', user,
                   details=f"role={role}, account_id={profile.account_id}")
        messages.success(request, f"Account '{username}' created. Account ID: {profile.account_id}")
        return redirect('accounts:user_list')

    def _form_flag(self, field):
        return self.request.POST.get(field) in ('1', 'on', 'True', 'true')


_PERMISSION_FIELDS = (
    'can_edit_price',
    'can_discount_percentage',
    'can_discount_fixed',
    'approval_required_on_limit',
)

_DECIMAL_PERMISSIONS = (
    'max_price_reduction_pct',
    'max_discount_pct',
    'max_discount_amount',
)


@method_decorator(admin_required, name='dispatch')
class UserUpdateView(LoginRequiredMixin, View):
    template_name = 'accounts/user_form.html'

    def get(self, request, pk):
        profile = get_object_or_404(UserProfile, pk=pk)
        context = {
            'profile_obj': profile,
            'all_permissions': _PERMISSION_FIELDS,
            'decimal_permissions': _DECIMAL_PERMISSIONS,
            'primary_admin_id': _primary_admin().user_id,
        }
        return render(request, self.template_name, context)

    def post(self, request, pk):
        profile = get_object_or_404(UserProfile.objects.select_related('user'), pk=pk)
        user = profile.user
        primary = _primary_admin()

        # ── Primary admin protection (Requirement §1) ──────────────────────
        if primary and user.id == primary.user_id:
            requested_role = request.POST.get('role', profile.role)
            if requested_role != 'admin' or request.POST.get('is_active') not in (None, 'on', '1', 'True', 'true'):
                messages.error(request, 'The primary administrator account cannot be demoted or deactivated.')
                return redirect('accounts:user_edit', pk=pk)

        username = (request.POST.get('username') or user.username).strip()
        if username and username.lower() != user.username.lower():
            if User.objects.filter(username__iexact=username).exclude(pk=user.pk).exists():
                messages.error(request, 'Username already taken.')
                return redirect('accounts:user_edit', pk=pk)
            user.username = username
        user.email = (request.POST.get('email') or '').strip()
        user.first_name = (request.POST.get('first_name') or '').strip()
        user.last_name = (request.POST.get('last_name') or '').strip()
        user.is_active = request.POST.get('is_active') in (None, 'on', '1', 'True', 'true')
        user.save()

        new_password = request.POST.get('password')
        if new_password:
            if len(new_password) < 8 or new_password.isnumeric():
                messages.error(request, 'Password must be at least 8 characters and not all digits.')
                return redirect('accounts:user_edit', pk=pk)
            user.set_password(new_password)
            user.save()

        prev_role = profile.role
        prev_active = user.is_active
        profile.role = request.POST.get('role', profile.role)
        profile.phone = (request.POST.get('phone') or '').strip()
        for field in _PERMISSION_FIELDS:
            setattr(profile, field, profile.role != 'manager' or
                    request.POST.get(field) in ('1', 'on', 'True', 'true'))
        for field in _DECIMAL_PERMISSIONS:
            raw = request.POST.get(field, '0') or '0'
            try:
                from decimal import Decimal
                setattr(profile, field, Decimal(str(raw)).quantize(Decimal('0.01')))
            except Exception:
                pass
        profile.save()

        log_action(request.user, 'account_updated', user,
                   details=f"role {prev_role}->{profile.role}; active={user.is_active}")
        log_action(request.user, 'permissions_updated', profile,
                   details=str({f: request.POST.get(f) for f in _PERMISSION_FIELDS + _DECIMAL_PERMISSIONS}))
        messages.success(request, f"Account '{user.username}' updated.")
        return redirect('accounts:user_list')


@method_decorator(admin_required, name='dispatch')
class UserToggleActiveView(LoginRequiredMixin, View):
    """Activate/deactivate a MANAGER account. Admins can never be deactivated."""

    def post(self, request, pk):
        profile = get_object_or_404(UserProfile, pk=pk)
        if profile.role == 'admin':
            messages.error(request, 'Administrator accounts cannot be deactivated here.')
            return redirect('accounts:user_list')
        if profile.user_id == request.user.id:
            messages.error(request, 'You cannot deactivate your own account.')
            return redirect('accounts:user_list')
        user = profile.user
        user.is_active = not user.is_active
        user.save(update_fields=['is_active'])
        log_action(request.user, 'account_activated' if user.is_active else 'account_deactivated', user)
        messages.success(request,
                         f"Account '{user.username}' {'activated' if user.is_active else 'deactivated'}.")
        return redirect('accounts:user_list')


@method_decorator(admin_required, name='dispatch')
class UserDeleteView(LoginRequiredMixin, DeleteView):
    """Only MANAGER accounts may be deleted; admins are protected."""
    model = User
    template_name = 'accounts/user_confirm_delete.html'
    success_url = reverse_lazy('accounts:user_list')

    def get_object(self, queryset=None):
        try:
            return User.objects.get(pk=self.kwargs['pk'])
        except (User.DoesNotExist, KeyError, ValueError):
            return None

    def post(self, request, *args, **kwargs):
        """Django 6 DeleteView.post() deletes the object directly, so the
        protection logic must run here — overriding delete() alone is not enough."""
        user = self.get_object()
        if user is None:
            messages.error(request, 'User not found.')
            return redirect('accounts:user_list')
        if user.pk == request.user.pk:
            messages.error(request, 'You cannot delete your own account.')
            return redirect('accounts:user_list')
        if is_admin(user):
            messages.error(request, 'Administrator accounts cannot be deleted.')
            return redirect('accounts:user_list')
        log_action(request.user, 'account_deleted', user, details=user.username)
        messages.success(request, f"User '{user.username}' deleted.")
        user.delete()
        return redirect(self.success_url)


@method_decorator(admin_required, name='dispatch')
class SendResetEmailView(LoginRequiredMixin, View):
    """Admin-triggered Gmail password reset link for a MANAGER."""

    def post(self, request, pk):
        profile = get_object_or_404(UserProfile, pk=pk)
        user = profile.user
        if not user.email:
            messages.error(request, f"'{user.username}' has no email address on file.")
            return redirect('accounts:user_list')
        if profile.role == 'admin' and not is_admin(request.user):
            messages.error(request, 'Not permitted.')
            return redirect('accounts:user_list')

        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)  # never stored in DB/logs
        reset_url = request.build_absolute_uri(
            f"/login/reset/{uid}/{token}/")
        body = (
            f"Hello {user.username},\n\n"
            f"Your RSA Retail account password reset has been requested by an administrator.\n"
            f"Use the secure one-time link below to set a new password:\n\n"
            f"{reset_url}\n\n"
            f"This link expires after {getattr(settings, 'PASSWORD_RESET_TIMEOUT', 86400) // 3600} hours "
            f"and can be used only once.\n\n— RSA Retail System"
        )
        try:
            send_mail('RSA Retail — Password Reset', body, settings.DEFAULT_FROM_EMAIL,
                      [user.email], fail_silently=False)
            log_action(request.user, 'password_reset_email_sent', user)
            messages.success(request, f"Password reset email sent to {user.email}.")
        except Exception as exc:
            log_action(request.user, 'password_reset_email_failed', user, details=str(exc))
            messages.error(request,
                           f"Could not send email: {exc}. Check Gmail SMTP settings in .env.")
        return redirect('accounts:user_list')


class ProfileView(LoginRequiredMixin, View):
    def get(self, request):
        form = PasswordChangeForm(request.user)
        return render(request, 'accounts/profile.html', {'form': form})

    def post(self, request):
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)  # Important!
            log_action(request.user, 'password_changed_self', request.user)
            messages.success(request, 'Your password was successfully updated!')
            return redirect('accounts:profile')
        else:
            messages.error(request, 'Please correct the error below.')
        return render(request, 'accounts/profile.html', {'form': form})
