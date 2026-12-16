import type { Frame } from "./types";

/** What was packed, by desk: a body that did not change is not unpacked again at every poll. */
const had = new Map<string, { z: string; body: unknown }>();

/** A body the worker packed to fit aoe's 64 KiB (desk_core/state.py `pack`), as it was. */
async function unpack(id: string, z: string) {
  const last = had.get(id);
  if (last?.z === z) return last.body;
  const bytes = Uint8Array.from(atob(z), (c) => c.charCodeAt(0));
  const body: unknown = await new Response(new Response(bytes).body!.pipeThrough(new DecompressionStream("deflate"))).json();
  had.set(id, { z, body });
  return body;
}

/** The page's entry with every desk's body as it is. */
export async function unpacked(entry: unknown): Promise<unknown> {
  const { bodies } = (entry || {}) as Frame;
  if (!bodies) return entry;
  const all = Object.entries(bodies).map(async ([id, b]) => {
    const z = (b as { z?: unknown }).z;
    return [id, typeof z === "string" ? await unpack(id, z) : b];
  });
  return { ...(entry as Frame), bodies: Object.fromEntries(await Promise.all(all)) };
}
