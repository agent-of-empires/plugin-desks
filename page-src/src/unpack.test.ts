import { deflateSync } from "node:zlib";
import { expect, it } from "vitest";
import { unpacked } from "./unpack";

const pack = (o: unknown) => ({ z: deflateSync(JSON.stringify(o)).toString("base64") });

it("gives every desk's body as it was, packed or not", async () => {
  const body = { v: 1, items: [{ key: "w1", title: "Café — “quoted” 🚀" }] };
  const entry = { v: 1, viewed: ["build"], bodies: { build: pack(body), review: body } };
  const out = (await unpacked(entry)) as typeof entry;
  expect(out).toEqual({ ...entry, bodies: { build: body, review: body } });
  // one that did not change is the same object, so nothing is drawn again
  expect(((await unpacked(entry)) as typeof entry).bodies.build).toBe(out.bodies.build);
  expect(((await unpacked({ bodies: { build: pack({ v: 2 }) } })) as typeof entry).bodies.build).toEqual({ v: 2 });
});

it("leaves an entry without bodies alone", async () => {
  expect(await unpacked(undefined)).toBeUndefined();
  expect(await unpacked({ bogus: true })).toEqual({ bogus: true });
});
