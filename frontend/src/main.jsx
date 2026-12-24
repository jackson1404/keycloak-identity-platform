import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { config, initializeAuth, keycloak, redirectUri } from './auth';
import './style.css';
import './api.css';

const UNAUTHORIZED_WALLET_ID = 'wallet-unauthorized-main';

function formatBalance(wallet) {
  const amount = Number(wallet?.balance);
  if (!Number.isFinite(amount)) {
    return `${wallet?.balance ?? '—'} ${wallet?.currency ?? ''}`.trim();
  }
  return new Intl.NumberFormat(undefined, {
    style: 'currency',
    currency: wallet.currency || 'USD',
  }).format(amount);
}

function policyClass(granted) {
  return `policy ${granted ? 'ok' : 'missing'}`;
}

function App() {
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState('');
  const [claims, setClaims] = useState(null);
  const [roles, setRoles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [apiBusy, setApiBusy] = useState('');
  const [apiResult, setApiResult] = useState(null);
  const [apiError, setApiError] = useState('');
  const [walletReload, setWalletReload] = useState(0);
  const [wallets, setWallets] = useState([]);
  const [walletAuth, setWalletAuth] = useState(null);
  const [walletLoading, setWalletLoading] = useState(false);
  const [walletError, setWalletError] = useState('');
  const [selectedWalletId, setSelectedWalletId] = useState('');
  const [walletBusy, setWalletBusy] = useState('');
  const [walletResult, setWalletResult] = useState(null);
  const [walletResultError, setWalletResultError] = useState('');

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

  useEffect(() => {
    let active = true;
    if (status !== 'authenticated') {
      setWallets([]);
      setWalletAuth(null);
      setWalletError('');
      setWalletLoading(false);
      setSelectedWalletId('');
      setWalletResult(null);
      setWalletResultError('');
      return undefined;
    }
    setWalletLoading(true);
    setWalletError('');
    (async () => {
      try {
        await keycloak.updateToken(30);
        const response = await fetch(`${config.apiBaseUrl}/api/wallets`, {
          headers: { Authorization: `Bearer ${keycloak.token}` },
        });
        const data = await response.json().catch(() => ({}));
        if (!active) return;
        if (!response.ok) {
          setWalletError(`Wallet list failed (${response.status}): ${data.detail || 'Request failed'}`);
          setWallets([]);
          setWalletAuth(null);
          setSelectedWalletId('');
        } else {
          const nextWallets = Array.isArray(data.wallets) ? data.wallets : [];
          setWallets(nextWallets);
          setWalletAuth(data.authorization || null);
          setSelectedWalletId((current) => (
            nextWallets.some((wallet) => wallet.id === current)
              ? current
              : nextWallets[0]?.id || ''
          ));
        }
      } catch {
        if (active) {
          setWalletError(`Wallet list failed. Check that the backend is running at ${config.apiBaseUrl}.`);
          setWallets([]);
          setWalletAuth(null);
          setSelectedWalletId('');
        }
      } finally {
        if (active) setWalletLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [status, claims?.sub, walletReload]);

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

  async function requestWalletBalance(walletId, kind) {
    if (!walletId) return;
    setWalletBusy(kind);
    setWalletResult(null);
    setWalletResultError('');
    try {
      await keycloak.updateToken(30);
      const response = await fetch(`${config.apiBaseUrl}/api/agent/wallet-balance`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${keycloak.token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ wallet_id: walletId }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setWalletResultError(`Request denied (${response.status}): ${data.detail || 'Request failed'}`);
      } else {
        setWalletResult(data);
      }
    } catch {
      setWalletResultError(`Wallet request failed. Check that the backend is running at ${config.apiBaseUrl}.`);
    } finally {
      setWalletBusy('');
    }
  }

  const walletResultAuth = walletResult?.authorization;
  const walletResultWallet = walletResult?.wallet;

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

          <section className="playground" aria-label="Delegated agent playground">
            <div className="playground-head">
              <div>
                <p className="eyebrow">STAGE 7 · AGENT PLAYGROUND</p>
                <h3>Delegated wallet balance</h3>
              </div>
              <button className="secondary compact" disabled={walletLoading || !!walletBusy} onClick={() => setWalletReload(reload => reload + 1)}>Refresh</button>
            </div>
            <p className="muted small">Your user token authorizes the assistant agent to read one simulated wallet balance through a server-managed, single-use task. Tokens are never displayed.</p>
            {walletLoading && <p role="status" className="status">Loading simulated wallets…</p>}
            {walletError && <p role="alert" className="error">{walletError}</p>}
            {walletAuth && <div className="policy-grid">
              <div className={policyClass(walletAuth.has_required_role)}>
                <span>Required role</span>
                <strong>{walletAuth.required_role}</strong>
                <small>{walletAuth.has_required_role ? 'Granted to your account' : 'Missing from your account'}</small>
              </div>
              <div className={policyClass(walletAuth.has_required_scope)}>
                <span>Required scope</span>
                <strong>{walletAuth.required_scope}</strong>
                <small>{walletAuth.has_required_scope ? 'Present in your access token' : 'Not granted to your client'}</small>
              </div>
              <div className={policyClass(walletAuth.delegation_configured)}>
                <span>Delegation service</span>
                <strong>{walletAuth.delegation_configured ? 'Configured' : 'Incomplete'}</strong>
                <small>{walletAuth.delegation_configured ? 'Token exchange and task dispatch ready' : 'Check backend secrets and dispatch key'}</small>
              </div>
            </div>}
            {walletAuth && !walletAuth.can_request_balance && <p className="notice">Your account is authorized to view the playground, but backend policy will deny a balance request until both the required role and scope are present.</p>}
            {wallets.length > 0 && <>
              <fieldset className="wallet-list" disabled={!!walletBusy}>
                <legend className="sr-only">Simulated wallets</legend>
                {wallets.map(wallet => <label key={wallet.id} className={`wallet-option ${selectedWalletId === wallet.id ? 'selected' : ''}`}>
                  <input type="radio" name="wallet" value={wallet.id} checked={selectedWalletId === wallet.id} onChange={() => setSelectedWalletId(wallet.id)} />
                  <span>
                    <strong>{wallet.label}</strong>
                    <small>{wallet.id}{wallet.simulated ? ' · simulated' : ''}</small>
                  </span>
                  <span className="wallet-currency">{wallet.currency}</span>
                </label>)}
              </fieldset>
              <div className="actions playground-actions">
                <button className="secondary" disabled={!selectedWalletId || !!walletBusy} onClick={() => requestWalletBalance(selectedWalletId, 'allowed')}>{walletBusy === 'allowed' ? 'Running delegated request…' : 'Get wallet balance with agent'}</button>
                <button className="secondary" disabled={!!walletBusy} onClick={() => requestWalletBalance(UNAUTHORIZED_WALLET_ID, 'denied')}>{walletBusy === 'denied' ? 'Probing denial…' : 'Probe unowned wallet'}</button>
              </div>
            </>}
            {walletResultError && <div role="alert" className="denial">
              <strong>Request denied or failed</strong>
              <span>{walletResultError}</span>
              <small>No wallet data was released. Check the required role, client scope and wallet ownership.</small>
            </div>}
            {walletResult && walletResultWallet && walletResultAuth && <article className="balance-card">
              <p className="eyebrow">DELEGATED RESULT</p>
              <h3>{walletResultWallet.label}: {formatBalance(walletResultWallet)}</h3>
              <p className="muted small">Simulated wallet {walletResultWallet.id}, retrieved by an authorized agent on behalf of the signed-in user.</p>
              <dl className="chain">
                <dt>Task</dt><dd>{walletResult.task_id}</dd>
                <dt>Task status</dt><dd>{walletResultAuth.task_status} · single use</dd>
                <dt>Granted scope</dt><dd>{walletResultAuth.scope}</dd>
                <dt>Delegated client</dt><dd>{walletResultAuth.delegated_client_id} → {walletResultAuth.delegated_audience}</dd>
                <dt>Agent</dt><dd>{walletResultAuth.agent_client_id} (role verified)</dd>
                <dt>User subject</dt><dd>{walletResultAuth.delegated_user_sub}</dd>
              </dl>
            </article>}
          </section>
          <button disabled={busy} onClick={() => action('logout')}>Logout</button>
        </> : <button disabled={busy || status !== 'anonymous'} onClick={() => action('login')}>{status === 'loading' ? 'Checking session…' : 'Continue with project identity'}</button>}
        {status === 'error' && <button className="secondary" onClick={() => window.location.reload()}>Retry connection</button>}
        <p className="muted small">Client: {config.clientId}</p>
      </div>
    </section>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
