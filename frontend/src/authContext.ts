import { createContext, useContext } from "react";

import type { GetAccessToken } from "./api";

export type AuthSession = {
  configured: boolean;
  loading: boolean;
  authenticated: boolean;
  subject: string | null;
  userName: string | null;
  roles: string[];
  permissions: string[];
  accountLoading: boolean;
  accountError: string | null;
  getAccessToken: GetAccessToken;
  refreshSession: () => Promise<void>;
  login: (options?: AuthLoginOptions) => Promise<boolean>;
  signup: (options?: AuthSignupOptions) => Promise<boolean>;
  logout: () => void;
};

export type AuthLoginOptions = {
  email?: string;
  password?: string;
  role?: "patient" | "provider_applicant";
  screenHint?: "signup";
  forcePrompt?: boolean;
  returnTo?: string;
};

export type AuthSignupOptions = {
  email: string;
  password: string;
  full_name: string;
  role: "patient" | "provider_applicant";
  returnTo?: string;
};

const noAccessToken: GetAccessToken = async () => null;
const noopAsync = async () => {};
const noopBoolAsync = async () => false;

export const unconfiguredAuthSession: AuthSession = {
  configured: false,
  loading: false,
  authenticated: false,
  subject: null,
  userName: null,
  roles: [],
  permissions: [],
  accountLoading: false,
  accountError: null,
  getAccessToken: noAccessToken,
  refreshSession: noopAsync,
  login: noopBoolAsync,
  signup: noopBoolAsync,
  logout: () => {},
};

export const AuthContext = createContext<AuthSession>(unconfiguredAuthSession);

export function useAuthSession(): AuthSession {
  return useContext(AuthContext);
}
