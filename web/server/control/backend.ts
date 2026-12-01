import { env } from "cloudflare:workers";
import { requireLaptop } from "./laptop";
import { ControlError } from "./monitoring-service";

// Server-only bindings. A configured cloud backend takes precedence over the
// presenter's expiring laptop registration and never falls back on errors.
export async function requireBackend() {
  const bindings = env as unknown as {
    HOLYCOW_CLOUD_URL?: string;
    HOLYCOW_GATEWAY_TOKEN?: string;
  };
  const url = bindings.HOLYCOW_CLOUD_URL;
  const token = bindings.HOLYCOW_GATEWAY_TOKEN;
  if (!url && !token) return requireLaptop();
  try {
    const origin = new URL(url ?? "");
    if (origin.protocol !== "https:" || !origin.hostname.endsWith(".run.app") ||
        origin.username || origin.password || origin.port || origin.search ||
        origin.hash || origin.pathname !== "/" || !token ||
        !/^[A-Za-z0-9_-]{32,}$/.test(token)) throw new Error("Invalid configuration");
    return { url: origin.origin, token };
  } catch {
    throw new ControlError("BACKEND_NOT_CONFIGURED", "The cloud backend connection needs configuration.", 503);
  }
}
