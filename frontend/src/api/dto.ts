/**
 * Wire format, exactly as the API returns it.
 *
 * These use snake_case because that is correct for a Python and Pydantic
 * backend. They are never used directly in components. The mapping layer in
 * mappers.ts converts them into the camelCase domain types in types/api.ts.
 */

export type ComplianceStatusDto =
  | "COMPLIANT"
  | "NON_COMPLIANT"
  | "REVIEW_REQUIRED";

export type CheckReasonDto =
  | "SATISFIED"              // with COMPLIANT
  | "NOT_PROVIDED"           // NON_COMPLIANT, the field was left empty
  | "CONTRADICTED"           // NON_COMPLIANT, a value breaches a retrieved rule
  | "NO_EVIDENCE_RETRIEVED"  // REVIEW_REQUIRED, our retrieval found nothing
  | "INSUFFICIENT_INPUT"     // REVIEW_REQUIRED, the user can fix this
  | "NOT_YET_SUPPORTED";     // REVIEW_REQUIRED, a known gap on our side

export interface CitationDto {
  jurisdiction: string;
  standard: string;                    // "Standard 1.2.4" or "Schedule 15"
  clause: string | null;               // "1.2.4-7". NULL FOR EVERY SCHEDULE
  section_title: string | null;
  page_start: number | null;
  page_end: number | null;
  document_version: string | null;     // "March 2025 compilation"
  relevance_score: number | null;
}

export interface AnswerAnalysisDto {
  answer: string;
  citations: CitationDto[];
  insufficient_evidence: boolean;
}

export interface AnswerResponseDto {
  record_id: string;
  jurisdiction: string;
  analysis: AnswerAnalysisDto;
  plan: string;
  remaining_queries: number | null;
}

export interface ApiErrorDto {
  detail: { code: string; message: string };
}

export interface ComplianceCheckDto {
  item: string;
  status: ComplianceStatusDto;
  reason: CheckReasonDto;
  message: string;
  recommendation: string | null;
  citations: CitationDto[];
}

export interface ComplianceAnalysisResultDto {
  status: ComplianceStatusDto;
  summary: string;
  insufficient_evidence: boolean;
  checks: ComplianceCheckDto[];
}

export interface ComplianceResponseDto {
  record_id: string;
  jurisdiction: string;
  analysis: ComplianceAnalysisResultDto;
  plan: string;
  remaining_queries: number | null;
}

/** POST /compliance/analyse request body. The ten label fields plus jurisdiction and top_k. */
export interface LabelCheckRequestDto {
  jurisdiction: string;
  top_k: number;
  product_name: string;
  business_name_address: string;
  ingredient_list: string;
  allergen_declaration: string;
  nutrition_information: string;
  country_of_origin: string;
  storage_instructions: string;
  net_weight_volume: string;
  date_marking: string;
  lot_identification: string;
}

/** POST /compliance/claims request body. Response reuses ComplianceResponseDto. */
export interface ClaimsCheckRequestDto {
  jurisdiction: string;
  product_name: string;
  product_type: string;
  nutrition_info: string;
  claims: string[];
}

/** POST /compliance/ingredients request body. Response reuses ComplianceResponseDto. */
export interface IngredientsCheckRequestDto {
  jurisdiction: string;
  ingredient_list: string;
  product_name: string;
  allergen_declaration: string;
}

export type AccessRequestStatusDto =
  | "PENDING"
  | "APPROVED"
  | "PROVISIONED"
  | "REJECTED"
  | "FAILED";

/** POST /access-requests request body. Public, no token. */
export interface AccessRequestSubmissionDto {
  full_name: string;
  work_email: string;
  company: string;
}

/** POST /access-requests response. The wording is the backend's; never hardcode it. */
export interface AccessRequestSubmissionResponseDto {
  message: string;
}

/** POST /access-requests/{id}/reject request body. */
export interface RejectAccessRequestDto {
  reason: string;
}

/** GET /access-requests item, and the response of approve/reject. */
export interface AccessRequestDto {
  id: string;
  full_name: string;
  work_email: string;
  company: string;
  status: AccessRequestStatusDto;
  reviewed_by_user_id: string | null;
  cognito_username: string | null;
  failure_reason: string | null;
  created_at: string;
  reviewed_at: string | null;
  provisioned_at: string | null;
  updated_at: string;
}

export type UserRoleDto = "USER" | "ADMIN";

/** GET /compliance/me response. */
export interface CurrentUserDto {
  id: string;
  email: string;
  role: UserRoleDto;
  cognito_sub: string;
}

/**
 * POST /labelling/image response.
 *
 * The ten label fields exactly as they were printed on the photographed
 * label, and nothing else. Transcription only: there is no status, summary
 * or citation here, because nothing on this response has been checked
 * against the regulation, and no usage, because the backend persists that
 * rather than exposing it on the wire.
 */
export interface ExtractLabelResponseDto {
  product_name: string;
  business_name_address: string;
  ingredient_list: string;
  allergen_declaration: string;
  nutrition_information: string;
  country_of_origin: string;
  storage_instructions: string;
  net_weight_volume: string;
  date_marking: string;
  lot_identification: string;
}
