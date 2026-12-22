import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AuthenticationDetails,
  type CognitoUser,
  type CognitoUserSession,
} from "amazon-cognito-identity-js";
import { createCognitoUser, setSession } from "../api/auth";
import logo from "../assets/logo.svg";

interface LoginPageProps {
  onSignIn: () => void;
}

interface LoginFormErrors {
  email?: string;
  password?: string;
}

/** Cognito's JS SDK reports failures as a plain Error with `code` and
 * `name` both set to the exception name (e.g. "NotAuthorizedException").
 * Narrowed like this rather than typed, since the SDK itself types
 * onFailure's argument as a bare Error. */
interface CognitoErrorLike {
  code?: string;
  name?: string;
  message?: string;
}

function cognitoErrorCode(err: unknown): string | undefined {
  const e = err as CognitoErrorLike;
  return e?.code ?? e?.name;
}

/** Never rendered raw: always mapped to a message a person can act on. */
function describeSignInError(err: unknown): string {
  switch (cognitoErrorCode(err)) {
    case "NotAuthorizedException":
    case "UserNotFoundException":
      // Deliberately the same message for both, so the form does not
      // reveal which email addresses have an account.
      return "Incorrect email or password.";
    case "PasswordResetRequiredException":
      return "A password reset is required for this account. Contact your administrator.";
    case "UserNotConfirmedException":
      return "This account has not been confirmed yet. Contact your administrator.";
    default:
      return "Something went wrong signing in. Please try again.";
  }
}

function describeNewPasswordError(err: unknown): string {
  const e = err as CognitoErrorLike;
  if (cognitoErrorCode(err) === "InvalidPasswordException") {
    return e?.message || "That password does not meet the account's password policy.";
  }
  return "Something went wrong setting the new password. Please try again.";
}

interface PasswordRule {
  id: string;
  label: string;
  met: boolean;
}

/**
 * Cognito's defaults unless the pool says otherwise. Shown live so a person
 * finds out what is missing while they are still typing, not after a
 * rejected submit. This is a local approximation: if the pool's real policy
 * differs, Cognito's own rejection message (describeNewPasswordError) is
 * still shown and still wins.
 */
function buildPasswordRules(password: string, confirmPassword: string): PasswordRule[] {
  return [
    { id: "length", label: "At least 8 characters", met: password.length >= 8 },
    { id: "lower", label: "A lowercase letter", met: /[a-z]/.test(password) },
    { id: "upper", label: "An uppercase letter", met: /[A-Z]/.test(password) },
    { id: "digit", label: "A number", met: /[0-9]/.test(password) },
    { id: "symbol", label: "A symbol", met: /[^A-Za-z0-9]/.test(password) },
    {
      id: "match",
      label: "Passwords match",
      met: password.length > 0 && password === confirmPassword,
    },
  ];
}

function onSignInSuccess(
  username: string,
  session: CognitoUserSession,
  onSignIn: () => void,
  navigate: (path: string) => void
) {
  setSession(
    username,
    session.getAccessToken().getJwtToken(),
    session.getRefreshToken().getToken()
  );
  onSignIn();
  navigate("/");
}

export default function LoginPage({ onSignIn }: LoginPageProps) {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<LoginFormErrors>({});
  const [signInError, setSignInError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Set only when Cognito responds with NEW_PASSWORD_REQUIRED: the pending
  // user to complete the challenge on, and its required attributes with
  // email_verified and email already stripped out (Cognito rejects the call
  // otherwise).
  const [pendingUser, setPendingUser] = useState<CognitoUser | null>(null);
  const [pendingAttributes, setPendingAttributes] = useState<Record<string, unknown>>({});
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [newPasswordError, setNewPasswordError] = useState<string | null>(null);
  const [newPasswordFieldError, setNewPasswordFieldError] = useState<string | null>(null);
  // The rule list shows as soon as the field is touched, not only once it
  // has content, so focusing it is enough - it does not wait for a keystroke.
  const [newPasswordFocused, setNewPasswordFocused] = useState(false);

  function validate(): LoginFormErrors {
    const nextErrors: LoginFormErrors = {};
    if (!email.trim()) nextErrors.email = "Email is required.";
    if (!password) nextErrors.password = "Password is required.";
    return nextErrors;
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const nextErrors = validate();
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    const trimmedEmail = email.trim();
    const cognitoUser = createCognitoUser(trimmedEmail);
    const authDetails = new AuthenticationDetails({
      Username: trimmedEmail,
      Password: password,
    });

    setSubmitting(true);
    setSignInError(null);

    cognitoUser.authenticateUser(authDetails, {
      onSuccess: (session) => {
        setSubmitting(false);
        onSignInSuccess(trimmedEmail, session, onSignIn, navigate);
      },
      onFailure: (err) => {
        setSubmitting(false);
        setSignInError(describeSignInError(err));
      },
      newPasswordRequired: (userAttributes: Record<string, unknown>) => {
        setSubmitting(false);
        // The trap: Cognito rejects completeNewPasswordChallenge if these
        // are still present, since they are not attributes this call may
        // set.
        delete userAttributes.email_verified;
        delete userAttributes.email;
        setPendingUser(cognitoUser);
        setPendingAttributes(userAttributes);
      },
    });
  }

  function handleNewPasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pendingUser) return;

    setNewPasswordFieldError(null);
    if (!newPassword) {
      setNewPasswordFieldError("A new password is required.");
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setNewPasswordFieldError("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    setNewPasswordError(null);

    pendingUser.completeNewPasswordChallenge(newPassword, pendingAttributes, {
      onSuccess: (session) => {
        setSubmitting(false);
        onSignInSuccess(email.trim(), session, onSignIn, navigate);
      },
      onFailure: (err) => {
        setSubmitting(false);
        setNewPasswordError(describeNewPasswordError(err));
      },
    });
  }

  if (pendingUser) {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <img
            src={logo}
            alt="Regulatory Compliance Assistant"
            className="auth-logo"
          />
          <h1>Set a new password</h1>
          <p className="auth-subtitle">
            Your account requires a new password before you can sign in.
          </p>

          <form noValidate onSubmit={handleNewPasswordSubmit}>
            <div className="field">
              <label htmlFor="new-password">New password</label>
              <input
                id="new-password"
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                onFocus={() => setNewPasswordFocused(true)}
                onBlur={() => setNewPasswordFocused(false)}
                className={newPasswordFieldError ? "field-invalid" : undefined}
                disabled={submitting}
              />
            </div>

            {(newPasswordFocused || newPassword.length > 0) && (
              <ul className="password-rules" aria-live="polite">
                {buildPasswordRules(newPassword, confirmNewPassword).map((rule) => (
                  <li
                    key={rule.id}
                    className={rule.met ? "password-rule-met" : "password-rule-unmet"}
                  >
                    <span aria-hidden="true">{rule.met ? "✓" : "○"}</span>{" "}
                    {rule.met ? "Met" : "Needed"}: {rule.label}
                  </li>
                ))}
              </ul>
            )}

            <div className="field">
              <label htmlFor="confirm-new-password">Confirm new password</label>
              <input
                id="confirm-new-password"
                type="password"
                autoComplete="new-password"
                value={confirmNewPassword}
                onChange={(event) => setConfirmNewPassword(event.target.value)}
                className={newPasswordFieldError ? "field-invalid" : undefined}
                disabled={submitting}
              />
              {newPasswordFieldError && (
                <span className="field-error">{newPasswordFieldError}</span>
              )}
            </div>

            {newPasswordError && (
              <div className="card notice-error">
                <p>{newPasswordError}</p>
              </div>
            )}

            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? "Setting password..." : "Set password and sign in"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <img
          src={logo}
          alt="Regulatory Compliance Assistant"
          className="auth-logo"
        />
        <h1>Log in</h1>
        <p className="auth-subtitle">
          Sign in to the Regulatory Compliance Assistant.
        </p>

        <form noValidate onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className={errors.email ? "field-invalid" : undefined}
              disabled={submitting}
            />
            {errors.email && <span className="field-error">{errors.email}</span>}
          </div>

          <div className="field">
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className={errors.password ? "field-invalid" : undefined}
              disabled={submitting}
            />
            {errors.password && (
              <span className="field-error">{errors.password}</span>
            )}
          </div>

          {signInError && (
            <div className="card notice-error">
              <p>{signInError}</p>
            </div>
          )}

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Signing in..." : "Log in"}
          </button>
        </form>

        <p className="auth-footer">
          Don&apos;t have access yet? <Link to="/signup">Request access</Link>
        </p>
      </div>
    </div>
  );
}
