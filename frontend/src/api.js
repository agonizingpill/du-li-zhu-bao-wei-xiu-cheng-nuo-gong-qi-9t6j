import {session} from './store.js';

export async function request(path, data) {
  const headers = {'Content-Type':'application/json'};
  if (session()) headers.Authorization = 'Bearer ' + session().token;
  const response = await fetch('/api' + path, data === undefined ? {headers} :
    {method:'POST', headers, body:JSON.stringify(data)});
  const payload = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(payload.detail) ? payload.detail.map(x => x.loc.at(-1) + ' ' + x.msg).join(' / ') : payload.detail;
    throw new Error(detail || '请求未完成');
  }
  return payload;
}
