from rest_framework import serializers

from warehouse.models import OccupancyHistory, Pallet, Shuttle, WarehouseLocation


class PalletSerializer(serializers.ModelSerializer):
    location_code = serializers.CharField(source="location.code", read_only=True)

    class Meta:
        model = Pallet
        fields = ("id", "pallet_number", "barcode", "product_name", "quantity", "location_code", "created_at")


class WarehouseLocationSerializer(serializers.ModelSerializer):
    occupied = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = WarehouseLocation
        fields = ("code", "is_transfer_point", "occupied", "pallet")

    def get_occupied(self, location):
        return hasattr(location, "pallet")

    def get_pallet(self, location):
        pallet = getattr(location, "pallet", None)
        return PalletSerializer(pallet).data if pallet else None


class LoadPalletSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=64, trim_whitespace=True)
    barcode = serializers.CharField(max_length=128, trim_whitespace=True)
    product_name = serializers.CharField(max_length=200, trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1)
    location_code = serializers.CharField(max_length=2, trim_whitespace=True)

    def validate_location_code(self, value):
        try:
            location = WarehouseLocation.objects.get(code=value.upper())
        except WarehouseLocation.DoesNotExist as exc:
            raise serializers.ValidationError("Unknown warehouse location.") from exc
        if location.is_transfer_point:
            raise serializers.ValidationError("A1 is the transfer point and cannot store a pallet.")
        self.context["location"] = location
        return location.code


class UnloadPalletSerializer(serializers.Serializer):
    location_code = serializers.CharField(max_length=2, trim_whitespace=True)

    def validate_location_code(self, value):
        try:
            location = WarehouseLocation.objects.get(code=value.upper())
        except WarehouseLocation.DoesNotExist as exc:
            raise serializers.ValidationError("Unknown warehouse location.") from exc
        if location.is_transfer_point:
            raise serializers.ValidationError("A1 is not a storage location.")
        self.context["location"] = location
        return location.code


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ("identifier", "status", "battery_percentage")


class OccupancyHistorySerializer(serializers.ModelSerializer):
    occupied = serializers.IntegerField(source="occupied_count", read_only=True)
    free = serializers.IntegerField(source="free_count", read_only=True)

    class Meta:
        model = OccupancyHistory
        fields = ("date", "occupied", "free")
