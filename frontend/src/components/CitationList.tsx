import type { Citation } from "../types/api";

interface CitationListProps {
  citations: Citation[];
}

/**
 * "page 88" when start and end are the same page, "pages 88 to 89"
 * otherwise, and nothing at all when there is no page range to report -
 * which is common for a Schedule citation, not an edge case.
 */
function pageRange(citation: Citation): string | null {
  if (citation.pageStart == null || citation.pageEnd == null) return null;
  if (citation.pageStart === citation.pageEnd) return `page ${citation.pageStart}`;
  return `pages ${citation.pageStart} to ${citation.pageEnd}`;
}

/**
 * Renders a list of regulatory citations: standard (and clause, if present),
 * then the title, then the page range and document version. Extracted from
 * AskQuestionPage so ComplianceResult and future pages can render citations
 * the same way.
 */
export default function CitationList({ citations }: CitationListProps) {
  return (
    <div className="citations">
      <strong>From the regulation</strong>
      <ul>
        {citations.map((c, i) => {
          const page = pageRange(c);
          return (
            <li key={`${c.standard}-${i}`}>
              <span className="citation-ref">
                {c.standard}
                {c.clause ? `, section ${c.clause}` : ""}
              </span>
              {c.section ? <span className="citation-title"> {c.section}</span> : null}
              {page ? <span className="citation-page"> ({page})</span> : null}
              {c.documentVersion ? (
                <span className="citation-version"> - {c.documentVersion}</span>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
