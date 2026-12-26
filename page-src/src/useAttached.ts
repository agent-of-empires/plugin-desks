import { useSyncExternalStore } from "react";
import type { Files } from "./files";
import type { Attach } from "./sheet";

/** The box's files, and whether Send has to wait for them. */
export function useAttached(files: Files, box: string) {
  useSyncExternalStore(files.subscribe, files.version);
  const list = files.list(box);
  return { list, any: list.length > 0, waits: files.waits(box) };
}

const none = () => () => {};
/** Whether Send has to wait for a file of the box, which may take none. */
export function useWaits(attach?: Attach) {
  return useSyncExternalStore(attach?.files.subscribe ?? none, () => !!attach?.files.waits(attach.box));
}
/** Whether the box, which may take none, has files. */
export function useAny(attach?: Attach) {
  return useSyncExternalStore(attach?.files.subscribe ?? none, () => !!attach?.files.list(attach.box).length);
}
