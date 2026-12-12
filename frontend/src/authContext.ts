import { createContext, useContext } from "react";

import type { GetAccessToken } from "./api";

export type AuthSession = {
  configured: boolean;
  loading: boolean;
  authenticated: boolean;
  userName: string | null;
  getAccessToken: GetAccessToken;
  login: () => void;
  loginWithPopup: () => Promise<void>;
  logout: () => void;
};

const noAccessToken: GetAccessToken = async () => null;
export const unconfiguredAuthSession: AuthSession = {
  configured: false,
  loading: false,
  authenticated: false,
  userName: null,
  getAccessToken: noAccessToken,
  login: () => undefined,
  loginWithPopup: async () => undefined,
  logout: () => undefined,
};

export const AuthContext = createContext<AuthSession>(unconfiguredAuthSession);

export function useAuthSession(): AuthSession {
  return useContext(AuthContext);
}
