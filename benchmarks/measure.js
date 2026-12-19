// Each page measures one navigation. Do not force any extra faces to load.
const samples = new Map();
const observers = [];
for (const type of ["paint", "largest-contentful-paint", "layout-shift"]) {
  if (!globalThis.PerformanceObserver?.supportedEntryTypes?.includes(type)) continue;
  const entries = [];
  const observer = new PerformanceObserver(list => entries.push(...list.getEntries()));
  observer.observe({type, buffered: true});
  samples.set(type, entries);
  observers.push([observer, entries]);
}
performance.setResourceTimingBufferSize(2048);

function cls(entries) {
  if (!entries) return null;
  let first = -Infinity, last = -Infinity, score = 0, max = 0;
  for (const {startTime, value, hadRecentInput} of entries) {
    if (hadRecentInput) continue;
    if (startTime - last >= 1000 || startTime - first >= 5000) {
      first = startTime;
      score = 0;
    }
    last = startTime;
    score += value;
    max = Math.max(max, score);
  }
  return max;
}

async function measure() {
  const sample = document.getElementById("sample");
  sample.getBoundingClientRect();  // Resolve layout before reading the ready promise.
  await document.fonts.ready;
  const ready = performance.now();
  // Let the swap paint and buffered performance entries reach the observers.
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  await new Promise(resolve => setTimeout(resolve, 350));
  if (document.hidden) throw Error("Keep the benchmark tab visible");
  const faces = Array.from(document.fonts);
  const loaded = faces.filter(face => face.status === "loaded").length;
  if (!loaded || faces.some(face => ["loading", "error"].includes(face.status))) {
    throw Error("Missing, failed or unfinished font load");
  }
  for (const [observer, entries] of observers) {
    entries.push(...observer.takeRecords());
    observer.disconnect();
  }
  const text = document.createRange();
  text.selectNodeContents(sample);
  const resources = performance.getEntriesByType("resource")
    .filter(r => /\.(woff2|css)$/.test(r.name))
    .map(r => ({
      file: r.name.split("/").pop(), next_hop_protocol: r.nextHopProtocol || null,
      start_ms: r.startTime, end_ms: r.responseEnd,
      encoded_bytes: r.encodedBodySize ?? null, transfer_bytes: r.transferSize ?? null
    }));
  return {
    user_agent: navigator.userAgent,
    navigation_protocol: performance.getEntriesByType("navigation")[0]?.nextHopProtocol || null,
    viewport: [innerWidth, innerHeight, devicePixelRatio],
    fonts_ready_ms: ready,
    fcp_ms: samples.get("paint")?.find(p => p.name === "first-contentful-paint")?.startTime ?? null,
    lcp_ms: samples.get("largest-contentful-paint")?.at(-1)?.startTime ?? null,
    cls: cls(samples.get("layout-shift")),
    observed_ms: performance.now(),
    loaded_faces: loaded,
    height_px: sample.getBoundingClientRect().height,
    line_widths_px: Array.from(text.getClientRects(), rect => rect.width),
    resources
  };
}

addEventListener("DOMContentLoaded", async () => {
  let result;
  try {
    result = await measure();
  } catch (error) {
    result = {error: error.message};
  }
  const response = await fetch(location.pathname, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(result)
  });
  if (!response.ok) throw Error("Benchmark server rejected this sample");
  const {next} = await response.json();
  if (next) location.replace(next);
  else document.body.textContent = result.error || "測定が完了しました。結果はターミナルで確認できます。";
});
