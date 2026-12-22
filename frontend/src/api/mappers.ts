/**
 * Mapping layer at the API boundary.
 *
 * The backend keeps snake_case, the frontend keeps camelCase, and neither side
 * adapts to the other. Conversion happens here and nowhere else, so a field
 * rename on the API is a change to one file rather than to every component.
 */
import type {
  AccessRequestDto,
  AnswerResponseDto,
  CitationDto,
  ComplianceCheckDto,
  ComplianceResponseDto,
  CurrentUserDto,
  ExtractLabelResponseDto,
  LabelCheckRequestDto,
} from "./dto";
import type {
  AccessRequest,
  CheckReason,
  CheckStatus,
  Citation,
  ComplianceCheck,
  ComplianceResponse,
  CurrentUser,
  Jurisdiction,
} from "../types/api";

export interface AnswerResult {
  recordId: string;
  jurisdiction: Jurisdiction;
  answer: string;
  citations: Citation[];
  insufficientEvidence: boolean;
  plan: string;
  remainingQueries: number | null;
}

export function toCitation(dto: CitationDto): Citation {
  return {
    jurisdiction: dto.jurisdiction as Jurisdiction,
    standard: dto.standard,
    clause: dto.clause ?? undefined,
    section: dto.section_title ?? undefined,
    pageStart: dto.page_start ?? undefined,
    pageEnd: dto.page_end ?? undefined,
    documentVersion: dto.document_version ?? undefined,
    relevanceScore: dto.relevance_score ?? undefined,
  };
}

export function toAnswerResult(dto: AnswerResponseDto): AnswerResult {
  return {
    recordId: dto.record_id,
    jurisdiction: dto.jurisdiction as Jurisdiction,
    answer: dto.analysis.answer,
    citations: dto.analysis.citations.map(toCitation),
    insufficientEvidence: dto.analysis.insufficient_evidence,
    plan: dto.plan,
    remainingQueries: dto.remaining_queries,
  };
}

export type ComplianceResult = ComplianceResponse;

export function toComplianceCheck(dto: ComplianceCheckDto): ComplianceCheck {
  return {
    item: dto.item,
    status: dto.status as CheckStatus,
    reason: dto.reason as CheckReason,
    message: dto.message,
    citations: dto.citations.map(toCitation),
    recommendation: dto.recommendation ?? undefined,
  };
}

export function toComplianceResult(dto: ComplianceResponseDto): ComplianceResult {
  const checks = dto.analysis.checks.map(toComplianceCheck);
  return {
    recordId: dto.record_id,
    jurisdiction: dto.jurisdiction as Jurisdiction,
    overallStatus: dto.analysis.status as CheckStatus,
    summary: dto.analysis.summary,
    checks,
    insufficientEvidence: dto.analysis.insufficient_evidence,
    plan: dto.plan,
    remainingQueries: dto.remaining_queries,
  };
}

export function toAccessRequest(dto: AccessRequestDto): AccessRequest {
  return {
    id: dto.id,
    fullName: dto.full_name,
    workEmail: dto.work_email,
    company: dto.company,
    status: dto.status,
    reviewedByUserId: dto.reviewed_by_user_id ?? undefined,
    cognitoUsername: dto.cognito_username ?? undefined,
    failureReason: dto.failure_reason ?? undefined,
    // Parsed here so components never handle raw ISO strings.
    createdAt: new Date(dto.created_at),
    reviewedAt: dto.reviewed_at ? new Date(dto.reviewed_at) : undefined,
    provisionedAt: dto.provisioned_at ? new Date(dto.provisioned_at) : undefined,
    updatedAt: new Date(dto.updated_at),
  };
}

export function toCurrentUser(dto: CurrentUserDto): CurrentUser {
  return {
    id: dto.id,
    email: dto.email,
    role: dto.role,
    cognitoSub: dto.cognito_sub,
  };
}

/**
 * A label read off a photograph: the ten fields as printed, for the user to
 * correct before the label check is run.
 *
 * Deliberately not a ComplianceResult. Nothing here has been checked against
 * the regulation, and the type keeps it that way: there is no status, no
 * summary and no citation to mistake for a verdict.
 */
export interface ExtractedLabel {
  fields: Omit<LabelCheckRequestDto, "jurisdiction" | "top_k">;
}

export function toExtractedLabel(dto: ExtractLabelResponseDto): ExtractedLabel {
  return {
    // The label field keys stay snake_case throughout: they are the API's
    // declared field names, and the form, the check request and this
    // response all key on the same ten.
    fields: {
      product_name: dto.product_name,
      business_name_address: dto.business_name_address,
      ingredient_list: dto.ingredient_list,
      allergen_declaration: dto.allergen_declaration,
      nutrition_information: dto.nutrition_information,
      country_of_origin: dto.country_of_origin,
      storage_instructions: dto.storage_instructions,
      net_weight_volume: dto.net_weight_volume,
      date_marking: dto.date_marking,
      lot_identification: dto.lot_identification,
    },
  };
}
