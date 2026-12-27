// What the browser can check of NewPasswordFields; the server checks the strength.
export const newPasswordRules = (t) => ({
  new_password: (value) => (value ? null : t('welcome.required')),
  confirm: (value, values) =>
    value === values.new_password ? null : t('profile.password.mismatch'),
});

// For `form.onSubmit(save, focusFirstError(form))`: to the first field that has to change.
export const focusFirstError = (form) => (errors) =>
  form.getInputNode(Object.keys(errors)[0])?.focus();
