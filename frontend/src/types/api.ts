/**
 * Shared API contract for the regulatory compliance assistant.
 *
 * Every compliance feature (ingredient check, label check, nutrition claims)
 * returns a ComplianceResponse. Plain-English questions return an
 * AnswerResponse. Both are grounded by Citation objects produced by
 * retrieval against the regulatory corpus.
 */

/** Jurisdictions the assistant can evaluate compliance against. */
export type Jurisdiction = "FSANZ" | "FDA" | "EFSA";

/** Metadata for a jurisdiction, used to populate the selector UI. */
export interface JurisdictionOption {
  code: Jurisdiction;
  label: string;
  region: string;
}

/**
 * Ordered list of supported jurisdictions for the jurisdiction selector.
 *
 * FDA and EFSA are deliberately not listed here: the checking pipeline only
 * implements FSANZ today, and offering a jurisdiction that silently returns
 * FSANZ answers is worse than not offering it. Add them back only once they
 * are actually implemented - the `Jurisdiction` union above already accepts
 * them, since the backend contract does; this array is just what the UI
 * currently offers.
 */
export const JURISDICTIONS: JurisdictionOption[] = [
  {
    code: "FSANZ",
    label: "FSANZ",
    region: "Australia / New Zealand",
  },
];

/** Outcome of an individual compliance check. */
export type CheckStatus = "COMPLIANT" | "NON_COMPLIANT" | "REVIEW_REQUIRED";

/**
 * Why a check landed on its status. The old `WARNING` collapsed three
 * different situations into one word: retrieval finding nothing (our
 * failure), the user not supplying enough (their fix), and a check we do
 * not support yet (our known gap). The UI must render these differently.
 */
export type CheckReason =
  | "SATISFIED"
  | "NOT_PROVIDED"
  | "CONTRADICTED"
  | "NO_EVIDENCE_RETRIEVED"
  | "INSUFFICIENT_INPUT"
  | "NOT_YET_SUPPORTED";

/**
 * A citation grounding a check result or answer in a specific piece of
 * regulatory text, retrieved from the corpus. `standard` is required
 * because every citation must originate from retrieval, never invented.
 */
export interface Citation {
  jurisdiction: Jurisdiction;
  standard: string;
  clause?: string;
  section?: string;
  pageStart?: number;
  pageEnd?: number;
  documentVersion?: string;
  relevanceScore?: number;
}

/** A single item evaluated as part of a compliance check. */
export interface ComplianceCheck {
  item: string;
  status: CheckStatus;
  reason: CheckReason;
  message: string;
  citations: Citation[];
  recommendation?: string;
}

/**
 * Response returned by compliance-checking features (ingredient check,
 * label check, nutrition claims).
 */
export interface ComplianceResponse {
  recordId: string;
  jurisdiction: Jurisdiction;
  overallStatus: CheckStatus;
  summary: string;
  checks: ComplianceCheck[];
  /**
   * True when the regulatory corpus does not contain enough information to
   * answer with confidence. The system reports this explicitly rather than
   * guessing.
   */
  insufficientEvidence: boolean;
  plan: string;
  remainingQueries: number | null;
}

/** Where a request to join the assistant stands in the admin approval flow. */
export type AccessRequestStatus =
  | "PENDING"
  | "APPROVED"
  | "PROVISIONED"
  | "REJECTED"
  | "FAILED";

/** A request for access, as an administrator reviews it. */
export interface AccessRequest {
  id: string;
  fullName: string;
  workEmail: string;
  company: string;
  status: AccessRequestStatus;
  reviewedByUserId?: string;
  cognitoUsername?: string;
  failureReason?: string;
  createdAt: Date;
  reviewedAt?: Date;
  provisionedAt?: Date;
  updatedAt: Date;
}

/** ADMIN can review access requests; USER cannot. */
export type UserRole = "USER" | "ADMIN";

/** The signed in user, for deciding what the UI shows them. */
export interface CurrentUser {
  id: string;
  email: string;
  role: UserRole;
  cognitoSub: string;
}

/** Response returned by the plain-English "Ask a question" feature. */
export interface AnswerResponse {
  recordId: string;
  jurisdiction: Jurisdiction;
  answer: string;
  citations: Citation[];
  insufficientEvidence: boolean;
  plan: string;
  remainingQueries: number | null;
}
