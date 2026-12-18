import { useState } from "react";
import { Search } from "lucide-react";
import { useMpqDbcRecord } from "@/features/mpq/hooks/useMpqViewer";

const GROUP_SIZE = 25;

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return String(value);
}

interface MpqRecordDetailCardProps {
  archive: string;
  path: string;
  recordId: number;
}

/** MPQ 内 DBC 记录的字段详情卡：字段搜索 + 25 个/组折叠。 */
export function MpqRecordDetailCard({ archive, path, recordId }: MpqRecordDetailCardProps) {
  const [search, setSearch] = useState("");
  const { data, isLoading, isError } = useMpqDbcRecord(archive, path, recordId);

  const keyword = search.trim().toLowerCase();
  const fields = (data?.fields ?? []).filter(
    (field) =>
      !keyword ||
      field.name.toLowerCase().includes(keyword) ||
      formatValue(field.value).toLowerCase().includes(keyword),
  );
  const groups: (typeof fields)[] = [];
  for (let i = 0; i < fields.length; i += GROUP_SIZE) {
    groups.push(fields.slice(i, i + GROUP_SIZE));
  }

  return (
    <div className="card">
      <div className="card-header">
        <div className="min-w-0">
          <div className="card-title flex flex-wrap items-center gap-2">
            记录 <span className="font-mono">#{recordId}</span>
            {data && (
              <span className="badge badge-gray">
                第 {data.index} 行 · {data.fields.length} 个字段
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="card-body">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-tertiary" />
          <input
            type="text"
            className="form-input w-full pl-9"
            placeholder="搜索字段名 / 值..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {isLoading && <div className="py-8 text-center text-sm text-text-secondary">加载中...</div>}
        {isError && <div className="py-8 text-center text-sm text-danger">记录详情加载失败</div>}

        {data && (
          <div className="mt-3 max-h-[480px] space-y-2 overflow-y-auto">
            {groups.map((group, gi) => (
              <details key={gi} open={gi === 0}>
                <summary className="cursor-pointer select-none rounded px-1 py-1 text-xs font-semibold text-text-secondary hover:text-text-primary">
                  字段 {gi * GROUP_SIZE + 1}–{gi * GROUP_SIZE + group.length}
                </summary>
                <div className="mt-1 space-y-px">
                  {group.map((field) => (
                    <div
                      key={field.name}
                      className="flex flex-col gap-1 rounded px-2 py-1.5 odd:bg-white/[0.02] sm:flex-row sm:items-start sm:justify-between sm:gap-3"
                    >
                      <span className="min-w-0 shrink-0 font-mono text-xs text-text-primary">
                        {field.name}
                        <span className="ml-1.5 text-[10px] font-normal text-text-tertiary">
                          {field.type}
                        </span>
                      </span>
                      <span
                        className="min-w-0 break-all text-left font-mono text-xs text-text-secondary sm:text-right"
                        title={formatValue(field.value)}
                      >
                        {formatValue(field.value)}
                      </span>
                    </div>
                  ))}
                </div>
              </details>
            ))}
            {fields.length === 0 && (
              <div className="py-6 text-center text-xs text-text-tertiary">无匹配字段</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
