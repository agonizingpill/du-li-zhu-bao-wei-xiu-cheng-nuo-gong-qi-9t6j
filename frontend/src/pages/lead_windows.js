import {request} from '../api.js';
import {actionForm} from '../controls.js';
import {display, el} from '../dom.js';
import {latestWindow} from '../range-ribbon.js';
import {dataView, status, titleBlock} from '../widgets.js';

export const title = '工期区间';
export const key = 'lead_windows';

const ORDER_COLUMNS = [
  ['code', '单号'], ['piece', '饰件编号'], ['state', '状态'], ['backlog', '排队量'],
  ['minutes', '工时(分钟)'], ['mass', '重量(g)'], ['stones', '石数'], ['estimate', '归档区间'],
];

const WINDOW_COLUMNS = [
  {name: 'code', label: '编号'}, {name: 'piece', label: '饰件编号'},
  {name: 'backlog', label: '当前排队单数'}, {name: 'signature', label: '工序快照'},
  {name: 'lower_days', label: 'P20 日数'}, {name: 'upper_days', label: 'P80 日数'},
  {name: 'coverage', label: '留出覆盖'}, {name: 'evidence', label: '模型计算'},
];

const submitAction = {
  name: 'submit_order',
  label: '提交待算单',
  path: '/lead_windows/submit-order',
  fields: [
    {name: 'code', label: '单号', kind: 'text', initial: 'REQ-001'},
    {name: 'piece', label: '饰件编号', kind: 'text', initial: 'JW-001'},
    {name: 'backlog', label: '当前排队单数', kind: 'int', initial: 6},
  ],
  help: '估算使用当前工序快照；工时、重量、石数和排队量都相同的单自动共用一次计算。',
  roles: ['operator', 'reviewer'],
  success: '已提交，等待计算',
};

export async function render(root, role) {
  const canWrite = submitAction.roles.includes(role);
  const notice = status('');
  const ordersPanel = el('section', {class: 'ledger', 'aria-label': '待算单'});
  const windowsPanel = el('section', {class: 'ledger', 'aria-label': '已归档区间'});
  let timer;

  const refreshWindows = async () => {
    try {
      const rows = await request('/lead_windows');
      windowsPanel.replaceChildren(el('h2', {}, '已归档区间'), dataView(rows, WINDOW_COLUMNS, 'table'));
    } catch (error) {
      windowsPanel.replaceChildren(status(error.message, 'error'));
    }
  };

  const act = async (kind, order, estimate) => {
    notice.className = 'status';
    try {
      if (kind === 'withdraw') await request('/lead_windows/withdraw-order', {code: order.code});
      else await request('/lead_windows/archive-order', {code: order.code, estimate});
      notice.textContent = (kind === 'withdraw' ? '已撤回 ' : '已归档 ') + order.code;
      notice.classList.add('ok');
    } catch (error) {
      notice.textContent = error.message;
      notice.classList.add('error');
    }
    await Promise.all([refreshOrders(), refreshWindows()]);
  };

  const orderRow = order => {
    const cells = ORDER_COLUMNS.map(([name]) => el('td', {}, name === 'state'
      ? el('span', {class: 'tag', 'data-state': order.state}, order.state)
      : display(order[name])));
    const ops = [];
    if (canWrite && (order.state === '待算' || order.state === '可归档'))
      ops.push(el('button', {class: 'quiet', onclick: () => act('withdraw', order)}, '撤回'));
    if (canWrite && order.state === '可归档') {
      const input = el('input', {value: 'EST-' + order.code, 'aria-label': '估算编号'});
      ops.push(el('span', {class: 'archive-box'}, input,
        el('button', {class: 'quiet', onclick: () => act('archive', order, input.value.trim())}, '归档')));
    }
    return el('tr', {}, cells, el('td', {class: 'row-ops'}, ops));
  };

  const refreshOrders = async () => {
    clearTimeout(timer);
    try {
      const rows = await request('/lead_windows/orders');
      ordersPanel.replaceChildren(el('h2', {}, '待算单'),
        rows.length
          ? el('div', {class: 'scroll'}, el('table', {},
              el('thead', {}, el('tr', {}, ORDER_COLUMNS.map(([, label]) => el('th', {scope: 'col'}, label)),
                el('th', {scope: 'col'}, '操作'))),
              el('tbody', {}, rows.map(orderRow))))
          : status('暂无待算单。'),
        notice);
      if (rows.some(row => row.state === '待算'))
        timer = setTimeout(() => { if (ordersPanel.isConnected) refreshOrders(); }, 900);
    } catch (error) {
      ordersPanel.replaceChildren(status(error.message, 'error'));
    }
  };

  const actions = canWrite
    ? el('section', {class: 'actions'}, actionForm(submitAction, refreshOrders))
    : null;
  root.replaceChildren(
    titleBlock('工期区间', '工期分位与待算单',
      '工时、重量、石数和排队量都相同的待算单共用一次模型计算；提交人或班长可撤回，也可把算好的区间归档到原饰件。'),
    el('div', {class: 'work stack'}, ordersPanel, actions, windowsPanel));
  await Promise.all([refreshOrders(), refreshWindows()]);
  await latestWindow(root);
}
