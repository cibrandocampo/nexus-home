import { PasswordInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';

// A new password, typed twice: `new_password` and `confirm` of a @mantine/form form. The names stay
// the same between visits so that browsers offer to create the password and keep it.
export function NewPasswordFields({ form, inputRef }) {
  const { t } = useTranslation();
  return (
    <>
      <PasswordInput
        label={t('profile.password.new')}
        description={t('profile.password.rules')}
        name="new-password"
        autoComplete="new-password"
        required
        ref={inputRef}
        {...form.getInputProps('new_password')}
      />
      <PasswordInput
        label={t('profile.password.confirm')}
        name="confirm-password"
        autoComplete="new-password"
        required
        {...form.getInputProps('confirm')}
      />
    </>
  );
}
