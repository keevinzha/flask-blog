async function searchBook() {
  const title = document.getElementById('title').value.trim();
  if (!title) return;

  const resp = await fetch('/admin/books/search?q='+encodeURIComponent(title));
  const data = await resp.json();
  if (!data.items || data.items.length === 0) {
    alert('未找到相关书籍');
    return;
  }

  // 显示搜索结果
  let resultsDiv = document.getElementById('book-choices');
  if (!resultsDiv) {
    resultsDiv = document.createElement('div');
    resultsDiv.id = 'book-choices';
    document.getElementById('book-search-form').querySelector('.form-group').appendChild(resultsDiv);
  }

  resultsDiv.replaceChildren();
  data.items.forEach(({volumeInfo:info},i)=>{
    const choice = document.createElement('button');
    choice.type='button';
    choice.className='btn btn-secondary';
    choice.onclick=()=>selectBook(i);
    const cover=info.imageLinks?.thumbnail?.replace('http:', 'https:');
    if (cover?.startsWith('https://')) {
      const img=new Image(40);
      img.src=cover;
      choice.append(img);
    }
    choice.append(info.title+' · '+(info.authors||[]).join(', '));
    resultsDiv.append(choice);
  });
  window._bookSearchResults = data.items;
}

function selectBook(index) {
  const info = window._bookSearchResults[index].volumeInfo;
  document.getElementById('author').value = (info.authors || []).join(', ');
  document.getElementById('cover').value = info.imageLinks?.thumbnail?.replace('http:', 'https:') || '';
  document.getElementById('url').value = info.infoLink || '';
  document.getElementById('title').value = info.title;
  document.getElementById('book-choices').innerHTML = '';
}
