/**
 * API client.
 *
 * Every request path is appended to VITE_API_URL, which must include the
 * /api prefix in both development (cross origin: Vite on 5173, FastAPI on
 * 8000) and production (same origin, but still under /api, not the root).
 * Responses are mapped at this boundary, so nothing downstream sees the wire
 * format.
 */
import type {
  AccessRequestDto,
  AccessRequestSubmissionDto,
  AccessRequestSubmissionResponseDto,
  AnswerResponseDto,
  ApiErrorDto,
  ClaimsCheckRequestDto,
  ComplianceResponseDto,
  CurrentUserDto,
  ExtractLabelResponseDto,
  IngredientsCheckRequestDto,
  LabelCheckRequestDto,
} from "./dto";
import { attemptRefresh, clearToken, getToken } from "./auth";
import {
  toAccessRequest,
  toAnswerResult,
  toComplianceResult,
  toCurrentUser,
  toExtractedLabel,
  type AnswerResult,
  type ComplianceResult,
  type ExtractedLabel,
} from "./mappers";
import type { AccessRequest, AccessRequestStatus, CurrentUser, Jurisdiction } from "../types/api";

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

/** The ten label fields, keyed exactly as the API declares them. */
export type LabelFields = Omit<LabelCheckRequestDto, "jurisdiction" | "top_k">;

/** Product info, panel and selected claim keys, keyed as the API declares them. */
export type ClaimsFields = Omit<ClaimsCheckRequestDto, "jurisdiction">;

/** The ingredient list, keyed as the API declares it. */
export type IngredientsFields = Omit<IngredientsCheckRequestDto, "jurisdiction">;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function parseError(response: Response): Promise<{ code: string; message: string }> {
  const fallback = { code: "UNKNOWN", message: `Request failed with status ${response.status}` };
  try {
    const body = (await response.json()) as ApiErrorDto | string;
    // The development API may still emit a plain FastAPI default body
    // ({"detail": "..."}) rather than the structured shape in places, and
    // that must not throw here, only fall back to a generic message.
    if (body && typeof body === "object" && body.detail && typeof body.detail === "object") {
      const { code, message } = body.detail;
      if (code) return { code, message: message ?? fallback.message };
    }
  } catch {
    // fall through to the generic message
  }
  return fallback;
}

interface RequestOptions extends RequestInit {
  /** Every request carries the bearer token. Defaults to true. */
  auth?: boolean;
}

/**
 * The real fetch, or a canned failure from the dev-only error harness. The
 * `import.meta.env.DEV` guard and the dynamic import both matter: Vite
 * inlines DEV as `false` in a production build and strips the branch, so
 * devErrors.ts is never part of that bundle.
 */
async function fetchResponse(
  path: string,
  init: RequestInit,
  headers: Headers
): Promise<Response> {
  if (import.meta.env.DEV) {
    const { getDevError } = await import("./devErrors");
    const devError = getDevError();
    if (devError) {
      return new Response(JSON.stringify(devError.body), {
        status: devError.status,
        headers: { "Content-Type": "application/json" },
      });
    }
  }
  return fetch(`${BASE_URL}${path}`, { ...init, headers });
}

async function performRequest(path: string, options: RequestOptions): Promise<Response> {
  const { auth = true, headers, ...rest } = options;

  const finalHeaders = new Headers(headers);
  if (auth) {
    const token = getToken();
    if (token) finalHeaders.set("Authorization", `Bearer ${token}`);
  }

  return fetchResponse(path, rest, finalHeaders);
}

/**
 * `isRetry` is only ever set by the recursive call below, and that call
 * always passes `true`, so the refresh-and-retry branch can never be
 * entered twice for the same original request: exactly one retry.
 */
async function request<T>(path: string, options: RequestOptions = {}, isRetry = false): Promise<T> {
  const response = await performRequest(path, options);

  if (!response.ok) {
    const { code, message } = await parseError(response);

    if (response.status === 401) {
      if (!isRetry && code === "TOKEN_EXPIRED") {
        // getToken() inside the retried performRequest picks up whatever
        // attemptRefresh just stored, so the replay carries the new token.
        const refreshed = await attemptRefresh();
        if (refreshed) {
          return request<T>(path, options, true);
        }
      }
      // Either the refresh failed, or this is the retry's own 401 (the new
      // token was rejected too, or some other 401 code) - either way there
      // is no more to try, so sign out.
      clearToken();
    }

    throw new ApiError(message, response.status, code);
  }

  return (await response.json()) as T;
}

export async function askQuestion(
  question: string,
  jurisdiction: Jurisdiction,
  signal?: AbortSignal
): Promise<AnswerResult> {
  const dto = await request<AnswerResponseDto>("/chat/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, jurisdiction }),
    signal,
  });

  return toAnswerResult(dto);
}

export async function checkLabel(
  fields: LabelFields,
  jurisdiction: Jurisdiction,
  signal?: AbortSignal,
  topK = 3
): Promise<ComplianceResult> {
  const dto = await request<ComplianceResponseDto>("/compliance/analyse", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jurisdiction, top_k: topK, ...fields }),
    signal,
  });

  return toComplianceResult(dto);
}

export async function checkClaims(
  fields: ClaimsFields,
  jurisdiction: Jurisdiction,
  signal?: AbortSignal
): Promise<ComplianceResult> {
  const dto = await request<ComplianceResponseDto>("/compliance/claims", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jurisdiction, ...fields }),
    signal,
  });

  return toComplianceResult(dto);
}

export async function checkIngredients(
  fields: IngredientsFields,
  jurisdiction: Jurisdiction,
  signal?: AbortSignal
): Promise<ComplianceResult> {
  const dto = await request<ComplianceResponseDto>("/compliance/ingredients", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ jurisdiction, ...fields }),
    signal,
  });

  return toComplianceResult(dto);
}

/**
 * Read the ten label fields off a photograph of a label.
 *
 * Extraction only. The response carries no compliance outcome: the values are
 * put into the form for the user to correct, and checkLabel is what actually
 * checks them against the regulation.
 */
export async function extractLabel(
  file: File,
  signal?: AbortSignal
): Promise<ExtractedLabel> {
  const body = new FormData();
  body.append("file", file);

  // No Content-Type header: the browser sets it, with the multipart boundary.
  const dto = await request<ExtractLabelResponseDto>("/labelling/image", {
    method: "POST",
    body,
    signal,
  });

  return toExtractedLabel(dto);
}

/**
 * Submit a request for access. Public: this must not carry a bearer token,
 * since whoever is filling this in has no account yet. Returns the server's
 * own wording for the confirmation, which is what gets shown, never a
 * hardcoded message of our own.
 */
export async function submitAccessRequest(
  fields: AccessRequestSubmissionDto,
  signal?: AbortSignal
): Promise<string> {
  const dto = await request<AccessRequestSubmissionResponseDto>("/access-requests", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
    auth: false,
    signal,
  });

  return dto.message;
}

/** Administrator only. `status` omitted lists every request regardless of status. */
export async function listAccessRequests(
  status?: AccessRequestStatus,
  signal?: AbortSignal
): Promise<AccessRequest[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  const dtos = await request<AccessRequestDto[]>(`/access-requests${query}`, { signal });
  return dtos.map(toAccessRequest);
}

/** Administrator only. Returns the updated record. */
export async function approveAccessRequest(
  id: string,
  signal?: AbortSignal
): Promise<AccessRequest> {
  const dto = await request<AccessRequestDto>(`/access-requests/${encodeURIComponent(id)}/approve`, {
    method: "POST",
    signal,
  });
  return toAccessRequest(dto);
}

/** Administrator only. `reason` is required; callers must not send an empty string. */
export async function rejectAccessRequest(
  id: string,
  reason: string,
  signal?: AbortSignal
): Promise<AccessRequest> {
  const dto = await request<AccessRequestDto>(`/access-requests/${encodeURIComponent(id)}/reject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
    signal,
  });
  return toAccessRequest(dto);
}

/** The signed in user, used to decide whether to show administrator features. */
export async function getCurrentUser(signal?: AbortSignal): Promise<CurrentUser> {
  const dto = await request<CurrentUserDto>("/compliance/me", { signal });
  return toCurrentUser(dto);
}
