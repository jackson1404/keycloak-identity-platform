import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { config, initializeAuth, keycloak, redirectUri } from './auth';
import './style.css';
import './api.css';

function App() {
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState('');
  const [claims, setClaims] = useState(null);
  const [roles, setRoles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [apiBusy, setApiBusy] = useState('');
  const [apiResult, setApiResult] = useState(null);
  const [apiError, setApiError] = useState('');

  useEffect(() => {
    let active = true;
    const sync = () => {
      if (!active) return;
      setClaims(keycloak.idTokenParsed || null);
      setRoles(keycloak.realmAccess?.roles || []);
      setStatus(keycloak.authenticated ? 'authenticated' : 'anonymous');
    };
    const expired = () => {
      keycloak.clearToken();
      sync();
      if (active) setError('Your session ended. Please sign in again.');
    };
    keycloak.onAuthLogout = sync;
    keycloak.onTokenExpired = () => keycloak.updateToken(30).then(sync).catch(expired);
    initializeAuth().then(sync).catch(() => {
      if (active) {
        setStatus('error');
        setError('Cannot connect to identity provider. Check Keycloak, realm, client and redirect settings.');
      }
    });
    const timer = window.setInterval(() => {
      if (keycloak.authenticated) keycloak.updateToken(60).then(sync).catch(expired);
    }, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
      keycloak.onAuthLogout = undefined;
      keycloak.onTokenExpired = undefined;
    };
  }, []);

  async function action(kind) {
    setBusy(true);
    setError('');
    try {
      if (kind === 'login') await keycloak.login({ redirectUri });
      else await keycloak.logout({ redirectUri });
    } catch {
      setError('Unable to continue. Check your connection and try again.');
      setBusy(false);
    }
  }

  async function callApi(path, label) {
    setApiBusy(label);
    setApiError('');
    setApiResult(null);
    try {
      await keycloak.updateToken(30);
      const response = await fetch(`${config.apiBaseUrl}${path}`, {
        headers: { Authorization: `Bearer ${keycloak.token}` },
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setApiError(`${label} failed (${response.status}): ${data.detail || 'Request failed'}`);
      } else {
        setApiResult(data);
      }
    } catch {
      setApiError(`${label} failed. Check that the backend is running at ${config.apiBaseUrl}.`);
    } finally {
      setApiBusy('');
    }
  }

  return <main className="shell">
    <aside className="brand">
      <div><p className="eyebrow">CHAINPILOT AI</p><h1>One identity.<br/>Connected experiences.</h1><p>Secure access for your applications and future AI agents.</p></div>
      <div className="features"><article><strong>Centralized login</strong><span>Authenticate through Keycloak</span></article><article><strong>Your identity</strong><span>See your profile and realm roles</span></article><article><strong>Built for the next step</strong><span>Ready for protected API integration</span></article></div>
      <small>Identity Platform · React + Vite</small>
    </aside>
    <section className="workspace" aria-label="Authentication">
      <div className="card">
        <p className="eyebrow">{status === 'authenticated' ? 'SIGNED IN' : 'WELCOME BACK'}</p>
        <h2>{status === 'authenticated' ? `Welcome, ${claims?.given_name || claims?.preferred_username || 'user'}` : 'Login to ChainPilot AI'}</h2>
        <p className="muted">Access your identity securely through Keycloak.</p>
        <p role="status" aria-live="polite" className="status">Status: {status}</p>
        {error && <p role="alert" className="error">{error}</p>}
        {status === 'authenticated' ? <>
          <dl><dt>Username</dt><dd>{claims?.preferred_username || '—'}</dd><dt>Name</dt><dd>{claims?.name || '—'}</dd><dt>Email</dt><dd>{claims?.email || 'Not provided'}</dd><dt>Realm</dt><dd>{config.realm}</dd></dl>
          <h3>Realm roles</h3><div className="roles">{roles.length ? roles.map(role => <span key={role}>{role}</span>) : <p>No realm roles in access token.</p>}</div>
          <p className="muted small">Displayed roles are information only. Backend APIs must validate tokens and enforce permissions.</p>
          <h3>Protected API</h3>
          <p className="muted small">Sends your access token as a Bearer header. FastAPI validates it with Keycloak and enforces roles.</p>
          <div className="actions">
            <button className="secondary" disabled={!!apiBusy} onClick={() => callApi('/api/me', 'Profile API')}>{apiBusy === 'Profile API' ? 'Calling…' : 'Call /api/me'}</button>
            <button className="secondary" disabled={!!apiBusy} onClick={() => callApi('/api/manager/summary', 'Manager API')}>{apiBusy === 'Manager API' ? 'Calling…' : 'Call /api/manager/summary'}</button>
            <button className="secondary" disabled={!!apiBusy} onClick={() => callApi('/api/agent/identity', 'Agent probe')}>{apiBusy === 'Agent probe' ? 'Calling…' : 'Probe /api/agent/identity'}</button>
          </div>
          {apiError && <p role="alert" className="error">{apiError}</p>}
          {apiResult && <pre className="api-result">{JSON.stringify(apiResult, null, 2)}</pre>}
          <button disabled={busy} onClick={() => action('logout')}>Logout</button>
        </> : <button disabled={busy || status !== 'anonymous'} onClick={() => action('login')}>{status === 'loading' ? 'Checking session…' : 'Continue with project identity'}</button>}
        {status === 'error' && <button className="secondary" onClick={() => window.location.reload()}>Retry connection</button>}
        <p className="muted small">Client: {config.clientId}</p>
      </div>
    </section>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
