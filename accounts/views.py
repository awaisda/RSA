from django.shortcuts import render, redirect, get_object_or_404
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.urls import reverse_lazy
from django.contrib import messages
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash
from .models import UserProfile
from .decorators import role_required
from django.utils.decorators import method_decorator

@method_decorator(role_required('admin'), name='dispatch')
class UserListView(LoginRequiredMixin, ListView):
    model = User
    template_name = 'accounts/user_list.html'
    context_object_name = 'users'
    
    def get_queryset(self):
        return User.objects.all().select_related('profile').order_by('-date_joined')

@method_decorator(role_required('admin'), name='dispatch')
class UserCreateView(LoginRequiredMixin, CreateView):
    model = User
    fields = ['username', 'email', 'password', 'first_name', 'last_name', 'is_active']
    template_name = 'accounts/user_form.html'
    success_url = reverse_lazy('accounts:user_list')

    def form_valid(self, form):
        # Save user
        user = form.save(commit=False)
        user.set_password(form.cleaned_data['password'])
        user.save()
        
        # Update Profile
        role = self.request.POST.get('role', 'manager')
        phone = self.request.POST.get('phone', '')
        
        profile = user.profile
        profile.role = role
        profile.phone = phone
        profile.save()
        
        messages.success(self.request, f"User {user.username} created successfully.")
        return redirect(self.success_url)

@method_decorator(role_required('admin'), name='dispatch')
class UserUpdateView(LoginRequiredMixin, UpdateView):
    model = User
    fields = ['username', 'email', 'first_name', 'last_name', 'is_active']
    template_name = 'accounts/user_form.html'
    success_url = reverse_lazy('accounts:user_list')

    def form_valid(self, form):
        user = form.save()
        
        # Update Profile
        role = self.request.POST.get('role')
        phone = self.request.POST.get('phone')
        
        profile = user.profile
        profile.role = role
        profile.phone = phone
        profile.save()
        
        messages.success(self.request, f"User {user.username} updated successfully.")
        return redirect(self.success_url)

@method_decorator(role_required('admin'), name='dispatch')
class UserDeleteView(LoginRequiredMixin, DeleteView):
    model = User
    template_name = 'accounts/user_confirm_delete.html'
    success_url = reverse_lazy('accounts:user_list')
    
    def delete(self, request, *args, **kwargs):
        user = self.get_object()
        if user == request.user:
            messages.error(request, "You cannot delete your own account.")
            return redirect('accounts:user_list')
        messages.success(request, f"User {user.username} deleted.")
        return super().delete(request, *args, **kwargs)

class ProfileView(LoginRequiredMixin, View):
    def get(self, request):
        form = PasswordChangeForm(request.user)
        return render(request, 'accounts/profile.html', {'form': form})
    
    def post(self, request):
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)  # Important!
            messages.success(request, 'Your password was successfully updated!')
            return redirect('accounts:profile')
        else:
            messages.error(request, 'Please correct the error below.')
        return render(request, 'accounts/profile.html', {'form': form})
