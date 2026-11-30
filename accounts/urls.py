from django.urls import path

from accounts.views import (
    CurrentUserView,
    LoginView,
    UserDeactivateView,
    UserDetailView,
    UserListCreateView,
    UserPasswordView,
)


urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/me/", CurrentUserView.as_view(), name="current-user"),
    path("users/", UserListCreateView.as_view(), name="user-list-create"),
    path("users/<int:pk>/", UserDetailView.as_view(), name="user-detail"),
    path("users/<int:pk>/password/", UserPasswordView.as_view(), name="user-password"),
    path("users/<int:pk>/deactivate/", UserDeactivateView.as_view(), name="user-deactivate"),
]
