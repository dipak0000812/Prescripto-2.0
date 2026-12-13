import { createContext, useContext } from "react";

import type { GetAccessToken } from "./api";

export type AuthSession = {
  configured: boolean;
  loading: boolean;
  authenticated: boolean;
  userName: string | null;
  roles: string[];
  permissions: string[];
  accountLoading: boolean;
  accountError: string | null;
  getAccessToken: GetAccessToken;
  login: (options?: AuthLoginOptions) => Promise<void>;
  signup: (options?: AuthSignupOptions) => Promise<void>;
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

export const unconfiguredAuthSession: AuthSession = {
  configured: false,
  loading: false,
  authenticated: false,
  userName: null,
  roles: [],
  permissions: [],
  accountLoading: false,
  accountError: null,
  getAccessToken: noAccessToken,
  login: async () => undefined,
  signup: async () => undefined,
  logout: () => undefined,
};

export const AuthContext = createContext<AuthSession>(unconfiguredAuthSession);

export function useAuthSession(): AuthSession {
  return useContext(AuthContext);
}
