import { z } from "zod";

/**
 * 资源接口响应的运行时校验。字段与 shared/types.ts 的 Resource 镜像、
 * 后端 app/schemas/resource.py 对齐；未声明的扩展字段原样保留（looseObject）。
 */
const dropInfoSchema = z.looseObject({
  entry: z.number().nullable(),
  instance: z.string().nullable(),
  boss: z.string().nullable(),
  rate: z.number().nullable(),
});

const officialDbSchema = z.looseObject({
  name: z.string().nullable(),
  spell_icon_name: z.string().nullable(),
  icon_name: z.string().nullable(),
  spell_wowhead_url: z.string().nullable(),
  item_wowhead_url: z.string().nullable(),
  npc_wowhead_url: z.string().nullable(),
});

export const resourceSchema = z.looseObject({
  id: z.number(),
  resource_type: z.enum(["mount", "pet", "npc"]),
  model_folder: z.string(),
  name: z.string(),
  preview_image: z.string().nullable(),
  debug_status: z.enum(["pending", "passed", "failed"]),
  added_status: z.enum(["not_added", "testing", "official"]),
  in_lineup: z.boolean(),
  stage: z.enum(["candidate", "testing", "shipped", "retired", "eliminated"]),
  stage_label: z.string(),
  created_at: z.string().nullable(),
  updated_at: z.string().nullable(),
  notes: z.string().nullable().optional(),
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
  tags: z.array(z.string()).optional(),
  duplicate_issues: z
    .array(
      z.looseObject({
        field: z.string(),
        value: z.number(),
        resources: z.array(
          z.looseObject({
            id: z.number(),
            resource_type: z.enum(["mount", "pet", "npc"]),
            model_folder: z.string(),
            name: z.string().nullable(),
          }),
        ),
      }),
    )
    .optional(),
});

export const paginatedResourcesSchema = z.looseObject({
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
  items: z.array(resourceSchema),
});
