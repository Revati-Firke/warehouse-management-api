from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, OperationalError, connection, transaction
from django.db.models import Count, Prefetch
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.authtoken.models import Token

from accounts.permissions import CanOperateWarehouse, CanViewOccupancyHistory
from warehouse.models import OccupancyHistory, Pallet, Shuttle, WarehouseLocation
from warehouse.serializers import (
    LoadPalletSerializer,
    OccupancyHistorySerializer,
    PalletSerializer,
    ShuttleSerializer,
    UnloadPalletSerializer,
    WarehouseLocationSerializer,
)


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        try:
            available_tables = set(connection.introspection.table_names())
        except DatabaseError:
            return Response({"status": "unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        required_tables = {
            get_user_model()._meta.db_table,
            WarehouseLocation._meta.db_table,
            Pallet._meta.db_table,
            Shuttle._meta.db_table,
            OccupancyHistory._meta.db_table,
            Token._meta.db_table,
        }
        if not required_tables.issubset(available_tables):
            return Response({"status": "unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"status": "ok"})


class WarehouseLocationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        locations = WarehouseLocation.objects.prefetch_related(
            Prefetch("pallet", queryset=Pallet.objects.order_by("id"))
        )
        return Response(WarehouseLocationSerializer(locations, many=True).data)


class PalletListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        pallets = Pallet.objects.select_related("location")
        return Response(PalletSerializer(pallets, many=True).data)


class PalletDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            pallet = Pallet.objects.select_related("location").get(pk=pk)
        except Pallet.DoesNotExist:
            return Response({"detail": "Pallet not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(PalletSerializer(pallet).data)


class LoadPalletView(APIView):
    permission_classes = [CanOperateWarehouse]

    def post(self, request):
        serializer = LoadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        location = serializer.context["location"]
        values = serializer.validated_data
        if Pallet.objects.filter(pallet_number=values["pallet_number"]).exists():
            return Response(
                {"detail": "A pallet with this pallet number already exists."},
                status=status.HTTP_409_CONFLICT,
            )
        if Pallet.objects.filter(barcode=values["barcode"]).exists():
            return Response(
                {"detail": "A pallet with this barcode already exists."},
                status=status.HTTP_409_CONFLICT,
            )
        if Pallet.objects.filter(location=location).exists():
            return Response(
                {"detail": "This location is already occupied."},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            with transaction.atomic():
                locked_location = WarehouseLocation.objects.select_for_update().get(pk=location.pk)
                pallet = Pallet.objects.create(
                    pallet_number=values["pallet_number"],
                    barcode=values["barcode"],
                    product_name=values["product_name"],
                    quantity=values["quantity"],
                    location=locked_location,
                )
        except IntegrityError:
            return Response(
                {"detail": "The pallet number, barcode, or destination is already in use."},
                status=status.HTTP_409_CONFLICT,
            )
        except OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            return Response(
                {"detail": "The warehouse is being updated; retry the load request."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


class UnloadPalletView(APIView):
    permission_classes = [CanOperateWarehouse]

    def post(self, request):
        serializer = UnloadPalletSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        location = serializer.context["location"]
        if not Pallet.objects.filter(location=location).exists():
            return Response(
                {"detail": "This location is already empty."},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            with transaction.atomic():
                WarehouseLocation.objects.select_for_update().get(pk=location.pk)
                pallet = Pallet.objects.select_for_update().get(location=location)
                result = PalletSerializer(pallet).data
                pallet.delete()
        except (Pallet.DoesNotExist, IntegrityError):
            return Response(
                {"detail": "The location is empty or its pallet changed during unload."},
                status=status.HTTP_409_CONFLICT,
            )
        except OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            return Response(
                {"detail": "The warehouse is being updated; retry the unload request."},
                status=status.HTTP_409_CONFLICT,
            )
        result["unloaded"] = True
        return Response(result, status=status.HTTP_200_OK)


class ShuttleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        shuttle = Shuttle.objects.first()
        if shuttle is None:
            return Response({"detail": "Shuttle has not been configured."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ShuttleSerializer(shuttle).data)


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        total = WarehouseLocation.objects.filter(is_transfer_point=False).count()
        occupied = Pallet.objects.filter(location__is_transfer_point=False).aggregate(count=Count("id"))["count"]
        return Response({"occupied": occupied, "free": total - occupied, "total": total})


class OccupancyHistoryView(APIView):
    permission_classes = [CanViewOccupancyHistory]

    def get(self, request):
        today = timezone.localdate()
        start = today - timedelta(days=7)
        history = OccupancyHistory.objects.filter(date__gte=start, date__lt=today).order_by("date")
        return Response(OccupancyHistorySerializer(history, many=True).data)
