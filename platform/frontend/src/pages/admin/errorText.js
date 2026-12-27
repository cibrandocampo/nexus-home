import i18n from '../../i18n';

export function errorText(t, error) {
  const key = `users.errors.${error.code}`;
  return i18n.exists(key) ? t(key) : t('users.errors.generic');
}
