// The same origin, cache policy and shared byte budget serve both protocols.
// Only the Python driver supplies filesystem paths and selects the next visit.
import { once } from "node:events";
import { readFileSync } from "node:fs";
import { createServer as http } from "node:http";
import { createSecureServer as http2 } from "node:http2";
import { createServer as https } from "node:https";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { setTimeout as sleep } from "node:timers/promises";
import { brotliCompressSync, constants } from "node:zlib";

export function pacer(latency, kbps, now = () => performance.now(), pause = sleep) {
  let available = 0;
  return async (response, body) => {
    if (latency) await pause(latency);
    if (!kbps) return response.end(body);
    for (let start = 0; start < body.length; start += 8192) {
      const chunk = body.subarray(start, start + 8192);
      const time = now();
      available = Math.max(time, available) + chunk.length * 8 / kbps;
      await pause(available - time);
      if (response.destroyed) return;
      if (!response.write(chunk)) {
        await once(response, "drain", { signal: AbortSignal.timeout(30000) });
      }
    }
    response.end();
  };
}

// Match an explicit, unweighted Brotli token in the browser's Accept-Encoding list.
export function hasBrotliToken(acceptEncoding = "") {
  return acceptEncoding.split(",").some(token => token.trim().toLowerCase() === "br");
}

function preload({ directory, files }) {
  const assets = new Map();
  const body = readFileSync(join(directory, "variable.css"));
  const br = brotliCompressSync(body, { params: { [constants.BROTLI_PARAM_QUALITY]: 5 } });
  assets.set("variable.css", { body, br, type: "text/css" });
  for (const file of files) {
    if (!/^w\/[0-9]+\.woff2$/.test(file)) throw Error("Invalid WOFF2 path");
    assets.set(file, { body: readFileSync(join(directory, file)), type: "font/woff2" });
  }
  return assets;
}

const emit = value => process.stdout.write(JSON.stringify(value) + "\n");

async function readReport(request) {
  const chunks = [];
  let bytes = 0;
  for await (const chunk of request) {
    bytes += chunk.length;
    if (bytes > 2_000_000) return null;
    chunks.push(chunk);
  }
  try {
    const data = JSON.parse(Buffer.concat(chunks).toString());
    if (data && typeof data === "object" && !Array.isArray(data)) return data;
  } catch { /* Rejected below. */ }
  return null;
}

export async function serve(config, commands) {
  const { protocol, cert, key, bundles, latency, kbps } = config;
  const assets = new Map(Object.entries(bundles).map(([name, info]) => [name, preload(info)]));
  const send = pacer(latency, kbps);
  const tls = cert && { cert: readFileSync(cert), key: readFileSync(key) };
  const server = protocol === "h2"
    ? http2({ ...tls, allowHTTP1: false })
    : tls ? https({ ...tls, ALPNProtocols: ["http/1.1"] }) : http();
  const connections = new WeakMap();
  let counter = 0;
  let visit = config.first;
  let sent = [];
  let reporting = false;
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const host = "127.0.0.1:" + server.address().port;
  const origin = (tls ? "https://" : "http://") + host;

  async function handle(req, res) {
    const h2 = req.httpVersionMajor === 2;
    const socket = h2 ? req.stream.session.socket : req.socket;
    const actual = h2 ? "h2" : "http/" + req.httpVersion;
    if (actual !== protocol || (tls && socket.alpnProtocol !== protocol)) {
      throw Error("Unexpected HTTP protocol");
    }
    if ((h2 ? req.headers[":authority"] : req.headers.host) !== host) {
      return res.writeHead(403).end();
    }
    res.setHeader("cache-control", "no-store");
    res.setHeader("x-content-type-options", "nosniff");
    if (req.method === "POST") {
      if (reporting || req.url !== visit.path || req.headers.origin !== origin ||
          req.headers["content-type"]?.split(";")[0].trim() !== "application/json") {
        return res.writeHead(403).end();
      }
      reporting = true;
      const result = await readReport(req);
      if (!result) {
        reporting = false;
        return res.writeHead(400).end();
      }
      emit({ result, sent, protocol: actual });
      const { value } = await commands.next();
      visit = JSON.parse(value);
      sent = [];
      reporting = false;
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify({ next: visit?.path ?? null }), () => {
        if (!visit) emit({ finished: true });
      });
      return;
    }
    if (req.method !== "GET" || !visit) return res.writeHead(404).end();
    if (req.url === visit.path) {
      res.setHeader("content-type", "text/html; charset=utf-8");
      res.setHeader("content-security-policy",
        "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'unsafe-inline'; " +
        "font-src 'self'; img-src data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'");
      return res.end(visit.html);
    }
    if (!req.url.startsWith(visit.prefix)) return res.writeHead(404).end();
    const file = req.url.slice(visit.prefix.length);
    const asset = assets.get(visit.bundle).get(file);
    if (!asset) return res.writeHead(404).end();
    const useBr = asset.br && hasBrotliToken(req.headers["accept-encoding"]);
    const body = useBr ? asset.br : asset.body;
    if (asset.br) res.setHeader("vary", "Accept-Encoding");
    if (useBr) res.setHeader("content-encoding", "br");
    res.setHeader("content-type", asset.type);
    res.setHeader("content-length", body.length);
    res.setHeader("cache-control", "public,max-age=3600,immutable");
    const connection = h2 ? req.stream.session : socket;
    if (!connections.has(connection)) connections.set(connection, ++counter);
    sent.push({ file, bytes: body.length, connection: connections.get(connection) });
    await send(res, body);
  }

  server.on("request", (req, res) => {
    handle(req, res).catch(error => {
      console.error("Benchmark server failed:", error.name);
      process.exit(1);
    });
  });
  emit({ origin });
}

if (import.meta.main) {
  const commands = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
  await serve(JSON.parse((await commands.next()).value), commands);
}
