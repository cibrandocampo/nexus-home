// How an account signs in; with SSO, also as whom.
export const methodOf = (t, user) =>
  user.external_username
    ? t('users.ssoAs', { username: user.external_username })
    : t(`users.method.${user.auth_method}`);
