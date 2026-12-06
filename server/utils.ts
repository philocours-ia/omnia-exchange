import crypto from "node:crypto";
import type { NextFunction, Request, Response } from "express";

export class HttpError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
    this.status = status;
    this.detail = detail;
  }
}

export function utcNow(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00");
}

export function utcNowZ(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function finiteNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function readTtl(name: string, defaultValue: number, minimum: number): number {
  const raw = process.env[name];
  if (!raw) return Math.max(minimum, defaultValue);
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed)) {
    console.warn(`Invalid ${name} value; using default=${defaultValue}`);
    return Math.max(minimum, defaultValue);
  }
  return Math.max(minimum, parsed);
}

export async function fetchWithTimeout(
  url: string,
  options: RequestInit & { timeoutMs?: number } = {},
): Promise<globalThis.Response> {
  const { timeoutMs = 12000, ...init } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, {
      ...init,
      redirect: init.redirect ?? "manual",
      signal: controller.signal,
    });
  } finally {
    clearTimeout(timer);
  }
}

export function timingSafeEqualStr(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b) return false;
  const bufA = Buffer.from(a, "utf8");
  const bufB = Buffer.from(b, "utf8");
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

export class SlidingWindowLimiter {
  private limit: number;
  private windowMs: number;
  private events = new Map<string, number[]>();
  private lastPrune = 0;

  constructor(limit: number, windowSeconds = 60) {
    this.limit = limit;
    this.windowMs = windowSeconds * 1000;
  }

  allow(key: string, now = Date.now()): boolean {
    if (now - this.lastPrune >= this.windowMs) {
      for (const [clientKey, list] of this.events.entries()) {
        if (list.length === 0 || now - list[list.length - 1] > this.windowMs) {
          this.events.delete(clientKey);
        }
      }
      this.lastPrune = now;
    }

    const list = this.events.get(key) ?? [];
    while (list.length > 0 && now - list[0] > this.windowMs) {
      list.shift();
    }
    if (list.length >= this.limit) {
      this.events.set(key, list);
      return false;
    }
    list.push(now);
    this.events.set(key, list);
    return true;
  }
}

export function asyncHandler(
  fn: (req: Request, res: Response, next: NextFunction) => Promise<void>,
) {
  return (req: Request, res: Response, next: NextFunction) => {
    fn(req, res, next).catch(next);
  };
}

export function clientKey(req: Request): string {
  const forwarded = String(req.headers["x-forwarded-for"] ?? "")
    .split(",")[0]
    .trim();
  const key = forwarded || req.ip || req.socket.remoteAddress || "unknown";
  return key.slice(0, 120);
}
