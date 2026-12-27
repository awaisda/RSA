from django.http import HttpResponseForbidden
from django.contrib import messages
from functools import wraps
from django.shortcuts import redirect
from .models import is_admin


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')

            # Ensure profile exists
            if not hasattr(request.user, 'profile'):
                return HttpResponseForbidden("User profile not found.")

            if request.user.profile.role in roles:
                return view_func(request, *args, **kwargs)
            else:
                return HttpResponseForbidden("You do not have permission to access this page.")
        return _wrapped_view
    return decorator


def admin_required(view_func):
    """Backend-enforced admin-only gate (superuser or role='admin')."""
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if not is_admin(request.user):
            messages.error(request, 'Administrator access required.')
            return HttpResponseForbidden("You do not have permission to access this page.")
        return view_func(request, *args, **kwargs)
    return _wrapped_view
