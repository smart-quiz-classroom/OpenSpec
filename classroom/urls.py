from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('login/', auth_views.LoginView.as_view(template_name='login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('account/', views.account_info, name='account'),
    path('learning-analytics/', views.learning_analytics, name='learning_analytics'),
    path('representatives/', views.representatives, name='representatives'),
    path('activities/<int:activity_id>/prepare/', views.prepare, name='prepare'),
    path('activities/<int:activity_id>/', views.room, name='room'),
    path('activities/<int:activity_id>/control/<str:action>/', views.control, name='control'),
    path('activities/<int:activity_id>/export/', views.export_page, name='export'),
    path('api/activities/<int:activity_id>/state/', views.state, name='state'),
    path('api/activities/<int:activity_id>/questions/<int:question_id>/submit/', views.submit_answer, name='submit'),
]
