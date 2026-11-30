from rest_framework.permissions import BasePermission

from accounts.models import User


class IsAdminRole(BasePermission):
    message = "Only an Admin can manage users."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == User.Role.ADMIN)


class CanOperateWarehouse(BasePermission):
    message = "Only Admins and Technicians can load or unload pallets."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role in {User.Role.ADMIN, User.Role.TECHNICIAN}
        )


class CanViewOccupancyHistory(BasePermission):
    message = "Only Admins and Auditors can view occupancy history."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role in {User.Role.ADMIN, User.Role.AUDITOR}
        )
