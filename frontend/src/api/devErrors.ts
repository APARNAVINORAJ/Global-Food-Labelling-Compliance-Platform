/**
 * Dev-only error harness.
 *
 * Producing the eight structured error codes for real needs the backend in a
 * real failure state, which isn't something to fake in production. This lets
 * `?devError=CODE` on any page URL make the next request fail with a canned
 * response instead, so client.ts's real error handling path (parseError,
 * ApiError, the 401 token clearing) runs against it exactly as it would
 * against the real API.
 *
 * Only ever imported from inside an `import.meta.env.DEV` branch in
 * client.ts, so this module and the strings below never reach a production
 * bundle.
 */

export interface DevErrorResponse {
  status: number;
  body: unknown;
}

const DEV_ERRORS: Record<string, DevErrorResponse> = {
  UNAUTHENTICATED: {
    status: 401,
    body: { detail: { code: "UNAUTHENTICATED", message: "Sign in to use the assistant." } },
  },
  TOKEN_EXPIRED: {
    status: 401,
    body: { detail: { code: "TOKEN_EXPIRED", message: "Your session has expired." } },
  },
  USER_INACTIVE: {
    status: 403,
    body: { detail: { code: "USER_INACTIVE", message: "This account is inactive." } },
  },
  QUOTA_EXCEEDED: {
    status: 402,
    body: { detail: { code: "QUOTA_EXCEEDED", message: "Free plan limit reached." } },
  },
  INVALID_REQUEST: {
    status: 422,
    body: { detail: { code: "INVALID_REQUEST", message: "One of the submitted fields is invalid." } },
  },
  MODEL_UNAVAILABLE: {
    status: 502,
    body: { detail: { code: "MODEL_UNAVAILABLE", message: "The language model is temporarily unavailable." } },
  },
  RETRIEVAL_UNAVAILABLE: {
    status: 503,
    body: { detail: { code: "RETRIEVAL_UNAVAILABLE", message: "Retrieval is temporarily unavailable." } },
  },
  DATABASE_UNAVAILABLE: {
    status: 503,
    body: { detail: { code: "DATABASE_UNAVAILABLE", message: "The database is temporarily unavailable." } },
  },
  // Not a real code: exercises the "unknown code falls back to a generic
  // message" path.
  UNKNOWN_CODE: {
    status: 500,
    body: { detail: { code: "SOMETHING_NEW", message: "An unrecognised error occurred." } },
  },
  // What FastAPI emits by default, rather than the structured shape. Must
  // not throw while parsing.
  PLAIN_STRING: {
    status: 500,
    body: { detail: "Internal Server Error" },
  },
};

// Read once, when this module is first (dynamically) imported.
const requestedCode =
  typeof window !== "undefined"
    ? new URLSearchParams(window.location.search).get("devError")
    : null;

const active: DevErrorResponse | null =
  requestedCode && requestedCode in DEV_ERRORS ? DEV_ERRORS[requestedCode] : null;

/** The canned response `?devError=CODE` asked for, or null if unset/unrecognised. */
export function getDevError(): DevErrorResponse | null {
  return active;
}
