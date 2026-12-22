import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  approveAccessRequest,
  listAccessRequests,
  rejectAccessRequest,
} from "../api/client";
import type { AccessRequest, AccessRequestStatus } from "../types/api";

interface AdminAccessRequestsPageProps {
  isAdmin: boolean;
}

const STATUS_OPTIONS: AccessRequestStatus[] = [
  "PENDING",
  "APPROVED",
  "PROVISIONED",
  "REJECTED",
  "FAILED",
];

// Reuses the three existing badge colours rather than inventing a parallel
// styling system: pass reads as "in hand" for a request too, warning as
// "needs a look", fail as "did not go through".
function statusBadgeClass(status: AccessRequestStatus): string {
  switch (status) {
    case "PENDING":
      return "badge-warning";
    case "APPROVED":
    case "PROVISIONED":
      return "badge-pass";
    case "REJECTED":
    case "FAILED":
      return "badge-fail";
  }
}

function describeError(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return "Could not reach the service. Check that the API is running.";
}

export default function AdminAccessRequestsPage({ isAdmin }: AdminAccessRequestsPageProps) {
  const [status, setStatus] = useState<AccessRequestStatus>("PENDING");
  const [requests, setRequests] = useState<AccessRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actioningId, setActioningId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRequests(await listAccessRequests(status));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setLoading(false);
    }
  }, [status]);

  useEffect(() => {
    if (isAdmin) void load();
  }, [isAdmin, load]);

  if (!isAdmin) {
    return (
      <div className="page">
        <div className="card notice-error">
          <strong>Not available</strong>
          <p>This page is only available to administrators.</p>
        </div>
      </div>
    );
  }

  async function handleApprove(id: string) {
    setActioningId(id);
    setError(null);
    try {
      await approveAccessRequest(id);
      // Refetch rather than patch locally: the backend sets
      // cognito_username, provisioned_at and other fields during
      // provisioning that a local patch would miss.
      await load();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setActioningId(null);
    }
  }

  async function handleReject(id: string) {
    const reason = window.prompt("Reason for rejecting this request:");
    if (!reason || !reason.trim()) return;

    setActioningId(id);
    setError(null);
    try {
      await rejectAccessRequest(id, reason.trim());
      await load();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setActioningId(null);
    }
  }

  return (
    <div className="page">
      <header className="page-header">
        <h1>Access requests</h1>
        <p className="page-description">
          Review requests to join the Regulatory Compliance Assistant.
          Approving one provisions a Cognito account and emails the applicant
          a temporary password.
        </p>
      </header>

      <div className="card">
        <div className="field">
          <label htmlFor="access-request-status">Status</label>
          <select
            id="access-request-status"
            value={status}
            onChange={(event) => setStatus(event.target.value as AccessRequestStatus)}
            disabled={loading}
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div className="card notice-error">
          <strong>Something went wrong</strong>
          <p>{error}</p>
        </div>
      )}

      <div className="card">
        {loading ? (
          <p>Loading...</p>
        ) : requests.length === 0 ? (
          <p>No requests with this status.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Full name</th>
                <th>Work email</th>
                <th>Company</th>
                <th>Status</th>
                <th>Created</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {requests.map((request) => (
                <tr key={request.id}>
                  <td>{request.fullName}</td>
                  <td>{request.workEmail}</td>
                  <td>{request.company}</td>
                  <td>
                    <span className={`badge ${statusBadgeClass(request.status)}`}>
                      {request.status}
                    </span>
                    {request.status === "FAILED" && request.failureReason && (
                      <p className="data-table-note">{request.failureReason}</p>
                    )}
                  </td>
                  <td>{request.createdAt.toLocaleString()}</td>
                  <td>
                    {(request.status === "PENDING" || request.status === "FAILED") && (
                      <div className="form-actions">
                        <button
                          type="button"
                          className="btn-primary"
                          onClick={() => void handleApprove(request.id)}
                          disabled={actioningId === request.id}
                        >
                          Approve
                        </button>
                        {request.status === "PENDING" && (
                          <button
                            type="button"
                            className="btn-secondary"
                            onClick={() => void handleReject(request.id)}
                            disabled={actioningId === request.id}
                          >
                            Reject
                          </button>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
