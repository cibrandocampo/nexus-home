import {
  Alert,
  Anchor,
  Button,
  Divider,
  Group,
  Loader,
  PasswordInput,
  PinInput,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { api } from '../api/client';
import { SSO_START_URL, ssoNotice, ssoStep } from '../auth/sso';
import { useAuth } from '../auth/useAuth';
import { AuthLayout } from '../components/AuthLayout';
import { focusOnMount } from '../components/focusOnMount';
import { EMAIL_SHAPE } from './emailShape';
import classes from './LoginPage.module.css';
import { SetupForm } from './SetupForm';

export const RESEND_SECONDS = 30;
const KNOWN_ERRORS = [
  'invalid_email',
  'user_not_found',
  'disposable_email',
  'method_off',
  'not_activated',
  'invalid_credentials',
  'method_mismatch',
  'locked',
  'rate_limited',
  'email_not_configured',
];
// They end the linking: back to the button, saying why.
const LINK_OVER = ['expired', 'method_off'];
// Answers that lead to another step instead of explaining an error.
const STEPS = { approval_pending: 'waiting', setup_required: 'setup' };

function useCountdown() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (seconds <= 0) return undefined;
    const timer = setTimeout(() => setSeconds(seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [seconds]);
  return [seconds, setSeconds];
}

export function LoginPage() {
  const { t } = useTranslation();
  const { loginStart, loginVerify, linkStart, linkAccount } = useAuth();
  const config = useQuery({
    queryKey: ['auth-config'],
    queryFn: ({ signal }) => api('/auth/config', { signal }),
  });

  // How the trip to the identity provider ended, told once: the address forgets it, so that a
  // reload does not tell it again.
  const [searchParams, setSearchParams] = useSearchParams();
  const [arrival] = useState(() => searchParams.get('sso'));
  useEffect(() => {
    if (searchParams.has('sso')) setSearchParams({}, { replace: true });
  }, [searchParams, setSearchParams]);

  // email | linking | otp | password | waiting | setup
  const [step, setStep] = useState(ssoStep(arrival) ?? 'email');
  // `otp` and `password` prove that the account is theirs, to link it, instead of signing in.
  const [linking, setLinking] = useState(false);
  const [notice, setNotice] = useState(ssoStep(arrival) ? null : arrival); // about the SSO button
  const [email, setEmail] = useState('');
  const [secret, setSecret] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [resendIn, setResendIn] = useCountdown();
  const secretInput = useRef(null);

  useEffect(() => {
    if (step === 'otp' || step === 'password') secretInput.current?.focus();
  }, [step]);

  const askForProof = (method) => {
    setSecret('');
    setStep(method);
    if (method === 'otp') setResendIn(RESEND_SECONDS);
  };

  const back = (reason = null) => {
    setStep('email');
    setLinking(false);
    setSecret('');
    setError(reason);
    setNotice(null);
  };

  // Which account it is, once: asking sends the code.
  const linkAsked = useRef(false);
  const askWhichToLink = useEffectEvent(async () => {
    try {
      const account = await linkStart();
      setLinking(true);
      setEmail(account.email);
      askForProof(account.method);
    } catch (err) {
      back();
      setNotice(err.code);
    }
  });
  useEffect(() => {
    if (step !== 'linking' || linkAsked.current) return;
    linkAsked.current = true;
    askWhichToLink();
  }, [step]);

  const run = async (action) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      if (STEPS[err.code]) return setStep(STEPS[err.code]);
      if (linking && LINK_OVER.includes(err.code)) {
        back();
        return setNotice(err.code);
      }
      // Only the email step sends free text the server can reject as invalid.
      const code = err.code === 'validation_error' && step === 'email' ? 'invalid_email' : err.code;
      setError(KNOWN_ERRORS.includes(code) ? code : 'generic');
    } finally {
      setBusy(false);
    }
  };

  const start = () => {
    if (!EMAIL_SHAPE.test(email.trim())) {
      setNotice(null);
      setError('invalid_email');
      return;
    }
    run(async () => {
      const { method } = await loginStart(email.trim());
      if (method === 'sso') setNotice('use_button');
      else askForProof(method);
    });
  };

  const resend = () =>
    run(async () => {
      await (linking ? linkStart() : loginStart(email.trim()));
      setResendIn(RESEND_SECONDS);
    });

  // On success the session exists and AnonymousOnly leaves the login page.
  const verify = () =>
    run(async () => {
      const credentials = step === 'otp' ? { code: secret } : { password: secret };
      await (linking
        ? linkAccount(credentials)
        : loginVerify({ email: email.trim(), ...credentials }));
    });

  const submit = (event) => {
    event.preventDefault();
    if (step === 'email') start();
    else verify();
  };

  if (step === 'setup') {
    return (
      <AuthLayout>
        <SetupForm
          email={email.trim()}
          password={secret}
          onExpired={() => back('invalid_credentials')}
        />
      </AuthLayout>
    );
  }

  if (step === 'waiting') {
    return (
      <AuthLayout>
        <Stack gap="lg">
          <Title order={1} tabIndex={-1} ref={focusOnMount} style={{ outline: 'none' }}>
            {t('login.waiting.title')}
          </Title>
          <Text>{t('login.waiting.text')}</Text>
          <Button variant="default" onClick={() => back()}>
            {t('login.back')}
          </Button>
        </Stack>
      </AuthLayout>
    );
  }

  const ssoName = config.data?.sso_name;
  const provider = ssoName ?? 'SSO'; // when the server does not say its name

  if (step === 'linking') {
    return (
      <AuthLayout>
        <Stack gap="lg" role="status">
          <Title order={1}>{t('login.sso.finishing')}</Title>
          <Loader aria-hidden />
        </Stack>
      </AuthLayout>
    );
  }

  // Until the server says what it allows there is no form that could go away; if it never does, the
  // form shows and its answers explain the rest.
  const loading = step === 'email' && config.isPending;
  const formOff = step === 'email' && config.data?.email_form === false;
  const form = !loading && !formOff;
  const sso = step === 'email' && ssoName;
  const heading = linking
    ? t('login.sso.linkTitle')
    : t(config.data?.allow_self_signup ? 'login.titleSignup' : 'login.title');
  const changeEmail = t(linking ? 'login.back' : 'login.changeEmail');

  return (
    <AuthLayout>
      <form onSubmit={submit} noValidate>
        <Stack gap="lg">
          <Title order={1}>{heading}</Title>

          {loading && <Loader aria-label={t('common.loading')} />}
          {formOff && !sso && <Text>{t('login.noMethod')}</Text>}

          {step === 'email' && !loading && notice && (
            <Alert color="red" role="alert">
              {t(ssoNotice(notice), { name: provider })}
            </Alert>
          )}
          {sso && (
            <Button component="a" href={SSO_START_URL} className={classes.sso}>
              {t('login.sso.signIn', { name: ssoName })}
            </Button>
          )}
          {sso && form && <Divider label={t('login.sso.or')} />}

          {step === 'email' && form && (
            <>
              <Text c="dimmed">{t('login.emailHelp')}</Text>
              <TextInput
                label={t('login.email')}
                type="email"
                autoComplete="username"
                spellCheck={false}
                autoCapitalize="off"
                required
                value={email}
                onChange={(e) => setEmail(e.currentTarget.value)}
              />
            </>
          )}

          {step === 'otp' && (
            <>
              {linking ? (
                <Text className={classes.email}>
                  {t('login.sso.linkWithCode', { email, name: provider })}
                </Text>
              ) : (
                <Stack gap={2}>
                  <Text>{t('login.codeSentTo')}</Text>
                  <Text fw={600} className={classes.email}>
                    {email.trim()}
                  </Text>
                  <Text c="dimmed" size="sm">
                    {t('login.codeValid')}
                  </Text>
                </Stack>
              )}
              <Stack gap={4}>
                <Text id="login-code-label" fw={500} size="sm">
                  {t('login.code')}
                </Text>
                <PinInput
                  // A fixed id: without it Mantine generates one after mounting and rebuilds the
                  // inputs, which drops the focus just moved to the first digit.
                  id="login-code"
                  length={6}
                  type="number"
                  oneTimeCode
                  value={secret}
                  onChange={setSecret}
                  ref={secretInput}
                  placeholder=""
                  aria-labelledby="login-code-label"
                  getInputProps={(index) => ({
                    'aria-label': t('login.codeDigit', { position: index + 1, total: 6 }),
                  })}
                />
              </Stack>
              <Group justify="space-between">
                <Anchor component="button" type="button" onClick={() => back()}>
                  {changeEmail}
                </Anchor>
                {resendIn > 0 ? (
                  <Text c="dimmed" size="sm" aria-live="polite">
                    {t('login.resendIn', { seconds: resendIn })}
                  </Text>
                ) : (
                  <Anchor component="button" type="button" onClick={resend} disabled={busy}>
                    {t('login.resend')}
                  </Anchor>
                )}
              </Group>
            </>
          )}

          {step === 'password' && (
            <>
              {linking ? (
                <Text className={classes.email}>
                  {t('login.sso.linkWithPassword', { email, name: provider })}
                </Text>
              ) : (
                <Stack gap={2}>
                  <Text>{t('login.passwordFor')}</Text>
                  <Text fw={600} className={classes.email}>
                    {email.trim()}
                  </Text>
                </Stack>
              )}
              {/* Lets password managers tie the password to the account. */}
              <input
                type="text"
                name="username"
                autoComplete="username"
                value={email.trim()}
                readOnly
                hidden
              />
              <PasswordInput
                label={t('login.password')}
                autoComplete="current-password"
                required
                value={secret}
                onChange={(e) => setSecret(e.currentTarget.value)}
                ref={secretInput}
              />
              <Anchor component="button" type="button" onClick={() => back()}>
                {changeEmail}
              </Anchor>
            </>
          )}

          {error && (
            <Alert color="red" role="alert">
              {t(`login.errors.${error}`)}
            </Alert>
          )}

          {form && (
            <Button
              type="submit"
              variant={sso ? 'default' : 'filled'}
              loading={busy}
              disabled={
                step === 'email' ? !email.trim() : step === 'otp' ? secret.length !== 6 : !secret
              }
            >
              {t(step === 'email' ? 'login.continue' : linking ? 'login.sso.link' : 'login.signIn')}
            </Button>
          )}
        </Stack>
      </form>
    </AuthLayout>
  );
}
