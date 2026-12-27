// What to say of an account just saved: whether its link to choose a password was sent
// (`link_sent`, null when none was due).
export function savedMessage(t, { email, link_sent: linkSent }, message) {
  if (linkSent === false) return { color: 'red', message: t('users.link.failed', { email }) };
  if (linkSent) return { color: 'teal', message: t('users.link.willArrive', { email }) };
  return { color: 'teal', message };
}
