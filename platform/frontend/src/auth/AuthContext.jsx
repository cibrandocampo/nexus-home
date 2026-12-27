import { useMantineColorScheme } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useEffectEvent, useMemo, useState } from 'react';
import { useNavigate } from 'react-router';

import {
  api,
  isConnectionProblem,
  onSessionEnd,
  refreshSession,
  setAccessToken,
} from '../api/client';
import { onCheckOk, suspect } from '../api/connection';
import i18n from '../i18n';
import { AuthContext } from './useAuth';

// Resolves after the next check that finds the platform reachable.
const nextCheckOk = () =>
  new Promise((resolve) => {
    const stop = onCheckOk(() => {
      stop();
      resolve();
    });
  });

// The API stores "system"; Mantine calls it "auto".
const toColorScheme = (theme) => (theme === 'system' ? 'auto' : theme);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState('loading'); // loading | anonymous | authenticated
  // Whoever signs in next may be somebody else: the guards do not keep the page for them.
  const [loggedOut, setLoggedOut] = useState(false);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { colorScheme, setColorScheme } = useMantineColorScheme();

  const signIn = useCallback((session) => {
    setAccessToken(session.access_token);
    setUser(session.user);
    setStatus('authenticated');
    setLoggedOut(false);
  }, []);

  const signOut = useCallback(() => {
    setAccessToken(null);
    setUser(null);
    setStatus('anonymous');
    queryClient.clear();
  }, [queryClient]);

  // Restore the session from the refresh cookie on load. When the platform cannot be reached the
  // session is unknown, not over: the status stays `loading` (never the sign-in page) under the
  // connection layer, and the refresh runs again once the platform answers.
  useEffect(() => {
    let active = true;
    const anonymous = () => {
      setUser(null);
      setStatus('anonymous');
    };

    const restore = async (retried = false) => {
      try {
        const session = await refreshSession();
        if (active) signIn(session);
      } catch (error) {
        if (!active) return;
        // Only a failure that asks for a check waits for it: a connection problem, or the platform's
        // own 500/503 (a database outage). 401, 429 and the rest end here, as before.
        if (!isConnectionProblem(error) && ![500, 503].includes(error?.status)) return anonymous();
        const connection = await suspect();
        if (!active) return;
        if (connection === 'down') {
          // Under the layer until the platform answers, then the same rules again.
          await nextCheckOk();
          if (active) restore();
          return;
        }
        // The platform answers: a one-off drop gets one more try, anything else is a real answer.
        if (isConnectionProblem(error) && !retried) return restore(true);
        anonymous();
      }
    };

    restore();
    return () => {
      active = false;
    };
  }, [signIn]);

  // A session the server ended (expired, revoked, deleted account): back to the login page. Without
  // one to begin with, nobody is moved: the guards send to it, and /activate needs no session.
  const endSession = useEffectEvent(() => {
    const wasSignedIn = status === 'authenticated';
    signOut();
    if (wasSignedIn) navigate('/login', { replace: true });
  });
  useEffect(() => {
    onSessionEnd(() => endSession());
  }, []);

  // The user's saved preferences win over this browser's once they are known, and again whenever
  // the saved value changes. Keyed on the saved values only: a choice made in a menu applies at once
  // and must not be undone while it is being saved. The scheme is set only on a real change, since
  // each setColorScheme call switches off every CSS transition for a moment (it would cut the
  // navigation's animations); setColorScheme is a new function every render, hence the effect event.
  const language = user?.language;
  const theme = user?.theme;
  const applyTheme = useEffectEvent((saved) => {
    const scheme = toColorScheme(saved);
    if (colorScheme !== scheme) setColorScheme(scheme);
  });

  useEffect(() => {
    if (language && i18n.resolvedLanguage !== language) i18n.changeLanguage(language);
  }, [language]);

  useEffect(() => {
    if (theme) applyTheme(theme);
  }, [theme]);

  const value = useMemo(() => {
    const loginStart = (email) => api('/auth/login/start', { method: 'POST', body: { email } });

    const loginVerify = async ({ email, code, password }) => {
      const result = await api('/auth/login/verify', {
        method: 'POST',
        body: code === undefined ? { email, password } : { email, code },
      });
      signIn(result);
      return result;
    };

    // The account to link to the identity the person came back with, which travels in a cookie:
    // `{ email, method }`. Asking sends the code, if it uses one.
    const linkStart = () => api('/auth/oidc/link/start', { method: 'POST' });
    // `{ code }` or `{ password }`: from now on that account signs in with the provider.
    const linkAccount = async (proof) =>
      signIn(await api('/auth/oidc/link', { method: 'POST', body: proof }));

    // The first administrator, over the password of the server's `.env`.
    const setUp = async (body) => signIn(await api('/auth/setup', { method: 'POST', body }));

    // From the link of an email. Somebody else may be signed in here: nothing of theirs stays.
    const choosePassword = async (body) => {
      const session = await api('/auth/password-link', { method: 'POST', body });
      queryClient.clear();
      signIn(session);
    };

    const updateProfile = async (changes) => {
      const updated = await api('/auth/me', { method: 'PATCH', body: changes });
      setUser(updated);
      return updated;
    };

    // The server ends every other session and answers with a new one for this browser.
    const changePassword = async (body) => {
      const session = await api('/auth/change-password', { method: 'POST', body });
      signIn(session);
      return session;
    };

    // Creates or changes the PIN that opens doors.
    const savePin = async (body) => setUser(await api('/auth/pin', { method: 'PUT', body }));
    const sendPinCode = () => api('/auth/pin/code', { method: 'POST' });
    // What a refused command said about it.
    const markPin = (pin) => setUser((current) => ({ ...current, pin }));

    const logout = async () => {
      try {
        await api('/auth/logout', { method: 'POST' });
      } catch {
        // Offline or server error: the local session ends anyway; the cookie expires on its own.
      }
      setLoggedOut(true);
      signOut();
      navigate('/login', { replace: true });
    };

    return {
      user,
      status,
      loggedOut,
      isNew: Boolean(user && !user.first_name && !user.last_name),
      loginStart,
      loginVerify,
      linkStart,
      linkAccount,
      setUp,
      choosePassword,
      updateProfile,
      changePassword,
      savePin,
      sendPinCode,
      markPin,
      logout,
    };
  }, [user, status, loggedOut, signIn, signOut, navigate, queryClient]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
