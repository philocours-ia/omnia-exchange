import { fetchWithTimeout, finiteNumber, readTtl } from "./utils.js";

const FRANKFURTER_RATE_API = "https://api.frankfurter.dev/v2/rate/USD/MGA";
const FX_CACHE_TTL_MS = readTtl("FX_CACHE_TTL_SECONDS", 21600, 300) * 1000;

export interface FxReference {
  rate: number;
  date: string | null;
  provider: string;
  source: string;
}

let fxCache: { expiresAt: number; value: FxReference } | null = null;
let fxInFlight: Promise<FxReference> | null = null;

async function fetchFxOnce(snapshotDate?: string): Promise<FxReference> {
  const attempts: Array<{ params: Record<string, string>; provider: string }> = snapshotDate
    ? [
        { params: { providers: "BFM", date: snapshotDate }, provider: "BFM" },
        { params: { date: snapshotDate }, provider: "Frankfurter blend" },
      ]
    : [
        { params: { providers: "BFM" }, provider: "BFM" },
        { params: {}, provider: "Frankfurter blend" },
      ];

  for (const attempt of attempts) {
    try {
      const qs = new URLSearchParams(attempt.params).toString();
      const url = qs ? `${FRANKFURTER_RATE_API}?${qs}` : FRANKFURTER_RATE_API;
      const response = await fetchWithTimeout(url, { timeoutMs: 10000 });
      if (!response.ok) continue;
      const payload = (await response.json()) as Record<string, unknown> | null;
      if (!payload || typeof payload !== "object") continue;
      const rate = finiteNumber(payload.rate);
      if (rate === null || rate <= 0) continue;
      const rateDate = typeof payload.date === "string" ? payload.date : null;
      return {
        rate,
        date: rateDate,
        provider: attempt.provider,
        source: "Frankfurter",
      };
    } catch {
      continue;
    }
  }
  throw new Error("USD/MGA reference rate unavailable");
}

export async function getUsdMgaReference(snapshotDate?: string): Promise<FxReference> {
  if (snapshotDate) {
    return fetchFxOnce(snapshotDate);
  }
  const now = Date.now();
  if (fxCache && now < fxCache.expiresAt) {
    return fxCache.value;
  }
  if (!fxInFlight) {
    fxInFlight = fetchFxOnce()
      .then((value) => {
        fxCache = { expiresAt: Date.now() + FX_CACHE_TTL_MS, value };
        return value;
      })
      .finally(() => {
        fxInFlight = null;
      });
  }
  return fxInFlight;
}

export async function safeUsdMgaReference(): Promise<FxReference | null> {
  try {
    return await getUsdMgaReference();
  } catch {
    console.warn("USD/MGA reference unavailable");
    return null;
  }
}
