import { z } from "zod";
import type { PaginatedResources, Resource } from "@/shared/types";

/**
 * 资源接口响应的运行时校验。字段类型以生成契约（shared/types.ts 的 Resource）
 * 为约束：后端字段改名或改型时此处的类型标注会编译报错。
 * 只校验前端依赖的字段，未声明的扩展字段原样保留（looseObject）。
 */
type ResourceWire = Pick<
  Resource,
  | "id"
  | "resource_type"
  | "model_folder"
  | "name"
  | "preview_image"
  | "debug_status"
  | "added_status"
  | "in_lineup"
  | "stage"
  | "stage_label"
  | "created_at"
  | "updated_at"
  | "notes"
  | "drop"
  | "official_db"
  | "tags"
  | "duplicate_issues"
> & {
  dbc: Record<string, unknown>;
  db: Record<string, unknown>;
};

type PaginatedResourcesWire = Pick<PaginatedResources, "total" | "page" | "page_size"> & {
  items: ResourceWire[];
};

const dropSpotSchema = z.looseObject({
  source: z.enum(["creature", "gameobject"]),
  entry: z.number().nullable(),
  instance: z.string().nullable(),
  boss: z.string().nullable(),
  rate: z.number().nullable(),
  set_lootid: z.boolean(),
});

const dropInfoSchema: z.ZodType<ResourceWire["drop"]> = z.looseObject({
  source: z.enum(["creature", "gameobject"]),
  entry: z.number().nullable(),
  instance: z.string().nullable(),
  boss: z.string().nullable(),
  rate: z.number().nullable(),
  set_lootid: z.boolean(),
  additional: z.array(dropSpotSchema),
});

const officialDbSchema: z.ZodType<ResourceWire["official_db"]> = z.looseObject({
  name: z.string().nullable(),
  spell_icon_name: z.string().nullable(),
  icon_name: z.string().nullable(),
  spell_wowhead_url: z.string().nullable(),
  item_wowhead_url: z.string().nullable(),
  npc_wowhead_url: z.string().nullable(),
});

export const resourceSchema: z.ZodType<ResourceWire> = z.looseObject({
  id: z.number(),
  resource_type: z.enum(["mount", "pet", "npc", "costume", "item"]),
  model_folder: z.string().nullable(),
  name: z.string(),
  preview_image: z.string().nullable(),
  debug_status: z.enum(["pending", "passed", "failed"]),
  added_status: z.enum(["not_added", "testing", "official"]),
  in_lineup: z.boolean(),
  stage: z.enum(["candidate", "testing", "shipped", "retired", "eliminated"]),
  stage_label: z.string(),
  created_at: z.string().nullable(),
  updated_at: z.string().nullable(),
  notes: z.string().nullable(),
  drop: dropInfoSchema,
  official_db: officialDbSchema,
  dbc: z.looseObject({
    creature_model_data: z.looseObject({}),
    creature_display_info: z.looseObject({}),
    spell: z.looseObject({}),
    item: z.looseObject({}),
  }),
  db: z.looseObject({
    creature_template: z.looseObject({}),
    creature_model_info: z.looseObject({}),
    item_template: z.looseObject({}),
  }),
  tags: z.array(z.string()),
  duplicate_issues: z.array(
    z.looseObject({
      field: z.string(),
      value: z.number(),
      resources: z.array(
        z.looseObject({
          id: z.number(),
          resource_type: z.string(),
          model_folder: z.string().nullable(),
          name: z.string().nullable(),
        }),
      ),
    }),
  ),
});

export const paginatedResourcesSchema: z.ZodType<PaginatedResourcesWire> = z.looseObject({
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
  items: z.array(resourceSchema),
});
