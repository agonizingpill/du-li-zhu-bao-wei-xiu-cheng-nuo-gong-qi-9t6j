export const ROLES = Object.freeze({operator: '作业员', reviewer: '复核员', viewer: '只读访客'});
export function session() {
  try { return JSON.parse(sessionStorage.getItem('session')); } catch { return null; }
}
export function setSession(value) {
  if (value) sessionStorage.setItem('session', JSON.stringify(value));
  else sessionStorage.removeItem('session');
}
