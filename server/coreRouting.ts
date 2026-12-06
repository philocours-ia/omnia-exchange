import { fetchWithTimeout, HttpError } from "./utils.js";

const CORE_AGENT_ID = "omnia-exchange";
const CORE_CONTEXT_PATH = "/api/v1/context";
const CORE_TIMEOUT_MS = 8000;

function isEnabled(): boolean {
  const val = (process.env.OMNIA_CORE_ROUTING_ENABLED ?? "").trim().toLowerCase();
  return ["1", "true", "yes", "on"].includes(val);
}

export function coreRoutingStatus(): Record<string, unknown> {
  const enabled = isEnabled();
  const required: Record<string, string> = {
    OMNIA_CORE_RUNTIME_URL: (process.env.OMNIA_CORE_RUNTIME_URL ?? "").trim(),
    OMNIA_CORE_RUNTIME_API_KEY: (process.env.OMNIA_CORE_RUNTIME_API_KEY ?? "").trim(),
    OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET: (
      process.env.OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET ?? ""
    ).trim(),
  };
  const missing = Object.entries(required)
    .filter(([, value]) => !value)
    .map(([name]) => name);
  const configured = missing.length === 0;
  return {
    enabled,
    configured: enabled ? configured : false,
    readiness: !enabled ? "disabled" : configured ? "configured" : "not_configured",
    mode: "server_side_context_delivery",
    agent_id: CORE_AGENT_ID,
    missing_configuration: enabled ? missing : [],
  };
}

function getCoreBaseUrl(): string {
  const value = (process.env.OMNIA_CORE_RUNTIME_URL ?? "").trim();
  try {
    const parsed = new URL(value);
    if (
      parsed.protocol !== "https:" ||
      !parsed.host ||
      parsed.username ||
      parsed.password ||
      parsed.search ||
      parsed.hash ||
      (parsed.pathname !== "" && parsed.pathname !== "/")
    ) {
      throw new Error("Invalid URL");
    }
    return value.replace(/\/+$/, "");
  } catch {
    throw new HttpError(503, {
      code: "CORE_ROUTE_MISCONFIGURED",
      message: "L'URL du routeur Core n'est pas configurée correctement.",
    });
  }
}

export interface CoreRouteResult {
  module_id: string;
  agent_id: string;
  confidence: number | null;
  core_context: Record<string, unknown>;
  active_skill_ids: string[];
}

export async function routeViaCore(message: string): Promise<CoreRouteResult | null> {
  if (!isEnabled()) return null;

  const status = coreRoutingStatus();
  if (!status.configured) {
    throw new HttpError(503, {
      code: "CORE_ROUTE_NOT_CONFIGURED",
      message: "Le routage OMNIA Guide Core n'est pas entièrement configuré.",
    });
  }

  const baseUrl = getCoreBaseUrl();
  const apiKey = (process.env.OMNIA_CORE_RUNTIME_API_KEY ?? "").trim();
  const bypassSecret = (process.env.OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET ?? "").trim();

  let response: globalThis.Response;
  try {
    response = await fetchWithTimeout(baseUrl + CORE_CONTEXT_PATH, {
      method: "POST",
      timeoutMs: CORE_TIMEOUT_MS,
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
        Accept: "application/json",
        "x-vercel-protection-bypass": bypassSecret,
      },
      body: JSON.stringify({ message, agentId: CORE_AGENT_ID }),
    });
  } catch {
    throw new HttpError(503, {
      code: "CORE_ROUTE_UNAVAILABLE",
      message: "Le routeur OMNIA Guide Core est momentanément indisponible.",
    });
  }

  if (response.status !== 200) {
    throw new HttpError(503, {
      code: "CORE_ROUTE_REJECTED",
      message: "Le routeur OMNIA Guide Core n'a pas accepté la demande.",
    });
  }

  let payload: Record<string, unknown> | null = null;
  try {
    const parsed = await response.json();
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      payload = parsed as Record<string, unknown>;
    }
  } catch {
    payload = null;
  }

  const route = payload?.route as Record<string, unknown> | undefined;
  const profile = payload?.profile as Record<string, unknown> | undefined;
  const rawSkills = payload?.skills;
  const rawKnowledge = payload?.knowledge;
  const execution = payload?.execution as Record<string, unknown> | undefined;

  if (
    !route ||
    typeof route !== "object" ||
    route.status !== "routed" ||
    route.agentId !== CORE_AGENT_ID ||
    route.moduleId !== "finance" ||
    !profile ||
    typeof profile !== "object" ||
    profile.id !== CORE_AGENT_ID ||
    !Array.isArray(rawSkills) ||
    !Array.isArray(rawKnowledge) ||
    !execution ||
    typeof execution !== "object" ||
    execution.mode !== "context_only" ||
    execution.toolsEnabled !== false
  ) {
    throw new HttpError(503, {
      code: "CORE_CONTEXT_MISMATCH",
      message: "Le Core n'a pas transmis un contexte valide pour OMNIA EXCHANGE.",
    });
  }

  const skills: Array<{ id: string; status: string; content: string }> = [];
  for (const item of rawSkills.slice(0, 10)) {
    if (!item || typeof item !== "object") continue;
    const rec = item as Record<string, unknown>;
    if (rec.status !== "ready") continue;
    if (typeof rec.id === "string" && typeof rec.content === "string") {
      skills.push({
        id: rec.id.slice(0, 120),
        status: "ready",
        content: rec.content.slice(0, 8000),
      });
    }
  }

  const knowledge = rawKnowledge
    .slice(0, 6)
    .filter((item): item is string => typeof item === "string")
    .map((item) => item.slice(0, 12000));

  const confidence = typeof route.confidence === "number" ? route.confidence : null;
  return {
    module_id: "finance",
    agent_id: CORE_AGENT_ID,
    confidence,
    core_context: {
      context_version: payload?.contextVersion ?? "unknown",
      profile: {
        id: profile.id,
        name: String(profile.name ?? "OMNIA EXCHANGE").slice(0, 120),
        purpose: String(profile.purpose ?? "").slice(0, 1000),
        behavior:
          profile.behavior && typeof profile.behavior === "object" ? profile.behavior : {},
        lifecycle: profile.lifecycle ?? null,
        runtime_loading: profile.runtimeLoading ?? null,
      },
      skills,
      knowledge,
      execution: { mode: "context_only", tools_enabled: false },
    },
    active_skill_ids: skills.map((s) => s.id),
  };
}
