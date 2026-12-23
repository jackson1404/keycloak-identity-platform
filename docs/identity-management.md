# Realm and identity management

## v0.2.0 local setup

The application realm `agent-auth-platform` is separate from `master`, which manages Keycloak itself. Realm roles identify broad application responsibilities; groups can grant their members roles. Applications still enforce their own authorization.

| Group | Realm role |
| --- | --- |
| employees | employee |
| managers | manager |
| app-admins | app-admin |

The developer reports completing local setup. The supplied screenshot shows the application realm and two users; their passwords, group assignments, successful sign-in, and effective roles are not independently verified by the repository.

## Reproducible configuration

`agent-auth-platform-realm.json` is a **proposed sanitized baseline**, not an export of the developer's live realm. Compare names and settings with the Admin Console. It intentionally contains no users, passwords, client secrets, or keys. Create local test users and passwords through the Admin Console after import.

For a **new, disposable** Keycloak environment, the optional Compose override imports it on startup:

```cmd
docker compose -f docker-compose.yml -f docker-compose.realm-import.yml up -d
```

Keycloak startup import skips a realm that already exists. The override therefore will not apply changes to your existing `agent-auth-platform` realm. It does not export your live changes. Never remove or reset the existing database volume merely to try the import.

To return to normal Compose configuration:

```cmd
docker compose up -d
```

## Manual verification

1. In the Admin Console, select the application realm; inspect Realm roles and Groups and verify the intended group role mappings.
2. Open each test user, check group membership, and inspect effective role mappings.
3. In a private browser window, sign in with an application-realm user at `http://localhost:8080/realms/agent-auth-platform/account/`.
4. Confirm an incorrect password fails and a master-only user cannot sign in to the application realm, unless a separate identity with that name exists there.
5. For a clean import, check logs and inspect the realm, roles and groups in a separate disposable deployment.

Do not commit screenshots containing private emails, actual users, passwords, exported signing keys, tokens, or secrets. Runtime import and local account results have not been verified independently.
