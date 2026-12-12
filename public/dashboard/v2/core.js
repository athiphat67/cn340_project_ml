// Shared helpers for the v2 dashboard. Plain ES module, no dependencies.

const TIME_ZONE = 'Asia/Bangkok';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key === 'dataset') Object.assign(node.dataset, value);
    else if (key.startsWith('on') && typeof value === 'function') {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child);
  }
  return node;
}

async function request(url, options) {
  const response = await fetch(url, options);
  if (response.ok) return response;
  let message = `Request failed (HTTP ${response.status})`;
  try {
    const body = await response.json();
    if (body && body.error) message = String(body.error);
  } catch (_) {
    // Keep the fallback message when the body is not JSON.
  }
  throw new Error(message);
}

export async function getJson(url) {
  return (await request(url)).json();
}

export async function postJson(url, body) {
  const response = await request(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return response.json();
}

export function fmtDate(isoDate) {
  const [year, month, day] = String(isoDate).split('-').map(Number);
  return `${day} ${MONTHS[month - 1]} ${year}`;
}

function bangkokParts(iso) {
  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone: TIME_ZONE, day: 'numeric', month: 'short',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  const parts = {};
  for (const part of formatter.formatToParts(new Date(iso))) parts[part.type] = part.value;
  return parts;
}

export function fmtTime(iso) {
  if (!iso) return '';
  const parts = bangkokParts(iso);
  return `${parts.hour}:${parts.minute}`;
}

export function fmtDateTime(iso) {
  if (!iso) return '';
  const parts = bangkokParts(iso);
  return `${Number(parts.day)} ${parts.month} ${parts.hour}:${parts.minute}`;
}

export function today() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date());
}

export function roundLabel(round) {
  return round === 'afternoon' ? 'Afternoon' : round === 'morning' ? 'Morning' : String(round);
}

export function taskLabel(task) {
  return task === 'task2' ? 'Direction' : task === 'task3' ? 'Close price' : String(task);
}

export async function downloadUrl(url, filename) {
  const blob = await (await request(url)).blob();
  const href = URL.createObjectURL(blob);
  const link = el('a', { href, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}
