import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { cx } from "./ui";

/**
 * Grid-based table with a sticky header and windowed rows (stays smooth at
 * thousands of rows). columns: [{ key, header, width, render(row), sortValue? , className }]
 */
export function VirtualTable({ rows, columns, rowKey, onRowClick, selected, sort, onSort, rowHeight = 40, label, renderRowEnd }) {
  const scroller = useRef(null);
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroller.current,
    estimateSize: () => rowHeight,
    overscan: 12,
  });
  const template = columns.map((c) => c.width || "minmax(0,1fr)").join(" ");

  return (
    <div ref={scroller} className="h-full overflow-auto" role="table" aria-label={label} aria-rowcount={rows.length + 1}>
      <div role="row" className="sticky top-0 z-10 grid border-b border-rule bg-canvas text-label text-ink-3" style={{ gridTemplateColumns: template }}>
        {columns.map((c) => (
          <div role="columnheader" key={c.key} className={cx("px-3 py-2 font-medium", c.className)} aria-sort={sort?.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : undefined}>
            {c.sortable && onSort ? (
              <button className="hover:text-ink" onClick={() => onSort(c.key)}>
                {c.header}
                {sort?.key === c.key && <span aria-hidden>{sort.dir === 1 ? " ↑" : " ↓"}</span>}
              </button>
            ) : (
              c.header
            )}
          </div>
        ))}
      </div>
      <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
        {virtual.getVirtualItems().map((v) => {
          const row = rows[v.index];
          const key = rowKey(row);
          return (
            <div
              role="row"
              key={key}
              aria-rowindex={v.index + 2}
              aria-selected={selected?.has?.(key) || undefined}
              onClick={onRowClick ? (e) => onRowClick(row, e) : undefined}
              className={cx(
                "absolute left-0 right-0 grid items-center border-b border-rule text-body",
                onRowClick && "cursor-pointer hover:bg-surface",
                selected?.has?.(key) && "bg-signal-soft/25",
              )}
              style={{ gridTemplateColumns: template, height: v.size, transform: `translateY(${v.start}px)` }}
            >
              {columns.map((c) => (
                <div role="cell" key={c.key} className={cx("min-w-0 truncate px-3", c.className)}>
                  {c.render(row)}
                </div>
              ))}
              {renderRowEnd?.(row)}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function useSorted(rows, sort, columns) {
  if (!sort) return rows;
  const col = columns.find((c) => c.key === sort.key);
  if (!col?.sortValue) return rows;
  return [...rows].sort((a, b) => {
    const x = col.sortValue(a);
    const y = col.sortValue(b);
    if (x == null) return 1;
    if (y == null) return -1;
    return (x > y ? 1 : x < y ? -1 : 0) * sort.dir;
  });
}
