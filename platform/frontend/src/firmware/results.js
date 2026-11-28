// An update's result in words: ok, wrong_version, timeout, interrupted, or failed:<code> with the
// board's or the platform's code (firmware.failures.<code>, else errors.<code>, else generic).
export function resultText(t, i18n, update) {
  const { result } = update;
  if (!result.startsWith('failed:')) {
    return t(`firmware.results.${result}`, {
      from: update.from_version,
      to: update.to_version,
      defaultValue: t('firmware.results.failed', { reason: t('errors.generic') }),
    });
  }
  const code = result.slice('failed:'.length);
  const reason = i18n.exists(`firmware.failures.${code}`)
    ? t(`firmware.failures.${code}`)
    : i18n.exists(`errors.${code}`)
      ? t(`errors.${code}`)
      : t('errors.generic');
  return t('firmware.results.failed', { reason });
}

export function resultColor(result) {
  return result === 'ok' ? 'teal' : 'red';
}
