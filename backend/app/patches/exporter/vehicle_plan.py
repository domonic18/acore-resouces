"""载具相关 DBC 计划：Vehicle.dbc 与 VehicleSeat.dbc。"""

from __future__ import annotations

from typing import Any

from app.dbc.registry import VEHICLE, VEHICLE_SEAT
from app.patches.exporter.templates import (
    CUSTOM_VEHICLE_FIELD_DEFAULTS,
    CUSTOM_VEHICLE_SEAT_DEFAULTS,
)
from app.schemas.patch import DBCPlanFile, DBCPlanOperation
from app.schemas.vehicle import OFFICIAL_MULTI_SEAT_VEHICLE_IDS, VehicleConfig


def build_vehicle_plan(vehicle: VehicleConfig | None) -> DBCPlanFile | None:
    """Vehicle.dbc 计划。

    仅自建载具记录（vehicle_id 非官方 312/315）时生成；
    复用官方多座载具时零 DBC 改动。
    """
    if not vehicle or vehicle.vehicle_id in OFFICIAL_MULTI_SEAT_VEHICLE_IDS:
        return None
    vehicle_fields: dict[str, Any] = {
        "ID": int(vehicle.vehicle_id),
        **CUSTOM_VEHICLE_FIELD_DEFAULTS,
    }
    for index, seat_id in enumerate(vehicle.seat_ids):
        vehicle_fields[f"SeatID_{index + 1}"] = int(seat_id)
    return DBCPlanFile(
        dbc_file=VEHICLE.name,
        operations=[
            DBCPlanOperation(
                action="add",
                record_id=int(vehicle.vehicle_id),
                reason="新增多人骑乘载具记录",
                fields=vehicle_fields,
            )
        ],
    )


def build_vehicle_seat_plan(vehicle: VehicleConfig | None) -> DBCPlanFile | None:
    """VehicleSeat.dbc 计划：自建乘客位记录（挂点骨骼 + 偏移）。

    官方座位只覆盖到骨骼 21，而载具模型的骨骼可到 50+，想挂在模型后半段必须自建。
    """
    if not (vehicle and vehicle.seats):
        return None
    seat_ops = []
    for spec in vehicle.seats:
        seat_fields: dict[str, Any] = {
            "ID": int(spec.id),
            **CUSTOM_VEHICLE_SEAT_DEFAULTS,
            "AttachmentID": int(spec.attachment_id),
            "AttachmentOffset_1": float(spec.offset_x),
            "AttachmentOffset_2": float(spec.offset_y),
            "AttachmentOffset_3": float(spec.offset_z),
        }
        seat_ops.append(
            DBCPlanOperation(
                action="add",
                record_id=int(spec.id),
                reason="新增多人骑乘座位记录",
                fields=seat_fields,
            )
        )
    return DBCPlanFile(dbc_file=VEHICLE_SEAT.name, operations=seat_ops)
