(() => {
  'use strict';
  const title = document.getElementById('title');
  const button = document.getElementById('book-search');
  const status = document.getElementById('book-search-status');
  const choices = document.getElementById('book-choices');
  let pending;

  function setBusy(busy) {
    button.disabled = busy;
    button.textContent = busy ? '查询中…' : '自动填充';
  }

  title.addEventListener('input', () => {
    pending?.abort();
    pending = null;
    setBusy(false);
    choices.replaceChildren();
    status.textContent = '自动填充会在微信读书中查询书名。';
  });

  function addChoice(info) {
    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'btn btn-secondary';
    const author = (info.authors || []).join(', ');
    const cover = info.imageLinks?.thumbnail;
    if (cover) {
      const img = new Image(40);
      img.alt = '';
      img.referrerPolicy = 'no-referrer';
      img.onerror = () => img.remove();
      img.src = cover;
      row.append(img);
    }
    row.append([info.title, author].filter(Boolean).join(' · '));
    row.onclick = () => {
      title.value = info.title;
      document.getElementById('author').value = author;
      document.getElementById('cover').value = info.imageLinks?.large || cover || '';
      document.getElementById('url').value = info.infoLink || '';
      choices.replaceChildren();
      status.textContent = '已填入图书信息，请核对后保存。';
      document.getElementById('author').focus();
    };
    choices.append(row);
  }

  button.addEventListener('click', async () => {
    const query = title.value.trim();
    choices.replaceChildren();
    if (!query) {
      status.textContent = '请先输入书名。';
      title.focus();
      return;
    }
    const controller = new AbortController();
    pending = controller;
    const timer = setTimeout(() => controller.abort(), 8000);
    setBusy(true);
    status.textContent = '正在查询微信读书…';
    try {
      const response = await fetch(button.dataset.url + '?' + new URLSearchParams({q: query}), {
        signal: controller.signal,
        headers: {Accept: 'application/json'}
      });
      if (pending !== controller) return;
      if (response.redirected || response.status === 401) {
        status.textContent = '登录已过期，请重新登录后再查询。';
        return;
      }
      const data = await response.json();
      if (pending !== controller) return;
      if (!response.ok) {
        status.textContent = data.error || '查询失败，请重试或手动填写。';
        return;
      }
      if (!data.items.length) {
        status.textContent = '没有找到相关书籍，试试缩短书名或手动填写。';
        return;
      }
      data.items.forEach(item => addChoice(item.volumeInfo));
      status.textContent = '请选择要填入的版本。';
    } catch {
      if (pending !== controller) return;
      status.textContent = controller.signal.aborted
        ? '搜索超时，请重试或手动填写。'
        : '查询失败，请检查网络后重试或手动填写。';
    } finally {
      clearTimeout(timer);
      if (pending === controller) {
        pending = null;
        setBusy(false);
      }
    }
  });
})();
