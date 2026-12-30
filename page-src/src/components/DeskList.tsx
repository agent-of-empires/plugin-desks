// The desks of All, which are sorted by dragging a desk's line, as aoe's sidebar sorts its rows. The order is the
// tabs' too (store.ts moveDesk).
import { closestCenter, DndContext, MouseSensor, TouchSensor, useSensor, useSensors, type DraggableSyntheticListeners } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import clsx from "clsx";
import type { ReactNode } from "react";
import type { DeskRow } from "../types";
import type { Desk } from "../useDesk";

/** What makes a desk's line its handle. */
export type Handle = DraggableSyntheticListeners;

interface ListProps {
  d: Desk;
  rows: DeskRow[];
  className?: string;
  itemClass?: string;
  children: (r: DeskRow, at: number, handle: Handle) => ReactNode;
}

function Item({ id, still, className, children }: { id: string; still: boolean; className?: string; children: (handle: Handle) => ReactNode }) {
  const { listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id, disabled: still });
  return (
    <li
      ref={setNodeRef}
      data-lifted={isDragging || undefined}
      style={transform ? { transform: `translateY(${transform.y}px)`, transition } : undefined}
      className={clsx(className, isDragging && "relative z-10 rounded-xl bg-page shadow-lg ring-2 ring-brand-500")}
    >
      {children(listeners)}
    </li>
  );
}

export function DeskList({ d, rows, className, itemClass, children }: ListProps) {
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 8 } }),
    // a finger that moves at once scrolls or swipes (swipe.ts)
    useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 8 } }),
  );
  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragEnd={({ active, over }) => over && void d.moveDesk(String(active.id), String(over.id))}
    >
      <SortableContext items={rows.map((r) => r.id)} strategy={verticalListSortingStrategy}>
        <ul aria-label="Desks" className={className}>
          {rows.map((r, at) => (
            <Item key={r.id} id={r.id} still={d.ro || rows.length < 2} className={itemClass}>
              {(handle) => children(r, at, handle)}
            </Item>
          ))}
        </ul>
      </SortableContext>
    </DndContext>
  );
}
