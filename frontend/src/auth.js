import Keycloak from 'keycloak-js';

export const config = {
  url: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8080',
  realm: import.meta.env.VITE_KEYCLOAK_REALM || 'agent-auth-platform',
  clientId: import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'agent-gateway-ui',
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, ''),
};
export const keycloak = new Keycloak(config);
export const redirectUri = `${window.location.origin}/`;

// One initialization shared by all renders; tokens remain in adapter memory.
let initialization;
export function initializeAuth() {
  initialization ??= keycloak.init({
    onLoad: 'check-sso',
    flow: 'standard',
    pkceMethod: 'S256',
    checkLoginIframe: false,
    redirectUri,
  });
  return initialization;
}
