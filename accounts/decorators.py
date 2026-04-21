from django.http import HttpResponseForbidden
from functools import wraps
from django.shortcuts import redirect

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
