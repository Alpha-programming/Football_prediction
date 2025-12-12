from django.urls import path
from . import views

urlpatterns = [
    path('', views.home_page, name='home'),

    # League knockout must come first
    path('league/<int:league_id>/knockout/', views.league_knockout, name='league_knockout'),

    # Then the view_type version
    path('league/<int:league_id>/<str:view_type>/', views.league_detail, name='league_detail'),

    # Then the simple league_detail
    path('league/<int:league_id>/', views.league_detail, name='league_detail'),

    path('knockout/<int:tournament_id>/', views.knockout_tournament_detail, name='knockout_detail'),
]
