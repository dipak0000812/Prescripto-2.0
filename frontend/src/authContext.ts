import { createContext, useContext } from "react";

import type { GetAccessToken } from "./api";

export type AuthSession = {
  configured: boolean;
  loading: boolean;
  authenticated: boolean;
  userName: string | null;
  getAccessToken: GetAccessToken;
  login: () => void;
  logout: () => void;
};

const noAccessToken: GetAccessToken = async () => null;
export const localAuthSession: AuthSession = {
  configured: false,
  loading: false,
  authenticated: import.meta.env.DEV,
  userName: import.meta.env.DEV ? "Local development" : null,
  getAccessToken: noAccessToken,
  login: () => undefined,
  logout: () => undefined,
};

export const AuthContext = createContext<AuthSession>(localAuthSession);

export function useAuthSession(): AuthSession {
  return useContext(AuthContext);
}
