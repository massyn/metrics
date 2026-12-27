// The metric editor: the SQL box, the table picker and the results of a run.
const form = document.getElementById('metricForm');
const byId = id => document.getElementById(id);
const PAGE = 20;
let result = null;
let page = 0;

const editor = window.CodeMirror
  ? window.CodeMirror.fromTextArea(byId('query'), { mode: 'text/x-sql', lineNumbers: true, lineWrapping: true })
  : null;
const query = () => (editor ? editor.getValue() : byId('query').value);

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function insert(text) {
  if (editor) {
    editor.replaceSelection(text);
    editor.focus();
  } else {
    byId('query').setRangeText(text, byId('query').selectionStart, byId('query').selectionEnd, 'end');
  }
}

const tables = JSON.parse(byId('tableData').textContent);
function showColumns() {
  const name = byId('tableSelect').value;
  byId('columnList').replaceChildren(...[name, ...(tables[name] || [])].filter(Boolean).map((text, index) => {
    const button = element('button', text, `btn btn-link btn-sm d-block p-0 ${index ? 'text-body' : 'fw-semibold'}`);
    button.type = 'button';
    button.addEventListener('click', () => insert(text));
    return button;
  }));
}
byId('tableSelect').addEventListener('change', showColumns);
showColumns();

const passes = row => Number(row[result.columns.indexOf('compliance')]) >= 1
  || row[result.columns.indexOf('compliance')] === 'True';

function showScore() {
  if (!result) return;
  const score = result.total ? (result.passed / result.total) * 100 : null;
  let colour = 'text-muted';
  if (score !== null) {
    if (score >= Number(byId('slo').value)) colour = 'text-success';
    else colour = score >= Number(byId('slo_min').value) ? 'text-warning' : 'text-danger';
  }
  byId('score').className = `display-6 fw-semibold ${colour}`;
  byId('score').textContent = score === null ? '-' : `${score.toFixed(1)}%`;
  const dropped = result.dropped ? `, ${result.dropped} dropped` : '';
  byId('scoreCount').textContent = `${result.passed} / ${result.total} compliant${dropped}`;
}

function showRecord(row) {
  byId('record').replaceChildren(...(row ? result.columns.flatMap((column, index) => [
    element('dt', column, 'col-sm-3'),
    element('dd', row[index], 'col-sm-9 text-break'),
  ]) : []));
}

function showTable() {
  const rows = byId('failingOnly').checked ? result.rows.filter(row => !passes(row)) : result.rows;
  const pages = Math.max(Math.ceil(rows.length / PAGE), 1);
  page = Math.min(Math.max(page, 0), pages - 1);
  const head = element('thead', undefined, 'table-light');
  head.append(element('tr'));
  head.firstChild.append(...result.columns.map(column => element('th', column)));
  const body = element('tbody');
  rows.slice(page * PAGE, (page + 1) * PAGE).forEach(row => {
    const line = element('tr', undefined, 'clickable-row');
    line.append(...row.map(value => {
      const cell = element('td');
      cell.append(element('div', value, 'ccm-cell text-nowrap'));
      return cell;
    }));
    line.addEventListener('click', () => showRecord(row));
    body.append(line);
  });
  byId('resultTable').replaceChildren(head, body);
  const capped = result.total > result.rows.length ? ` (first ${result.rows.length} of ${result.total})` : '';
  byId('pageInfo').textContent = `${rows.length} rows, page ${page + 1} of ${pages}${capped}`;
  byId('previousPage').disabled = page === 0;
  byId('nextPage').disabled = page >= pages - 1;
  return rows;
}

async function run() {
  const button = byId('runButton');
  if (button.disabled) return;
  button.disabled = true;
  byId('runError').classList.add('d-none');
  try {
    const response = await fetch(form.dataset.runUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': form.elements.csrf_token.value },
      body: JSON.stringify({ query: query(), params: byId('params').value }),
    });
    if (!response.ok) throw new Error(`The run failed: HTTP ${response.status}`);
    const data = await response.json();
    if (data.error) throw new Error(data.error);
    result = data;
    page = 0;
    byId('results').classList.remove('d-none');
    showScore();
    showRecord(showTable()[0]);
  } catch (error) {
    result = null;
    byId('results').classList.add('d-none');
    byId('runError').textContent = error.message;
    byId('runError').classList.remove('d-none');
  } finally {
    button.disabled = false;
  }
}

byId('runButton').addEventListener('click', run);
form.addEventListener('keydown', event => {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    void run(); // run() reports its own errors
  }
});
byId('failingOnly').addEventListener('change', () => { page = 0; showRecord(showTable()[0]); });
byId('previousPage').addEventListener('click', () => { page -= 1; showTable(); });
byId('nextPage').addEventListener('click', () => { page += 1; showTable(); });
['slo', 'slo_min'].forEach(id => byId(id).addEventListener('input', showScore));

// The SQL tab runs itself the first time it is seen.
function seen() {
  if (editor) editor.refresh();
  if (!result) void run();
}
document.querySelectorAll('[data-tab]').forEach(tab => tab.addEventListener('shown.bs.tab', () => {
  byId('currentTab').value = tab.dataset.tab;
  if (tab.dataset.tab === 'sql') seen();
}));
if (byId('currentTab').value === 'sql') seen();
