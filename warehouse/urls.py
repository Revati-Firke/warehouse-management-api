from django.urls import path

from warehouse.views import (
    DashboardView,
    LoadPalletView,
    OccupancyHistoryView,
    PalletDetailView,
    PalletListView,
    ShuttleView,
    UnloadPalletView,
    WarehouseLocationsView,
)


urlpatterns = [
    path("warehouse/locations/", WarehouseLocationsView.as_view(), name="warehouse-locations"),
    path("pallets/", PalletListView.as_view(), name="pallet-list"),
    path("pallets/<int:pk>/", PalletDetailView.as_view(), name="pallet-detail"),
    path("pallets/load/", LoadPalletView.as_view(), name="pallet-load"),
    path("pallets/unload/", UnloadPalletView.as_view(), name="pallet-unload"),
    path("shuttle/", ShuttleView.as_view(), name="shuttle"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("dashboard/history/", OccupancyHistoryView.as_view(), name="occupancy-history"),
]
