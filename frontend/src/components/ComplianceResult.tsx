import CitationList from "./CitationList";
import type { CheckReason, CheckStatus, ComplianceCheck, ComplianceResponse } from "../types/api";

interface ComplianceResultProps {
  result: ComplianceResponse;
}

// Existing stylesheet keys colors off "pass" / "warning" / "fail"; this maps
// the new status vocabulary onto those without renaming every class.
function statusSlug(status: CheckStatus): "pass" | "warning" | "fail" {
  switch (status) {
    case "COMPLIANT":
      return "pass";
    case "REVIEW_REQUIRED":
      return "warning";
    case "NON_COMPLIANT":
      return "fail";
  }
}

function badgeClass(status: CheckStatus): string {
  return `badge-${statusSlug(status)}`;
}

/**
 * Extra text for the reason behind a check's status. `SATISFIED` needs
 * nothing extra, the message already says so. Every other reason exists to
 * tell the user something the bare status can't: whose problem this is, and
 * whether there is anything they can do about it.
 */
function reasonNote(reason: CheckReason): string | null {
  switch (reason) {
    case "SATISFIED":
      return null;
    case "NOT_PROVIDED":
      return "This field was not supplied, so it could not be assessed.";
    case "CONTRADICTED":
      return null;
    case "NO_EVIDENCE_RETRIEVED":
      return "We could not find the relevant part of the regulation for this. This does not mean the item is non compliant, only that it needs a person to check it.";
    case "INSUFFICIENT_INPUT":
      return "Supplying this would let the check run.";
    case "NOT_YET_SUPPORTED":
      return "This check is not available yet. That's a limitation on our side, not something you did wrong.";
  }
}

function CheckCard({ check }: { check: ComplianceCheck }) {
  const note = reasonNote(check.reason);
  return (
    <div className="card check-card">
      <div className="check-header">
        <strong>{check.item}</strong>
        <span className={`badge ${badgeClass(check.status)}`}>{check.status}</span>
      </div>
      <p className="check-message">{check.message}</p>
      {note && <p className="check-reason-note">{note}</p>}
      {check.recommendation && (
        <p className="check-recommendation">
          <strong>Recommendation: </strong>
          {check.recommendation}
        </p>
      )}
      {check.citations.length > 0 && <CitationList citations={check.citations} />}
    </div>
  );
}

/**
 * Renders a compliance result: an overall status banner with the summary,
 * then one card per check. Knows nothing about which feature produced the
 * result (label check, ingredient check, nutrition claims), only the shared
 * ComplianceResponse shape.
 */
export default function ComplianceResult({ result }: ComplianceResultProps) {
  return (
    <div className="compliance-result">
      <div className={`card status-banner status-banner-${statusSlug(result.overallStatus)}`}>
        <span className={`badge ${badgeClass(result.overallStatus)}`}>
          {result.overallStatus}
        </span>
        <p className="status-summary">{result.summary}</p>
      </div>

      {result.insufficientEvidence && (
        <div className="card notice-info">
          <strong>Not enough to answer overall</strong>
          <p>
            The regulation did not yield enough to answer this as a whole,
            distinct from the individual checks below that need review.
          </p>
        </div>
      )}

      <div className="check-list">
        {result.checks.map((check, i) => (
          <CheckCard check={check} key={`${check.item}-${i}`} />
        ))}
      </div>

      <p className="usage-note">
        {result.plan} plan ·{" "}
        {result.remainingQueries === null
          ? "unlimited queries remaining"
          : `${result.remainingQueries} queries remaining`}
      </p>
    </div>
  );
}
