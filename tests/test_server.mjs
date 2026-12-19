import assert from "node:assert/strict";
import test from "node:test";
import { hasBrotliToken, pacer } from "../benchmarks/server.mjs";

test("Brotli detection matches complete tokens with optional whitespace", () => {
  for (const header of ["br", "gzip, deflate, br, zstd", "gzip,\tBR  ", " br ,gzip"]) {
    assert.equal(hasBrotliToken(header), true, header);
  }
});

test("Brotli detection skips missing, unrelated and disabled encodings", () => {
  for (const header of [undefined, "", "gzip, deflate", "xbr, br2", "gzip, br;q=0"]) {
    assert.equal(hasBrotliToken(header), false, header);
  }
});

test("multiplexed streams share one bandwidth budget after parallel delays", async () => {
  const waits = [];
  const send = pacer(50, 8, () => 0, async ms => waits.push(ms));
  let bytes = 0;
  const sink = { write(chunk) { bytes += chunk.length; return true; }, end() {} };
  await Promise.all([send(sink, Buffer.alloc(1000)), send(sink, Buffer.alloc(500))]);
  assert.deepEqual(waits, [50, 50, 1000, 1500]);
  assert.equal(bytes, 1500);
});

test("unlimited bandwidth sends a single complete response", async () => {
  const body = Buffer.alloc(50000);
  let result;
  await pacer(0, 0)({ end(data) { result = data; } }, body);
  assert.equal(result, body);
});
