from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from accounts.models import User


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(trim_whitespace=False)
    password = serializers.CharField(trim_whitespace=False, write_only=True)


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "role", "is_active")
        read_only_fields = fields


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ("username", "password", "role")

    def validate_role(self, value):
        if value not in {User.Role.AUDITOR, User.Role.TECHNICIAN}:
            raise serializers.ValidationError("New users must be assigned Auditor or Technician.")
        return value

    def validate_password(self, value):
        validate_password(value, user=User(username=self.initial_data.get("username", "")))
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        return User.objects.create_user(password=password, **validated_data)


class UserRoleUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("role",)

    def validate_role(self, value):
        if value not in {User.Role.AUDITOR, User.Role.TECHNICIAN}:
            raise serializers.ValidationError("Users can only be assigned Auditor or Technician.")
        return value


class PasswordChangeSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_new_password(self, value):
        validate_password(value, user=self.context["user"])
        return value
