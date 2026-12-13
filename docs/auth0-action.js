"use strict";

const ROLE_CLAIM = "https://zenkai.care/roles";
const SAFE_ROLES = new Set(["patient", "provider_applicant"]);

exports.onExecutePostLogin = async (event, api) => {
  const storedRoles = Array.isArray(event.user.app_metadata?.zenkai_roles)
    ? event.user.app_metadata.zenkai_roles.filter((role) => SAFE_ROLES.has(role))
    : [];
  const roles = new Set(storedRoles);
  const requestedRole = event.request?.query?.zenkai_signup_role;

  if (SAFE_ROLES.has(requestedRole) && !roles.has(requestedRole)) {
    roles.add(requestedRole);
    api.user.setAppMetadata("zenkai_roles", [...roles]);
  }

  const tokenRoles = [...roles];
  api.accessToken.setCustomClaim(ROLE_CLAIM, tokenRoles);
  api.idToken.setCustomClaim(ROLE_CLAIM, tokenRoles);
};
