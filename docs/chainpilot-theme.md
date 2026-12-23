# ChainPilot AI login theme

This local Keycloak login theme uses the supplied screenshot as its visual reference. The uploaded public.zip contained only AILogo.png, not frontend source code; styling is an approximation. Keycloak still renders and processes the actual login, registration, recovery, and MFA forms.

## Enable

1. Run `docker compose up -d` after pulling this commit. This adds a read-only theme mount.
2. Open the Keycloak admin console, select the **application realm**, and open **Realm settings > Themes**.
3. Select **bc-ai** as the **Login theme** and save.
4. Open `http://localhost:8080/realms/<realm-name>/account/` in a private window to see the login page.

Registration, language switching, and MFA depend on realm configuration. The theme does not integrate the BC AI application with OIDC or change authorization. Existing browser sessions can bypass the login page.

For production, package the theme into the Keycloak image, use production configuration and HTTPS, and verify each authentication and recovery page after Keycloak upgrades. For a local rollback, choose the original login theme in Realm settings. Theme source files can be edited in `themes/bc-ai/login`; browser and Keycloak theme caches may need clearing or a restart after changes.

The screenshot depicts a “Continue with project identity” landing page. This theme instead styles Keycloak's real credential forms and preserves Keycloak's built-in behaviour; the screenshot's language and light/dark toggles are not implemented by this theme.
