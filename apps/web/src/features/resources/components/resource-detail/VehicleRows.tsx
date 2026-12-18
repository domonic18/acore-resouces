import { cn } from "@/shared/utils";
import type { VehicleAccessory } from "@/shared/types";

interface SeatRowProps {
  index: number;
  seatId: number;
  inputCls: string;
  onValueChange: (index: number, value: string) => void;
  onRemove: (index: number) => void;
}

export function SeatRow({ index, seatId, inputCls, onValueChange, onRemove }: SeatRowProps) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-16 shrink-0 text-[11px] text-text-secondary">SeatID_{index + 1}</span>
      <input
        type="number"
        className={inputCls}
        value={seatId || ""}
        onChange={(e) => onValueChange(index, e.target.value)}
      />
      <button
        type="button"
        className="btn-icon text-text-secondary hover:text-red-500"
        onClick={() => onRemove(index)}
      >
        ×
      </button>
    </div>
  );
}

interface AccessoryRowProps {
  index: number;
  accessory: VehicleAccessory;
  inputCls: string;
  onChange: (index: number, patch: Partial<VehicleAccessory>) => void;
  onRemove: (index: number) => void;
}

export function AccessoryRow({
  index,
  accessory,
  inputCls,
  onChange,
  onRemove,
}: AccessoryRowProps) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        type="number"
        className={cn(inputCls, "w-full sm:w-28")}
        value={accessory.accessory_entry || ""}
        placeholder="NPC entry"
        title="挂件 NPC 的 creature_template.entry"
        onChange={(e) =>
          onChange(index, {
            accessory_entry: Number(e.target.value) || 0,
          })
        }
      />
      <input
        type="number"
        className={cn(inputCls, "w-full sm:w-20")}
        value={accessory.seat_id}
        placeholder="seat"
        title="座位槽位下标（0 起 = SeatID_1）"
        min={0}
        max={7}
        onChange={(e) =>
          onChange(index, {
            seat_id: Math.min(7, Math.max(0, Number(e.target.value) || 0)),
          })
        }
      />
      <input
        type="number"
        className={cn(inputCls, "w-full sm:w-20")}
        value={accessory.summontype}
        title="summontype（默认 6）"
        onChange={(e) =>
          onChange(index, {
            summontype: Number(e.target.value) || 0,
          })
        }
      />
      <input
        type="number"
        className={cn(inputCls, "w-full sm:w-24")}
        value={accessory.summontimer}
        title="summontimer（毫秒，默认 30000）"
        onChange={(e) =>
          onChange(index, {
            summontimer: Number(e.target.value) || 0,
          })
        }
      />
      <button
        type="button"
        className="btn-icon text-text-secondary hover:text-red-500"
        onClick={() => onRemove(index)}
      >
        ×
      </button>
    </div>
  );
}
