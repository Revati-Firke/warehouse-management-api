from django.db import models
from django.db.models import Q


WAREHOUSE_LOCATION_CODES = tuple(
    f"{column}{row}" for column in "ABCDE" for row in range(1, 6)
)
STORAGE_LOCATION_COUNT = len(WAREHOUSE_LOCATION_CODES) - 1


class WarehouseLocation(models.Model):
    code = models.CharField(max_length=2, unique=True)
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__in=WAREHOUSE_LOCATION_CODES),
                name="location_code_is_in_warehouse_grid",
            ),
            models.CheckConstraint(
                condition=(Q(code="A1", is_transfer_point=True) | (~Q(code="A1") & Q(is_transfer_point=False))),
                name="location_transfer_point_is_a1",
            ),
        ]

    def __str__(self):
        return self.code


class Pallet(models.Model):
    pallet_number = models.CharField(max_length=64, unique=True)
    barcode = models.CharField(max_length=128, unique=True)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    location = models.OneToOneField(
        WarehouseLocation,
        on_delete=models.PROTECT,
        related_name="pallet",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["location__code"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="pallet_quantity_positive"),
        ]

    def __str__(self):
        return self.pallet_number


class Shuttle(models.Model):
    identifier = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=32)
    battery_percentage = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(battery_percentage__lte=100),
                name="shuttle_battery_at_most_100",
            ),
        ]

    def __str__(self):
        return self.identifier


class OccupancyHistory(models.Model):
    date = models.DateField(unique=True)
    occupied_count = models.PositiveSmallIntegerField()
    free_count = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["date"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(occupied_count__lte=STORAGE_LOCATION_COUNT)
                    & Q(free_count__lte=STORAGE_LOCATION_COUNT)
                    & Q(occupied_count=STORAGE_LOCATION_COUNT - models.F("free_count"))
                ),
                name="occupancy_counts_at_most_24",
            ),
        ]

    def __str__(self):
        return str(self.date)
