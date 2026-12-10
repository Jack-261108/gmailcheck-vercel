(() => {
  const $ = (s) => document.querySelector(s);
  const lists = $('#lists');
  const resultBox = $('#resultBox');
  const startBtn = $('#startBtn');
  const stopBtn = $('#stopBtn');
  const progressWrap = $('#progressWrap');
  const barFill = $('#barFill');
  const progText = $('#progText');
  const speedText = $('#speedText');
  const invalidBox = $('#invalidBox');
  const retryBtn = $('#retryBtn');
  const lineCount = $('#lineCount');
  const banner = $('#banner');

  const KINDS = ['good', 'verify', 'unexist', 'disabled', 'remaining'];
  const CHUNK = 8;          // 与服务端 MAX_PER_REQUEST 对齐
  const PARALLEL = 3;       // 同时在飞的请求数

  const REASON_CN = {
    non_google_domain: 'Serverless 版只能查 Google 域名（25 端口被封，跑不了 SMTP）→ 域名邮箱请用本地版 replica/app.py',
    not_gmail_domain: '不是 Gmail 域名 → 请切换「兼容模式 @domain.com」',
    invalid_local_part: '用户名非法（1–30 位字母/数字/._-）',
    invalid_format: '邮箱格式错误（缺少 @ 或域名不合法）',
    empty: '空行'
  };

  let results = emptyResults();
  let invalidAll = [];
  let total = 0, done = 0, t0 = 0;
  let running = false, abort = false;
  let current = 'good';

  function emptyResults() {
    const o = {};
    KINDS.forEach(k => o[k] = []);
    return o;
  }

  let toastTimer;
  function toast(msg) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2200);
  }

  /* ---------- health ---------- */
  fetch('/api/health').then(r => r.json()).then(h => {
    const el = $('#serverStatus');
    el.classList.add(h.verdict === 'ok' ? 'ok' : 'bad');
    $('#statusText').textContent = h.verdict === 'ok'
      ? `出口可用 · ${h.egress_ip || '?'}`
      : (h.verdict === 'blocked' ? '出口被风控' : '出口不可达');

    if (h.verdict !== 'ok') {
      banner.hidden = false;
      banner.className = 'banner bad';
      banner.innerHTML = `<b>⚠ ${h.hint}</b>
        <div>对照账号 <code>${h.control.email}</code> 判定 <b>${h.control.status}</b>（应为 ${h.control.expect}）·
        随机串判定 <b>${h.random.status}</b>（应为 ${h.random.expect}）</div>
        <div>当前出口 ${h.egress_ip || '未知'}。此时检测结果不可用，请换出口或改用自建 VPS。</div>`;
    }
  }).catch(() => {
    $('#serverStatus').classList.add('bad');
    $('#statusText').textContent = '服务未连接';
  });

  /* ---------- input ---------- */
  function updateCount() {
    lineCount.textContent = lists.value.split('\n').filter(l => l.trim()).length;
  }
  lists.addEventListener('input', updateCount);

  $('#fileInput').addEventListener('change', (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = String(reader.result || '');
      lists.value = lists.value.trim() ? lists.value.trimEnd() + '\n' + text.trim() : text.trim();
      updateCount();
      toast(`已载入 ${f.name}`);
    };
    reader.readAsText(f, 'utf-8');
    e.target.value = '';
  });

  $('#clearBtn').addEventListener('click', () => {
    lists.value = '';
    updateCount();
    resetAll();
    toast('已清空');
  });

  /* ---------- run ---------- */
  function parseMails() {
    return [...new Set(lists.value.split('\n').map(s => s.trim()).filter(Boolean))];
  }

  function chunk(arr, n) {
    const out = [];
    for (let i = 0; i < arr.length; i += n) out.push(arr.slice(i, i + n));
    return out;
  }

  async function run(list) {
    if (!list.length) return toast('没有可检测的数据');
    const mailtype = Number(document.querySelector('input[name=mailtype]:checked').value);
    const chunks = chunk(list, CHUNK);

    running = true; abort = false;
    results = emptyResults(); invalidAll = [];
    total = list.length; done = 0; t0 = Date.now();
    startBtn.disabled = true;
    startBtn.querySelector('.spinner').hidden = false;
    startBtn.querySelector('.label').textContent = '检测中…';
    stopBtn.hidden = false;
    progressWrap.hidden = false;
    invalidBox.hidden = true;
    render();

    let cursor = 0;

    async function worker() {
      while (!abort && cursor < chunks.length) {
        const my = chunks[cursor++];
        try {
          const r = await fetch('/api/check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ mails: my, mailtype })
          });
          const d = await r.json();
          if (d.status === 'success') {
            d.results.forEach(x => (results[x.status] || results.remaining).push(x.email));
          } else {
            // 被服务端判为 invalid 的条目不能再进 remaining，否则同一条会同时出现在两处
            const bad = new Set((d.invalid || []).map(x => x.value));
            my.filter(m => !bad.has(m)).forEach(m => results.remaining.push(m));
          }
          (d.invalid || []).forEach(x => invalidAll.push(x));
        } catch (e) {
          my.forEach(m => results.remaining.push(m));
        }
        done += my.length;
        render();
      }
    }

    await Promise.all(Array.from({ length: PARALLEL }, worker));

    running = false;
    stopBtn.hidden = true;
    startBtn.disabled = false;
    startBtn.querySelector('.spinner').hidden = true;
    startBtn.querySelector('.label').textContent = '开始查号';
    render();
    if (abort) toast('已停止');
    else toast(`完成：正常 ${results.good.length} / 不存在 ${results.unexist.length} / 剩余 ${results.remaining.length}`);
  }

  startBtn.addEventListener('click', () => run(parseMails()));
  stopBtn.addEventListener('click', () => { abort = true; });

  retryBtn.addEventListener('click', () => {
    const pending = [...results.remaining];
    results.remaining = [];
    run(pending);
  });

  /* ---------- render ---------- */
  function render() {
    const el = (Date.now() - t0) / 1000;
    barFill.style.width = total ? (done / total * 100).toFixed(1) + '%' : '0%';
    progText.textContent = `${done} / ${total}`;
    speedText.textContent = el > 0 ? `${(done / el).toFixed(1)}/s · ${el.toFixed(1)}s` : '—';

    document.querySelectorAll('.tab').forEach(t => {
      t.querySelector('b').textContent = results[t.dataset.kind].length;
    });
    retryBtn.hidden = !(!running && results.remaining.length > 0);

    if (invalidAll.length) {
      invalidBox.hidden = false;
      invalidBox.innerHTML = `<b>${invalidAll.length} 条无法检测</b>` +
        invalidAll.slice(0, 20).map(i =>
          `<div><code>${esc(i.value)}</code> — ${REASON_CN[i.reason] || i.reason}</div>`).join('') +
        (invalidAll.length > 20 ? `<div>… 其余 ${invalidAll.length - 20} 条</div>` : '');
    }
    showKind(current);
  }

  function showKind(kind) {
    current = kind;
    document.querySelectorAll('.tab').forEach(t =>
      t.classList.toggle('active', t.dataset.kind === kind));
    resultBox.value = (results[kind] || []).join('\n');
  }

  document.querySelectorAll('.tab').forEach(t =>
    t.addEventListener('click', () => showKind(t.dataset.kind)));

  function resetAll() {
    results = emptyResults();
    invalidAll = []; total = 0; done = 0; t0 = 0;
    resultBox.value = '';
    barFill.style.width = '0%';
    progText.textContent = '0 / 0';
    speedText.textContent = '—';
    retryBtn.hidden = true;
    invalidBox.hidden = true;
    current = 'good';
    document.querySelectorAll('.tab').forEach(t => {
      t.classList.toggle('active', t.dataset.kind === 'good');
      t.querySelector('b').textContent = '0';
    });
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  }

  /* ---------- actions ---------- */
  $('#copyBtn').addEventListener('click', async () => {
    if (!resultBox.value) return toast('该标签无数据');
    try {
      await navigator.clipboard.writeText(resultBox.value);
      toast('已复制');
    } catch {
      resultBox.select();
      document.execCommand('copy');
      toast('已复制');
    }
  });

  $('#exportBtn').addEventListener('click', () => {
    const rows = results[current] || [];
    if (!rows.length) return toast('该标签无数据');
    const blob = new Blob([rows.join('\n')], { type: 'text/plain;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${current}.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    toast(`已导出 ${rows.length} 条`);
  });

  updateCount();
})();
