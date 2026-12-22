/**
 * Cognito-backed session storage.
 *
 * Held in sessionStorage, not memory: a page reload must not sign the user
 * out (memory-only did, until Cognito issued tokens that could be silently
 * refreshed instead), but the tab closing should still end the session,
 * which is what sessionStorage does and localStorage would not.
 *
 * Every read and write is wrapped in try/catch: sessionStorage throws in
 * some privacy modes (e.g. Safari private browsing), and a storage failure
 * degrades to an in-memory value for the rest of this tab's life rather than
 * breaking sign in outright.
 */
import {
  CognitoRefreshToken,
  CognitoUser,
  CognitoUserPool,
} from "amazon-cognito-identity-js";

const ACCESS_TOKEN_KEY = "rca.accessToken";
const REFRESH_TOKEN_KEY = "rca.refreshToken";
const USERNAME_KEY = "rca.username";

// In-memory fallback for whichever of the three sessionStorage writes above
// actually throws, so a privacy mode that blocks storage degrades to "signed
// in for this tab" rather than failing sign in outright.
let accessTokenMemory: string | null = null;
let refreshTokenMemory: string | null = null;
let usernameMemory: string | null = null;

const signedOutListeners = new Set<() => void>();

function readItem(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeItem(key: string, value: string): void {
  try {
    sessionStorage.setItem(key, value);
  } catch {
    // The in-memory copy the caller already set stands in for the rest of
    // this tab's life.
  }
}

function removeItem(key: string): void {
  try {
    sessionStorage.removeItem(key);
  } catch {
    // Nothing to clean up if it never got there.
  }
}

export function getToken(): string | null {
  return readItem(ACCESS_TOKEN_KEY) ?? accessTokenMemory;
}

/** Sets only the access token, e.g. after a refresh. Use setSession to
 * store a fresh sign in, which also needs the refresh token and username. */
export function setToken(accessToken: string): void {
  accessTokenMemory = accessToken;
  writeItem(ACCESS_TOKEN_KEY, accessToken);
}

function getRefreshToken(): string | null {
  return readItem(REFRESH_TOKEN_KEY) ?? refreshTokenMemory;
}

function getUsername(): string | null {
  return readItem(USERNAME_KEY) ?? usernameMemory;
}

/** Stores everything a later attemptRefresh() will need: the access token,
 * the refresh token, and the username a CognitoUser is reconstructed from
 * (there is no live session object to keep around between page loads). */
export function setSession(username: string, accessToken: string, refreshToken: string): void {
  usernameMemory = username;
  writeItem(USERNAME_KEY, username);
  refreshTokenMemory = refreshToken;
  writeItem(REFRESH_TOKEN_KEY, refreshToken);
  setToken(accessToken);
}

/**
 * Idempotent: a failed refresh with several waiting callers would otherwise
 * fire one sign-out notification from performRefresh() and another per
 * caller once attemptRefresh() resolves false, all clearing an already
 * empty session. Only actually clearing something notifies.
 */
export function clearToken(): void {
  const hadSession = getToken() !== null || getRefreshToken() !== null || getUsername() !== null;

  accessTokenMemory = null;
  refreshTokenMemory = null;
  usernameMemory = null;
  removeItem(ACCESS_TOKEN_KEY);
  removeItem(REFRESH_TOKEN_KEY);
  removeItem(USERNAME_KEY);

  if (hadSession) {
    signedOutListeners.forEach((listener) => listener());
  }
}

/** Called whenever the token is cleared, so App can drop back to signed out. */
export function onSignedOut(listener: () => void): () => void {
  signedOutListeners.add(listener);
  return () => signedOutListeners.delete(listener);
}

function userPool(): CognitoUserPool {
  return new CognitoUserPool({
    UserPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID,
    ClientId: import.meta.env.VITE_COGNITO_CLIENT_ID,
  });
}

/** A CognitoUser bound to this pool, for LoginPage to run authenticateUser
 * and completeNewPasswordChallenge against. Centralised here so the pool
 * config (env vars) is read in one place. */
export function createCognitoUser(username: string): CognitoUser {
  return new CognitoUser({ Username: username, Pool: userPool() });
}

// Single-flight: several requests can each hit a 401 with TOKEN_EXPIRED at
// once (e.g. a page that fires more than one request on load), and they must
// share one refresh rather than each starting their own. Held here, not in
// client.ts, so every caller - present or future - gets this for free.
let refreshInFlight: Promise<boolean> | null = null;

/**
 * Refresh the access token using the stored refresh token and username.
 * There is no live session kept in memory between page loads, so this
 * reconstructs a CognitoUser and calls refreshSession on it directly.
 *
 * On success, stores the new access token and returns true. On failure (no
 * stored session to refresh, or Cognito rejects the refresh token), clears
 * everything and returns false; client.ts calls this once on a 401 with
 * code TOKEN_EXPIRED, retries the original request once if it returns true,
 * and gives up (signing out) otherwise.
 *
 * Concurrent callers all await the same in-flight refresh rather than each
 * starting their own; the slot clears once it settles, so the next 401
 * starts a fresh one.
 */
export function attemptRefresh(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = performRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

function performRefresh(): Promise<boolean> {
  const username = getUsername();
  const refreshToken = getRefreshToken();
  if (!username || !refreshToken) {
    clearToken();
    return Promise.resolve(false);
  }

  const cognitoUser = createCognitoUser(username);

  return new Promise((resolve) => {
    cognitoUser.refreshSession(
      new CognitoRefreshToken({ RefreshToken: refreshToken }),
      (err, session) => {
        if (err || !session) {
          clearToken();
          resolve(false);
          return;
        }
        setToken(session.getAccessToken().getJwtToken());
        resolve(true);
      }
    );
  });
}
