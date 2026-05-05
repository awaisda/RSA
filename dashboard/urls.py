from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.DashboardView.as_view(), name='home'),
    path('insights/refresh/', views.InsightsRefreshView.as_view(), name='insights_refresh'),
]
