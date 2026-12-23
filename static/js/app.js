import { api } from './api.js';
import { DEPARTMENTS, awningStrip, classify, emptyShelf, icon, productArt, ring, seal, storefront } from './art.js';

let user;
const app = document.getElementById('app'), LEVELS = ['Public', 'Confidential', 'Secret'];
const ROLES = { cashier: 'Cashier', manager: 'Manager', it_admin: 'IT admin' };
const LOW = 10; // fewer than this many in stock counts as low

/* ---------- small helpers ---------- */
function h(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids.flat(3).filter(k => k != null && k !== false));
  return e;
}
const div = (cls, ...kids) => h('div', { className: cls }, ...kids);
const words = s => { const t = String(s ?? '').replaceAll('_', ' '); return t.charAt(0).toUpperCase() + t.slice(1); };
const rs = n => 'Rs ' + Number(n || 0).toLocaleString('en-PK', { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 });
const when = t => {
  if (!t) return '';
  const d = new Date(t);
  return /T.*Z$/.test(t) && !isNaN(d) ? d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : t;
};
const size = b => b == null ? '' : b < 1024 ? b + ' bytes' : b < 1048576 ? (b / 1024).toFixed(1) + ' KB' : (b / 1048576).toFixed(1) + ' MB';
const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
const fd = o => { const d = new FormData(); Object.entries(o).forEach(([k, v]) => d.append(k, v)); return d; };

let toastTimer;
const toast = (m, bad) => {
  const t = document.getElementById('toast');
  t.replaceChildren(icon(bad ? 'alert' : 'check'), h('span', {}, m)); t.className = bad ? 'bad' : '';
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.replaceChildren(), 4500);
};
const signedOut = e => { if (e.status !== 401 || !user) return false; user = null; closeDialogs(); login('Your session has ended. Sign in again.'); return true; };
// Runs an action, stops double clicks while it works, and shows any error.
const run = (fn, onError) => async ev => {
  ev?.preventDefault();
  const b = ev?.submitter || ev?.currentTarget;
  if (b) b.disabled = true;
  try { await fn(); } catch (e) { if (!signedOut(e)) (onError || (m => toast(m, true)))(e.message); }
  finally { if (b) b.disabled = false; }
};
const btn = (text, fn, cls = '', ico) => h('button', { type: 'button', className: cls, onclick: run(fn) }, ico && icon(ico), text);
const pill = (text, cls) => h('span', { className: 'pill ' + cls }, text);
const notice = (ok, title, ...more) => div('notice ' + (ok ? 'ok' : 'bad'), seal(ok), div('', h('strong', {}, title), more));
const empty = text => div('empty', emptyShelf(), h('p', {}, text));
function save({ blob, name }) { const a = h('a', { href: URL.createObjectURL(blob), download: name || 'download' }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }

/* ---------- forms and dialogs ---------- */
function filePicker(attrs) {
  const text = h('span', { className: 'drop-text' }, 'Choose a file or drop it here');
  const input = h('input', { type: 'file', required: true, ...attrs, onchange: () => { text.textContent = input.files[0]?.name || 'Choose a file or drop it here'; zone.classList.toggle('full', !!input.files[0]); } });
  const zone = h('span', { className: 'drop' }, icon('upload'), text, input);
  zone.ondragenter = () => zone.classList.add('over');
  zone.ondragleave = zone.ondrop = () => zone.classList.remove('over');
  return [zone, input];
}
// field: [name, label, type or options, value, extra input attributes]
function form(fields, label, done, cls = '') {
  const els = {}, err = h('p', { className: 'err', role: 'alert' });
  const f = h('form', { className: cls }, fields.map(([n, l, t = 'text', v, attrs]) => {
    let show, i;
    if (t === 'file') [show, i] = filePicker(attrs);
    else if (Array.isArray(t)) i = h('select', {}, t.map(o => { const [val, txt] = [].concat(o); return h('option', { value: val }, txt ?? val); }));
    else i = h('input', { type: t, required: true, ...(t === 'number' && { min: 0, step: 'any' }), ...attrs });
    if (v != null) i.value = v;
    els[n] = i;
    if (t === 'password') {
      const eye = h('button', { type: 'button', className: 'eye', ariaLabel: 'Show password', onclick: () => { i.type = i.type === 'password' ? 'text' : 'password'; eye.ariaLabel = i.type === 'password' ? 'Show password' : 'Hide password'; eye.classList.toggle('on', i.type === 'text'); } }, icon('eye'));
      show = h('span', { className: 'with-eye' }, i, eye);
    }
    return h('label', {}, h('span', {}, l), show || i);
  }), err, h('button', { className: 'primary' }, label));
  const values = () => Object.fromEntries(Object.entries(els).map(([n, i]) => [n, i.type === 'file' ? i.files[0] : i.type === 'number' ? +i.value : i.value]));
  f.onsubmit = run(() => { err.textContent = ''; return done(values()); }, m => { err.textContent = m; });
  return f;
}
const closeDialogs = () => document.querySelectorAll('dialog').forEach(d => d.close());
function dialog(title, ...body) {
  const d = h('dialog', { ariaLabel: title, onclose: () => d.remove(), onclick: e => { if (e.target === d) d.close(); } },
    div('sheet', div('sheet-head', h('h2', {}, title), h('button', { type: 'button', className: 'ghost round', ariaLabel: 'Close', onclick: () => d.close() }, icon('close'))), ...body));
  document.body.append(d); d.showModal();
  return d;
}
// Opens a form in a dialog. The dialog closes only when the action worked.
function ask(title, fields, label, done, intro) {
  const d = dialog(title, intro && h('p', { className: 'soft' }, intro), form(fields, label, async v => { if (await done(v) !== false) d.close(); }));
  return d;
}
function sure(title, text, label, fn) {
  const err = h('p', { className: 'err', role: 'alert' });
  const d = dialog(title, h('p', {}, text), err, div('row end', btn('Cancel', () => d.close(), 'ghost'),
    h('button', { type: 'button', className: 'danger', onclick: run(async () => { await fn(); d.close(); }, m => { err.textContent = m; }) }, label)));
}

/* ---------- shared page parts ---------- */
function tabs(list) {
  const body = div('tab-body');
  const bar = h('div', { className: 'tabs' }, list.map(([name, make], n) => h('button', { type: 'button', onclick: () => open(n) }, name)));
  const open = n => { [...bar.children].forEach((b, i) => { b.ariaPressed = String(i === n); }); body.replaceChildren(...[list[n][1]()].flat()); };
  open(0);
  return [bar, body];
}
const searchBox = (placeholder, oninput) => h('span', { className: 'search' }, icon('search'), h('input', { type: 'search', placeholder, ariaLabel: placeholder, oninput: e => oninput(e.target.value) }));
function chips(names, pick) {
  const bar = h('div', { className: 'chips' }, names.map((n, i) => h('button', { type: 'button', ariaPressed: String(!i), onclick: e => { [...bar.children].forEach(b => { b.ariaPressed = String(b === e.currentTarget); }); pick(n); } }, n)));
  return bar;
}
// columns: [heading, row => content, css class]
const table = (cols, rows, rowCls) => div('scroll', h('table', {},
  h('thead', {}, h('tr', {}, cols.map(([c, , cls]) => h('th', { className: cls || '' }, c)))),
  h('tbody', {}, rows.map(r => h('tr', { className: rowCls?.(r) || '' }, cols.map(([, get, cls]) => h('td', { className: cls || '' }, get(r))))))));
const avatar = name => { const n = [...String(name)].reduce((s, c) => s + c.charCodeAt(0), 0) % 6; return h('span', { className: 'avatar a' + n }, String(name).split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase()); };
const stat = (label, value, ico, cls = '') => div('stat ' + cls, h('span', { className: 'stat-icon' }, icon(ico)), h('b', {}, value), h('span', {}, label));
const stampFor = level => h('span', { className: 'stamp ' + String(level).toLowerCase() }, level);

// A paper receipt for a finished bill.
function receiptFor(bill, customers, products) {
  const customer = customers.find(c => c.id === bill.customer_id)?.name || 'Customer ' + bill.customer_id;
  const lines = (bill.items || []).map(i => { const p = products.find(p => p.id === i.product_id); return { name: i.name || p?.name || 'Item ' + i.product_id, qty: i.qty, total: i.line_total ?? (p?.price || 0) * i.qty }; });
  return div('receipt paper' + (bill.status === 'void' ? ' voided' : ''),
    div('receipt-head', h('strong', {}, 'HomeMart'), h('span', {}, `Bill ${bill.id}`)),
    h('p', { className: 'line' }, 'Customer', h('span', {}, customer)),
    bill.created_at && h('p', { className: 'line' }, 'Date', h('span', {}, when(bill.created_at))),
    h('hr'), lines.map(l => h('p', { className: 'line' }, `${l.qty} × ${l.name}`, h('span', {}, rs(l.total)))), h('hr'),
    bill.subtotal != null && h('p', { className: 'line' }, 'Subtotal', h('span', {}, rs(bill.subtotal))),
    h('p', { className: 'line' }, 'Discount', h('span', {}, `${bill.discount_percent}%`)),
    h('p', { className: 'total' }, 'Total', h('span', {}, rs(bill.total))),
    bill.status === 'void' && div('void-stamp', 'Void'),
    bill.void_reason && h('p', { className: 'soft' }, 'Reason: ' + bill.void_reason));
}

/* ---------- pages ---------- */
const pages = {
  async billing() {
    const [{ products }, { customers }, { bills }] = await Promise.all(['products', 'customers', 'bills'].map(p => api('GET', p)));
    const history = () => {
      if (!bills.length) return empty('No bills yet. A bill appears here as soon as it is created.');
      const paid = bills.filter(b => b.status !== 'void');
      return [div('stats', stat('Paid bills', paid.length, 'billing'), stat('Sales', rs(paid.reduce((s, b) => s + b.total, 0)), 'check', 'green'), stat('Void bills', bills.length - paid.length, 'alert', 'red')),
        table([['Bill', b => h('strong', {}, '#' + b.id)], ['Customer', b => customers.find(c => c.id === b.customer_id)?.name || b.customer_id], ['Date', b => when(b.created_at)],
          ['Discount', b => b.discount_percent > 20 ? pill(b.discount_percent + '%', 'warn') : b.discount_percent + '%', 'num'], ['Total', b => h('strong', {}, rs(b.total)), 'num'],
          ['Status', b => b.status === 'void' ? pill('Void', 'bad') : pill(words(b.status), 'ok')],
          ['', b => div('row end', btn('View', () => { dialog('Bill ' + b.id, receiptFor(b, customers, products)); }, 'ghost small'),
            user.role === 'manager' && b.status !== 'void' && btn('Void', () => { ask('Void bill ' + b.id, [['reason', 'Reason']], 'Void this bill', async v => { await api('POST', `bills/${b.id}/void`, v); toast('Bill voided. An alert was raised.'); route(); }, 'The items go back into stock and a security alert is raised.'); }, 'ghost small danger-text'))]], bills, b => b.status === 'void' && 'dim')];
    };
    if (user.role !== 'cashier') return history();

    const items = [], shelf = div('shelf'), receipt = div('receipt'), jump = h('button', { type: 'button', className: 'jump', onclick: () => receipt.scrollIntoView({ behavior: 'smooth' }) });
    let q = '', dept = 'All', discount = 0;
    const cust = h('select', { ariaLabel: 'Customer' }, customers.map(c => h('option', { value: c.id }, c.name)));
    const setQty = (p, qty) => {
      const at = items.findIndex(i => i.p === p);
      if (qty > p.stock) { toast(`Only ${p.stock} of ${p.name} in stock.`, true); qty = p.stock; }
      if (!Number.isInteger(qty) || qty < 1) { if (at >= 0) items.splice(at, 1); }
      else if (at >= 0) items[at].qty = qty; else items.push({ p, qty });
      draw(); count(p);
    };
    const tiles = new Map(products.map(p => {
      const out = p.stock < 1, n = h('span', { className: 'in-bill' });
      const t = h('button', { type: 'button', className: 'good-tile' + (out ? ' out' : ''), disabled: out, title: p.name, onclick: () => setQty(p, (items.find(i => i.p === p)?.qty || 0) + 1) },
        n, h('span', { className: 'stand' }, productArt(p)), h('span', { className: 'ledge' }, h('span', { className: 'tag' }, rs(p.price))),
        h('span', { className: 'good-name' }, p.name), h('span', { className: 'soft' + (p.stock < LOW ? ' low-text' : '') }, out ? 'Out of stock' : p.stock + ' in stock'));
      return [p, { t, n, dept: classify(p.name).dept, text: (p.sku + ' ' + p.name).toLowerCase() }];
    }));
    const count = p => { const c = items.find(i => i.p === p)?.qty, { t, n } = tiles.get(p); n.textContent = c || ''; t.classList.toggle('picked', !!c); };
    const drawShelf = () => {
      const seen = [...tiles.values()].filter(x => (dept === 'All' || x.dept === dept) && x.text.includes(q.trim().toLowerCase()));
      shelf.replaceChildren(...(seen.length ? seen.map(x => x.t) : [empty('No product matches. Try another word or department.')]));
    };
    const total = h('span'), list = div('lines'), warn = h('p', { className: 'warn-line' }, icon('alert'), 'A discount above 20% raises a security alert.'), subLine = h('p', { className: 'line' });
    const disc = h('input', { type: 'number', min: 0, max: 100, step: 'any', value: 0, ariaLabel: 'Discount percent', oninput: () => { discount = Math.min(100, Math.max(0, +disc.value || 0)); sums(); } });
    const quick = [0, 5, 10, 20].map(d => h('button', { type: 'button', className: 'small', onclick: () => { disc.value = discount = d; sums(); } }, d + '%'));
    const sums = () => {
      const sub = items.reduce((s, i) => s + i.p.price * i.qty, 0), t = sub * (1 - discount / 100);
      total.textContent = rs(Math.round(t * 100) / 100); warn.hidden = discount <= 20;
      quick.forEach((b, i) => { b.ariaPressed = String([0, 5, 10, 20][i] === discount); });
      subLine.replaceChildren('Subtotal', h('span', {}, rs(sub)));
      jump.hidden = !items.length; jump.textContent = `View bill: ${plural(items.reduce((s, i) => s + i.qty, 0), 'item')}, ${total.textContent}`;
    };
    const draw = () => {
      list.replaceChildren(...(items.length ? items.map(({ p, qty }) => div('bill-line', productArt(p), div('bill-name', p.name, h('span', { className: 'soft' }, rs(p.price * qty))),
        div('stepper', h('button', { type: 'button', ariaLabel: 'One less ' + p.name, onclick: () => setQty(p, qty - 1) }, icon('minus')),
          h('input', { type: 'number', min: 1, max: p.stock, value: qty, ariaLabel: 'Quantity of ' + p.name, onchange: e => setQty(p, +e.target.value) }),
          h('button', { type: 'button', ariaLabel: 'One more ' + p.name, onclick: () => setQty(p, qty + 1) }, icon('plus'))),
        h('button', { type: 'button', className: 'ghost round small', ariaLabel: 'Remove ' + p.name, onclick: () => setQty(p, 0) }, icon('close'))))
        : [h('p', { className: 'soft center' }, 'Tap a product on the shelf to start the bill.')]));
      sums();
    };
    receipt.append(div('receipt-head', h('strong', {}, 'HomeMart'), h('span', {}, 'New bill')), h('label', {}, h('span', {}, 'Customer'), cust), list,
      div('discount', h('span', {}, 'Discount %'), disc, div('quick', quick)), warn, subLine, h('p', { className: 'total' }, 'Total', total),
      btn('Create bill', async () => {
        if (!items.length || !cust.value) return toast('Choose a customer and add an item.', true);
        const { bill } = await api('POST', 'bills', { customer_id: +cust.value, items: items.map(i => ({ product_id: i.p.id, qty: i.qty })), discount_percent: discount });
        await route(); dialog('Bill created', receiptFor(bill, customers, products));
      }, 'primary wide'));
    draw(); drawShelf();
    return tabs([['New bill', () => [div('till', div('', div('filters', searchBox('Search name or SKU', v => { q = v; drawShelf(); }), chips(['All', ...DEPARTMENTS], d => { dept = d; drawShelf(); })), shelf), receipt), jump]], [`Bill history (${bills.length})`, history]]);
  },

  async products() {
    const { products } = await api('GET', 'products'), mgr = user.role === 'manager', list = div('');
    let q = '', dept = 'All', onlyLow = false;
    const low = products.filter(p => p.stock < LOW).length, top = Math.max(1, ...products.map(p => p.stock));
    const fields = p => [['name', 'Name', 'text', p?.name], ['price', 'Price (Rs)', 'number', p?.price], ['stock', 'Stock', 'number', p?.stock, { step: 1 }]];
    const bar = p => { const fill = h('i'); fill.style.width = Math.max(2, p.stock / top * 100) + '%'; return div('stock', h('b', {}, p.stock), h('span', { className: 'meter' }, fill), p.stock < LOW && pill(p.stock ? 'Low' : 'Out', 'warn')); };
    const draw = () => {
      const seen = products.filter(p => (p.sku + p.name).toLowerCase().includes(q.trim().toLowerCase()) && (dept === 'All' || classify(p.name).dept === dept) && (!onlyLow || p.stock < LOW));
      list.replaceChildren(seen.length ? table([['Product', p => div('product-cell', h('span', { className: 'thumb' }, productArt(p)), div('', h('strong', {}, p.name), h('span', { className: 'soft' }, classify(p.name).dept)))],
        ['SKU', p => h('code', {}, p.sku)], ['Price', p => h('span', { className: 'tag' }, rs(p.price)), 'num'], ['Stock', bar],
        ...(mgr ? [['', p => div('row end', btn('Edit', () => { ask('Edit ' + p.name, [...fields(p), ['reason', 'Reason for change']], 'Save changes', async v => { await api('PUT', 'products/' + p.id, v); toast('Product saved'); route(); }); }, 'ghost small'))]] : [])], seen, p => p.stock < LOW && 'low') : empty('No product matches these filters.'));
    };
    draw();
    const lowBtn = h('button', { type: 'button', className: 'toggle', ariaPressed: 'false', onclick: () => { onlyLow = !onlyLow; lowBtn.ariaPressed = String(onlyLow); draw(); } }, 'Low stock only');
    return [mgr && div('page-actions', btn('Add product', () => { ask('Add product', [['sku', 'SKU'], ...fields()], 'Add product', async v => { await api('POST', 'products', v); toast('Product added'); route(); }); }, 'primary', 'plus')),
      div('stats', stat('Products', products.length, 'products'), stat('Items in stock', products.reduce((s, p) => s + p.stock, 0).toLocaleString('en-PK'), 'check', 'green'), stat(`Low stock (fewer than ${LOW})`, low, 'alert', low ? 'red' : '')),
      div('filters', searchBox('Search name or SKU', v => { q = v; draw(); }), lowBtn, chips(['All', ...DEPARTMENTS], d => { dept = d; draw(); })), list];
  },

  async import() {
    const { suppliers } = await api('GET', 'suppliers'), a = div('outcome'), b = div('outcome');
    const rejected = rows => rows.length ? table([['Row', r => r.row], ['Reason', r => r.reason]], rows) : null;
    return div('two', h('section', { className: 'card' }, h('h2', {}, icon('products'), 'Product CSV'), h('p', { className: 'soft' }, 'Add or update many products at once. The first line must be sku,name,price,stock.'),
      form([['file', 'CSV file', 'file', null, { accept: '.csv' }]], 'Import products', async v => {
        a.replaceChildren(); const r = await api('POST', 'products/import', fd(v));
        a.replaceChildren(...[notice(true, `${r.added} added, ${r.updated} updated, ${r.rejected.length} rejected`), rejected(r.rejected)].filter(Boolean));
      }), a),
    h('section', { className: 'card' }, h('h2', {}, icon('suppliers'), 'Supplier price list'), h('p', { className: 'soft' }, 'Prices change only if the signature proves that the list came from the supplier.'),
      form([['id', 'Supplier', suppliers.map(s => [s.id, s.name])], ['file', 'Price list (CSV)', 'file', null, { accept: '.csv' }], ['signature', 'Signature file', 'file']], 'Verify and import', async ({ id, ...v }) => {
        b.replaceChildren(); const r = await api('POST', `suppliers/${id}/price-list`, fd(v));
        b.replaceChildren(...[notice(r.valid, r.valid ? 'Signature valid' : 'Tampered: signature does not match', h('p', {}, r.valid ? `${r.updated} updated, ${r.rejected.length} rejected` : 'Nothing was imported.')), rejected(r.rejected)].filter(Boolean));
      }), b));
  },

  async customers() {
    const { customers } = await api('GET', 'customers'), grid = div('cards');
    const fields = c => [['name', 'Name', 'text', c?.name], ['phone', c ? 'Phone (enter full number)' : 'Phone', 'tel'], ['address', 'Address', 'text', c?.address]];
    const draw = (q = '') => {
      const seen = customers.filter(c => (c.name + ' ' + c.address).toLowerCase().includes(q.trim().toLowerCase()));
      grid.replaceChildren(...(seen.length ? seen.map(c => h('article', { className: 'card person' }, avatar(c.name), div('', h('h3', {}, c.name), h('p', {}, icon('lock'), h('span', { title: 'The full number is encrypted' }, c.phone)), h('p', {}, icon('pin'), c.address)),
        user.role === 'manager' && btn('Edit', () => { ask('Edit customer', fields(c), 'Save changes', async v => { await api('PUT', 'customers/' + c.id, v); toast('Customer saved'); route(); }); }, 'ghost small'))) : [empty(customers.length ? 'No customer matches.' : 'No customers yet. Add the first one.')]));
    };
    draw();
    return [div('page-actions', btn('Add customer', () => { ask('Add customer', fields(), 'Add customer', async v => { await api('POST', 'customers', v); toast('Customer added'); route(); }); }, 'primary', 'plus')),
      div('filters', searchBox('Search customers', draw)), grid];
  },

  async suppliers() {
    const { suppliers } = await api('GET', 'suppliers');
    return [div('page-actions', btn('Add supplier', () => { ask('Add supplier', [['name', 'Name'], ['public_key_pem', 'Public key (PEM file)', 'file']], 'Add supplier', async v => { await api('POST', 'suppliers', { name: v.name, public_key_pem: await v.public_key_pem.text() }); toast('Supplier added'); route(); }); }, 'primary', 'plus')),
      suppliers.length ? div('cards', suppliers.map(s => h('article', { className: 'card person' }, h('span', { className: 'avatar square' }, icon('suppliers')), div('', h('h3', {}, s.name), h('p', {}, 'Supplier ' + s.id), h('p', {}, icon('lock'), 'Public key on file'))))) : empty('No suppliers yet. Add the first one.')];
  },

  async orders() {
    const mgr = user.role === 'manager', out = div('outcome'), view = [];
    const check = h('section', { className: 'card' }, h('h2', {}, icon('security'), 'Verify an order'), h('p', { className: 'soft' }, 'Choose a downloaded order file to find out if anyone changed it.'),
      form([['file', 'Signed order (JSON)', 'file', null, { accept: '.json' }]], 'Verify signature', async v => {
        out.replaceChildren(); let j;
        try { j = JSON.parse(await v.file.text()); } catch { throw new Error('This file is not a signed order.'); }
        const r = await api('POST', 'orders/verify', { order: j?.order, signature: j?.signature });
        out.replaceChildren(notice(r.valid, r.valid ? 'Signature valid' : 'Invalid or tampered order', h('p', {}, r.valid ? 'This order is exactly as it was signed.' : 'Do not use this file. An alert was raised.')));
      }), out);
    if (mgr) {
      const [{ orders }, { suppliers }, { products }] = await Promise.all(['orders', 'suppliers', 'products'].map(p => api('GET', p)));
      view.push(div('page-actions', btn('Create order', () => { ask('Create order', [['s', 'Supplier', suppliers.map(s => [s.id, s.name])], ['p', 'Product', products.map(p => [p.id, p.name])], ['q', 'Quantity', 'number', 1, { min: 1, step: 1 }]], 'Create and sign',
        async v => { await api('POST', 'orders', { supplier_id: +v.s, items: [{ product_id: +v.p, qty: v.q }] }); toast('Order created and signed'); route(); }); }, 'primary', 'plus')));
      view.push(div('split', orders.length ? div('stack', orders.map(o => h('article', { className: 'card order' }, div('order-main', h('h3', {}, 'Order ' + o.id), h('p', { className: 'soft' }, [suppliers.find(s => s.id === o.supplier_id)?.name || 'Supplier ' + o.supplier_id, when(o.created_at)].filter(Boolean).join(', ')),
        (o.items || []).map(i => { const p = products.find(p => p.id === i.product_id) || { sku: i.sku, name: i.name || 'Item' }; return div('order-item', productArt(p), h('span', {}, `${i.qty} × ${i.name || p.name}`)); }),
        btn('Download', async () => save(await api('GET', `orders/${o.id}/download`)), 'ghost small')), div('sealed', seal(true), h('span', {}, 'Signed'))))) : empty('No orders yet. Create the first one.'), check));
      return view;
    }
    return div('narrow', check);
  },

  async documents() {
    const { documents } = await api('GET', 'documents'), max = LEVELS.indexOf(user.clearance);
    const mine = documents.filter(d => LEVELS.indexOf(d.level) <= max);
    const check = d => { const out = div('outcome'); dialog('Check ' + (d.filename || d.id), h('p', { className: 'soft' }, 'Choose your copy of the file. HomeMart compares its fingerprint with the stored one.'), form([['file', 'Your copy', 'file']], 'Compare', async v => {
      out.replaceChildren(); const r = await api('POST', `documents/${d.id}/check`, fd(v));
      out.replaceChildren(notice(r.match, r.match ? 'Files match' : 'Files differ'), div('hashes', h('span', {}, 'Stored'), h('code', {}, r.stored_sha256), h('span', {}, 'Yours'), h('code', {}, r.given_sha256)));
    }), out); };
    return [div('page-actions', btn('Upload document', () => { ask('Upload document', [['file', 'File', 'file'], ['level', 'Security level', LEVELS.slice(0, max + 1)]], 'Upload', async v => { await api('POST', 'documents', fd(v)); toast('Document uploaded'); route(); }); }, 'primary', 'upload')),
      div('clearance', h('span', {}, 'Your clearance'), LEVELS.map((l, i) => h('span', { className: 'step' + (i <= max ? ' on' : '') }, i > max && icon('lock'), l))),
      mine.length ? div('cards docs', mine.map(d => h('article', { className: 'card doc ' + d.level.toLowerCase() }, div('doc-top', h('span', { className: 'ext' }, (String(d.filename).split('.').pop() || 'file').slice(0, 4).toUpperCase()), stampFor(d.level)), h('h3', {}, d.filename), h('p', { className: 'soft' }, [size(d.size_bytes), when(d.created_at)].filter(Boolean).join(', ')),
        div('row', btn('Download', async () => save(await api('GET', `documents/${d.id}/download`)), 'ghost small'), btn('Check integrity', () => check(d), 'ghost small'))))) : empty('No documents that you may open.')];
  },

  async security() {
    const [s, { alerts }, { ips }] = await Promise.all(['summary', 'alerts', 'blocked-ips'].map(p => api('GET', 'security/' + p)));
    const by = k => alerts.reduce((o, a) => { o[a[k]] = (o[a[k]] || 0) + 1; return o; }, {});
    const types = Object.entries(by('type')).sort((a, b) => b[1] - a[1]), most = Math.max(1, ...types.map(t => t[1])), sev = by('severity');
    const COLOURS = { high: '#b3261e', medium: '#e08a00', low: '#2f78b5' }, parts = [...new Set(['high', 'medium', 'low', ...Object.keys(sev)])].filter(k => sev[k]).map(k => [words(k), sev[k], COLOURS[k] || '#6b7f78']);
    const list = div('');
    const draw = (kind = 'All') => { const seen = alerts.filter(a => kind === 'All' || a.severity === kind.toLowerCase()); list.replaceChildren(seen.length ? table([['Severity', a => pill(words(a.severity), a.severity === 'high' ? 'bad' : a.severity === 'medium' ? 'warn' : 'info')], ['Type', a => h('strong', {}, words(a.type))], ['Detail', a => a.detail, 'wide-cell'], ['User', a => a.username], ['IP address', a => h('code', {}, a.ip)], ['Time', a => when(a.time), 'nowrap']], seen) : empty('No alerts here.')); };
    draw();
    const cards = { failed_logins: 'lock', blocked_requests: 'security', open_alerts: 'alert', locked_users: 'customers' };
    return [div('stats', Object.entries(s).map(([k, v]) => stat(words(k), v, cards[k] || 'alert', v && k !== 'blocked_requests' ? 'red' : 'green'))),
      alerts.length > 0 && div('two', h('section', { className: 'card' }, h('h2', {}, 'Alerts by type'), div('bars', types.map(([t, n]) => { const i = h('i'); i.style.width = n / most * 100 + '%'; return [h('span', {}, words(t)), h('span', { className: 'bar', title: `${words(t)}: ${n}` }, i), h('b', {}, n)]; }))),
        h('section', { className: 'card' }, h('h2', {}, 'Alerts by severity'), div('ring-row', ring(parts), h('ul', {}, parts.map(([l, n]) => h('li', {}, h('i', { className: 'dot ' + l.toLowerCase() }), l, h('b', {}, n))))))),
      h('section', {}, h('h2', {}, 'Alerts'), chips(['All', ...parts.map(p => p[0])], draw), list),
      h('section', { className: 'card' }, h('h2', {}, 'Blocked IP addresses'), ips.length ? div('ip-list', ips.map(i => div('ip', h('code', {}, i.ip), h('span', {}, i.reason), btn('Unblock', async () => { await api('DELETE', 'security/blocked-ips/' + encodeURIComponent(i.ip)); toast(i.ip + ' unblocked'); route(); }, 'ghost small')))) : h('p', { className: 'soft' }, 'No address is blocked.'),
        form([['ip', 'IP address'], ['reason', 'Reason']], 'Block IP', async v => { await api('POST', 'security/blocked-ips', v); toast(v.ip + ' blocked'); route(); }, 'inline'))];
  },

  async audit() {
    const { entries } = await api('GET', 'audit'), out = div('outcome'), list = h('ol', { className: 'chain' }), more = div('center');
    let q = '', shown = 40;
    const link = e => h('li', {}, h('details', {}, h('summary', {}, h('span', { className: 'knot' }, icon('audit')), h('strong', {}, words(e.action)), h('span', { className: 'who' }, [e.username, e.target].filter(Boolean).join(', ')), h('time', {}, when(e.time)), e.entry_hash && h('code', {}, e.entry_hash.slice(0, 10))),
      div('facts', Object.entries(e).filter(([k]) => k !== 'action').map(([k, v]) => [h('span', {}, { ip: 'IP address', id: 'Entry', prev_hash: 'Previous hash', entry_hash: 'Own hash' }[k] || words(k)), /hash/.test(k) ? h('code', {}, v) : h('span', {}, k === 'time' ? when(v) : String(v ?? ''))]))));
    const draw = () => {
      const seen = entries.filter(e => [e.action, words(e.action), e.username, e.target, e.detail, e.ip].join(' ').toLowerCase().includes(q.trim().toLowerCase()));
      list.replaceChildren(...seen.slice(0, shown).map(link));
      more.replaceChildren(...(seen.length > shown ? [btn(`Show more (${seen.length - shown} left)`, () => { shown += 40; draw(); }, 'ghost')] : seen.length ? [] : [empty('No entry matches.')]));
    };
    draw();
    return [div('page-actions', btn('Verify chain', async () => { const r = await api('GET', 'audit/verify'); out.replaceChildren(notice(r.valid, r.valid ? 'Chain is intact' : 'Chain broken at entry ' + r.first_broken_id, h('p', {}, r.valid ? `${plural(entries.length, 'entry', 'entries')} on this page. No entry was changed or removed.` : 'Someone changed or removed a record.'))); }, 'primary', 'security')), out,
      div('filters', searchBox('Search the log', v => { q = v; shown = 40; draw(); })), list, more];
  },

  async admin() {
    const { users } = await api('GET', 'users');
    const role = v => ['role', 'Role', Object.entries(ROLES), v], clr = v => ['clearance', 'Clearance', LEVELS, v];
    return [div('page-actions', btn('Add user', () => { ask('Add user', [['username', 'Username'], ['password', 'Password', 'password', null, { autocomplete: 'new-password' }], role(), clr()], 'Add user', async v => { await api('POST', 'users', v); toast('User added'); route(); }); }, 'primary', 'plus')),
      div('cards', users.map(u => h('article', { className: 'card person' + (u.locked ? ' locked' : '') }, avatar(u.username), div('', h('h3', {}, u.username), h('p', {}, ROLES[u.role] || u.role), h('p', {}, stampFor(u.clearance), u.locked && pill('Locked', 'bad'))),
        div('stack tight', btn('Edit', () => { ask('Edit ' + u.username, [role(u.role), clr(u.clearance)], 'Save changes', async v => { await api('PUT', 'users/' + u.id, { ...v, locked: u.locked }); toast('User saved'); route(); }); }, 'ghost small'),
          u.locked && btn('Unlock', async () => { await api('PUT', 'users/' + u.id, { role: u.role, clearance: u.clearance, locked: false }); toast(u.username + ' unlocked'); route(); }, 'small'))))),
      h('h2', {}, 'Backup and restore'), div('two', h('section', { className: 'card' }, h('h3', {}, 'Make a backup'), h('p', { className: 'soft' }, 'Downloads all shop data as one encrypted file.'), btn('Download encrypted backup', async () => save(await api('POST', 'backup')), 'primary', 'import')),
        h('section', { className: 'card' }, h('h3', {}, 'Restore a backup'), h('p', { className: 'soft' }, 'Puts back the data from a backup file.'), form([['file', 'Backup file', 'file']], 'Restore backup', v => { sure('Replace current data?', `Everything in the shop now will be replaced with the data from ${v.file.name}.`, 'Replace data', async () => { await api('POST', 'backup/restore', fd(v)); toast('Backup restored'); route(); }); })))];
  }
};

/* ---------- navigation ---------- */
// key: [title, roles, short description]
const NAV = {
  billing: ['Billing', 'cashier manager', 'Make bills and look up old ones.'], products: ['Products and stock', 'cashier manager', 'Every product, its price and what is left.'],
  customers: ['Customers', 'cashier manager', 'Phone numbers are encrypted and shown in part.'], import: ['External data', 'manager', 'Bring in product files and signed price lists.'],
  suppliers: ['Suppliers', 'manager', 'Companies that deliver to HomeMart.'], orders: ['Purchase orders', 'manager it_admin', 'Each order carries a digital signature.'],
  documents: ['Documents', 'cashier manager it_admin', 'You see only the files your clearance allows.'], security: ['Security', 'it_admin', 'Alerts, failed logins and blocked addresses.'],
  audit: ['Audit log', 'it_admin', 'Each entry is linked to the one before it.'], admin: ['Admin', 'it_admin', 'Staff accounts and backups.']
};
const allowed = k => NAV[k]?.[1].split(' ').includes(user.role);
let turn = 0, lastKey;
async function route() {
  if (!user) return;
  const mine = ++turn, key = location.hash.slice(2) || Object.keys(NAV).find(allowed);
  if (key !== lastKey) { closeDialogs(); scrollTo(0, 0); }
  const main = h('main', { tabIndex: -1 }, div('loading', h('i'), h('i'), h('i')));
  const scrolled = document.querySelector('.links')?.scrollLeft || 0, keep = key === lastKey ? scrollY : 0;
  const links = div('links', Object.keys(NAV).filter(allowed).map(k => h('a', { href: '#/' + k, ariaCurrent: k === key ? 'page' : null }, icon(k), h('span', {}, NAV[k][0]))));
  const shell = div('shell', h('nav', { ariaLabel: 'Main' }, div('brand', awningStrip(), h('span', {}, 'HomeMart')), links,
    div('me', avatar(user.username), div('', h('b', {}, user.username), h('span', {}, ROLES[user.role] || user.role)), h('button', { type: 'button', className: 'exit', ariaLabel: 'Sign out', title: 'Sign out', onclick: run(async () => { await api('POST', 'auth/logout'); user = null; lastKey = undefined; closeDialogs(); history.replaceState(null, '', location.pathname + location.search); login(); }) }, icon('exit')))), main);
  // On the same page the old view stays on screen until the new one is ready.
  if (key !== lastKey || !document.querySelector('.shell')) app.replaceChildren(shell);
  const show = (...kids) => { if (mine !== turn) return; main.replaceChildren(...kids.flat(3).filter(Boolean)); if (!main.isConnected) app.replaceChildren(shell); links.scrollLeft = scrolled; if (keep) scrollTo(0, keep); };
  document.title = (NAV[key]?.[0] || 'HomeMart') + ' · HomeMart Secure';
  const same = key === lastKey; lastKey = key;
  if (!allowed(key)) return show(div('denied', seal(false), h('h1', {}, 'Access denied'), h('p', {}, 'Your role cannot open this page. Choose one from the menu.')));
  try {
    const view = [await pages[key]()].flat(3).filter(Boolean), actions = view.find(v => v.className === 'page-actions');
    show(h('header', { className: 'page-head' + (same ? '' : ' fresh') }, div('', h('h1', {}, NAV[key][0]), h('p', {}, NAV[key][2])), actions), view.filter(v => v !== actions));
  } catch (e) {
    if (!signedOut(e)) show(div('denied', seal(false), h('h1', {}, 'This page did not load'), h('p', {}, e.message), btn('Try again', route, 'primary')));
  }
}

function login(message) {
  const steps = div('login-steps'), body = div('login-body');
  document.title = 'Sign in · HomeMart Secure';
  const show = (n, ...k) => { steps.replaceChildren(...['Password', 'Phone code'].map((s, i) => h('span', { className: i === n ? 'now' : i < n ? 'done' : '' }, h('i', {}, i < n ? icon('check') : i + 1), s))); body.replaceChildren(...k.filter(Boolean)); };
  const first = () => show(0, h('h1', {}, 'Sign in to the shop'), message && h('p', { className: 'soft' }, message),
    form([['username', 'Username', 'text', null, { autocomplete: 'username', autofocus: true }], ['password', 'Password', 'password', null, { autocomplete: 'current-password' }]], 'Sign in', async v => {
      const { next } = await api('POST', 'auth/login', v), extra = [];
      if (next === 'mfa_setup') {
        const s = await api('GET', 'auth/mfa/setup');
        extra.push(h('p', { className: 'soft' }, 'First time here? Scan this with your authenticator app, or type the key.'), div('qr', s.qr_data_url && h('img', { src: s.qr_data_url, alt: 'Setup QR code' }), h('code', {}, s.secret)));
      } else extra.push(h('p', { className: 'soft' }, 'Open your authenticator app and type the code for HomeMart.'));
      const code = form([['code', '6-digit code', 'text', null, { inputMode: 'numeric', autocomplete: 'one-time-code', className: 'code', maxLength: 7 }]], 'Verify code', async v => { ({ user } = await api('POST', 'auth/mfa/verify', v)); lastKey = undefined; await route(); });
      message = ''; show(1, h('h1', {}, 'Confirm it is you'), ...extra, code, h('button', { type: 'button', className: 'ghost small', onclick: first }, 'Back to sign in'));
      code.querySelector('input').focus();
    }));
  first();
  app.replaceChildren(div('login', div('login-scene', storefront()), h('main', { className: 'login-side' }, div('login-card', div('login-brand', awningStrip(), h('span', {}, 'HomeMart ', h('b', {}, 'Secure'))), steps, body))));
}
window.onhashchange = route;
try { ({ user } = await api('GET', 'auth/me')); } catch { /* not signed in yet */ }
user ? route() : login();
