import { useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError, submitAccessRequest } from "../api/client";
import logo from "../assets/logo.svg";

interface SignupFormErrors {
  fullName?: string;
  workEmail?: string;
  company?: string;
}

export default function SignupPage() {
  const [fullName, setFullName] = useState("");
  const [workEmail, setWorkEmail] = useState("");
  const [company, setCompany] = useState("");
  const [errors, setErrors] = useState<SignupFormErrors>({});
  const [submitting, setSubmitting] = useState(false);
  // A 422 INVALID_REQUEST reads as a field problem: the server's message
  // stands alone. Anything else gets a "Something went wrong" heading, since
  // it is not about what was typed and the form staying open is the retry.
  const [submitError, setSubmitError] = useState<{ heading: string | null; message: string } | null>(
    null
  );
  // The server's own confirmation wording. Set on success; its presence is
  // what switches the card from the form to the confirmation.
  const [confirmation, setConfirmation] = useState<string | null>(null);

  function validate(): SignupFormErrors {
    const nextErrors: SignupFormErrors = {};
    if (!fullName.trim()) nextErrors.fullName = "Full name is required.";
    if (!workEmail.trim()) nextErrors.workEmail = "Work email is required.";
    if (!company.trim()) nextErrors.company = "Company is required.";
    return nextErrors;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextErrors = validate();
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    setSubmitting(true);
    setSubmitError(null);

    try {
      const message = await submitAccessRequest({
        full_name: fullName.trim(),
        work_email: workEmail.trim(),
        company: company.trim(),
      });
      setConfirmation(message);
    } catch (err) {
      if (err instanceof ApiError && err.status === 422 && err.code === "INVALID_REQUEST") {
        setSubmitError({ heading: null, message: err.message });
      } else if (err instanceof ApiError) {
        setSubmitError({ heading: "Something went wrong", message: err.message });
      } else {
        setSubmitError({
          heading: "Something went wrong",
          message: "Could not reach the service. Check that the API is running.",
        });
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <img
          src={logo}
          alt="Regulatory Compliance Assistant"
          className="auth-logo"
        />
        <h1>Request access</h1>

        {confirmation ? (
          <>
            <p className="auth-subtitle">{confirmation}</p>
            <p className="auth-footer">
              <Link to="/login">Return to sign in</Link>
            </p>
          </>
        ) : (
          <>
            <p className="auth-subtitle">
              Create an account for the Regulatory Compliance Assistant.
            </p>

            <p className="auth-approval-note">
              Access requests are reviewed by an administrator and are not
              granted immediately. Once approved, Cognito emails a temporary
              password to sign in with.
            </p>

            <form noValidate onSubmit={(event) => void handleSubmit(event)}>
              <div className="field">
                <label htmlFor="signup-full-name">Full name</label>
                <input
                  id="signup-full-name"
                  type="text"
                  autoComplete="name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  className={errors.fullName ? "field-invalid" : undefined}
                  disabled={submitting}
                />
                {errors.fullName && (
                  <span className="field-error">{errors.fullName}</span>
                )}
              </div>

              <div className="field">
                <label htmlFor="signup-work-email">Work email</label>
                <input
                  id="signup-work-email"
                  type="email"
                  autoComplete="email"
                  value={workEmail}
                  onChange={(event) => setWorkEmail(event.target.value)}
                  className={errors.workEmail ? "field-invalid" : undefined}
                  disabled={submitting}
                />
                {errors.workEmail && (
                  <span className="field-error">{errors.workEmail}</span>
                )}
              </div>

              <div className="field">
                <label htmlFor="signup-company">Company</label>
                <input
                  id="signup-company"
                  type="text"
                  autoComplete="organization"
                  value={company}
                  onChange={(event) => setCompany(event.target.value)}
                  className={errors.company ? "field-invalid" : undefined}
                  disabled={submitting}
                />
                {errors.company && (
                  <span className="field-error">{errors.company}</span>
                )}
              </div>

              {submitError && (
                <div className="card notice-error">
                  {submitError.heading && <strong>{submitError.heading}</strong>}
                  <p>{submitError.message}</p>
                </div>
              )}

              <button type="submit" className="btn-primary" disabled={submitting}>
                {submitting ? "Submitting..." : "Request access"}
              </button>
            </form>

            <p className="auth-footer">
              Already have access? <Link to="/login">Log in</Link>
            </p>
          </>
        )}
      </div>
    </div>
  );
}
