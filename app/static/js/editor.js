(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const body = document.body, src = $('source'), preview = $('preview');
  const mobile = matchMedia('(max-width:760px)');
  const fields = [...$('fields').querySelectorAll('[name]')];
  let token = document.querySelector('meta[name=csrf-token]').content;
  const base = '/admin/write/';
  const uid = () => crypto.randomUUID();
  let current = JSON.parse($('initial').textContent);
  const namespace = 'maowo:' + body.dataset.owner + ':';
  let key = current.id || new URL(location.href).searchParams.get('draft') || uid();
  if (!/^[a-f0-9-]{36}$/.test(key)) key=uid();
  if (!current.id) history.replaceState(null,'',withKey());
  const session = uid();
  let prefix = namespace + key + ':';
  let recovery = prefix + session;
  let originalSource=current.source, originalTitle, importHeading;
  let dirty = false, composing = false, busy = false, blocked = null, imported = false;
  let counter = 0, timer, firstChange, lastInput, previewTimer, rendering = 0, stored = true;
  let refreshNeeded = false, mode, selection, checking = false;
  const uploads = new Map();
  function withKey() {
    const url = new URL(location.href);
    url.searchParams.set('draft',key);
    return url;
  }
  const when = time => new Date(time).toLocaleString('zh-CN',{hour12:false});
  function status(message, error=false) {
    $('sync').textContent = message;
    $('sync').dataset.error = String(error);
  }
  function alertText(text) { $('alert').textContent = text; }
  function indicator() {
    if (blocked) return status('版本冲突 · 点击比较',true);
    if (busy) return status('保存中…');
    if (dirty && !navigator.onLine && stored) return status('仅本机保存，其他设备暂不可见',true);
    if (dirty) return status(stored ? '本机待同步' : '本机存储失败，请立即下载副本',!stored);
    if (uploads.size) return status('仍有图片未上传',true);
    if (current.version) return status('已同步 · ' + when(current.time).split(' ').pop());
    status('尚未保存');
  }
  function read() {
    const props = {};
    for (const f of fields) {
      let value = f.value;
      if (f.multiple) value = [...f.selectedOptions].map(o=>Number(o.value));
      else if (['category','series','order'].includes(f.name)) value=value ? Number(value) : null;
      props[f.name]=value;
    }
    // Textarea values normalize CRLF. Reuse the exact bytes until the first textual edit.
    const source = src.value === originalSource.replace(/\r\n?/g,'\n') ? originalSource : src.value;
    if (importHeading && source===originalSource && props.title===originalTitle) {
      props.import_heading=importHeading;
    }
    return {source,props,extract_title:false};
  }
  function updateLabels() {
    const section=document.querySelector('[name=section]');
    $('section-name').textContent=section.selectedOptions[0]?.text || '未选择';
    body.dataset.section=section.value;
    document.querySelector('[name=slug]').readOnly=!!current.url;
    $('publish').textContent=$('publish-mobile').textContent=current.url?'更新已发布文章':'发布';
    $('public-export').hidden=!current.url;
    $('import').textContent=current.version || current.article || src.value ? '从文件更新' : '导入 Markdown';
  }
  function write(data) {
    movingTitle=null;
    originalSource=data.source;
    originalTitle=data.props.title;
    importHeading=data.props.import_heading;
    src.value=data.source;
    src.setSelectionRange(0,0);src.scrollTop=0;
    lastInput=src.value;
    for (const f of fields) {
      const value=data.props[f.name];
      if (f.multiple) for (const o of f.options) o.selected=value.includes(Number(o.value));
      else f.value=value??'';
    }
    updateLabels();
    schedulePreview();
  }
  function record() {
    try {
      localStorage.setItem(recovery,JSON.stringify({...read(),version:current.version,
        time:new Date().toISOString(),images:[...uploads.values()].map(x=>x.file.name)}));
      stored=true;
    } catch { stored=false; }
  }
  function clearLocal() { try { localStorage.removeItem(recovery); } catch {} }
  function change() {
    counter++;
    dirty=true;
    record();
    updateLabels();
    indicator();
    if (composing) return;
    schedulePreview();
    clearTimeout(timer);
    firstChange ??= Date.now();
    timer=setTimeout(save,Math.max(0,Math.min(2000,15000-(Date.now()-firstChange))));
  }
  async function api(path, data, keepalive=false, retried=false) {
    const options={cache:'no-store',headers:{'X-CSRFToken':token, 'X-Editor-Owner':body.dataset.owner}};
    if (data!==undefined) {
      options.method='POST';
      if (data instanceof FormData) options.body=data;
      else {
        options.headers['Content-Type']='application/json';
        options.body=JSON.stringify(data);
        options.keepalive=keepalive && new Blob([options.body]).size<60000;
      }
    }
    const res=await fetch(base+path,options);
    const value=await res.json().catch(()=>null);
    if (res.status===400 && !value && data!==undefined && !retried) {
      const session=await api('session');
      if (String(session.owner)!==body.dataset.owner) throw new Error('账户已切换，请返回原账户');
      token=session.token;
      return api(path,data,keepalive,true);
    }
    if (!res.ok || !value) {
      const error = new Error(value?.error || (res.status===413?'文件过大':'请重新登录后重试'));
      error.remote=value?.remote;
      throw error;
    }
    return value;
  }
  function failed(err) {
    if (dirty) record();
    status(dirty ? stored?'仅本机保存，其他设备暂不可见':'未保存，请立即下载副本':'同步失败',true);
    alertText(err.message+' · 可在「更多」中重试或下载副本');
  }
  function synced(data, replace=true) {
    current=data;
    if (key!==data.id) {
      clearLocal();key=data.id;
      prefix=namespace+key+':';recovery=prefix+session;
    }
    history.replaceState(null,'',base+key);
    dirty=false;
    imported=false;
    blocked=null;
    if (replace) write(data);
    else updateLabels();
    if (!uploads.size) clearLocal();
    else record();
    alertText('');
  }
  let manualPending=false;
  function finishRequest() {
    if (busy) {busy=false;indicator();}
    if (manualPending) {
      manualPending=false;
      if (!blocked) save(false,true);
    }
  }
  async function save(leaving=false, manual=false) {
    if (movingTitle && leaving!==true) await movingTitle.done;
    if (blocked || composing) return;
    if (busy) {
      if (manual) manualPending=true;
      return;
    }
    if (!dirty && !(manual && current.working)) return;
    if (src.value.includes('<<<<<<< 服务器 v')) {
      status('请完成手动合并',true);
      return;
    }
    if (refreshNeeded) {
      await refresh();
      if (refreshNeeded || blocked || busy || (!dirty && !(manual && current.working))) return;
    }
    clearTimeout(timer);
    firstChange=null;
    busy=true;
    indicator();
    const sent=counter;
    const payload={...read(),version:current.version,id:key,article:current.article,imported,manual};
    try {
      const data=await api(current.version ? key+'/save':'',payload,leaving===true);
      if (!current.version && (data.source!==payload.source || different(data.props,payload.props))) {
        conflict(data); return;
      }
      const newer=sent!==counter;
      synced(data,false);
      if (newer) { dirty=true; record(); timer=setTimeout(save,500); }
    } catch (err) {
      if (err.remote) conflict(err.remote);
      else { busy=false; failed(err); return; }
    } finally {finishRequest();}
  }
  function different(a,b) {
    return Object.keys(a).some(k=>JSON.stringify(a[k])!==JSON.stringify(b[k]));
  }
  async function refresh() {
    if (!current.version) {refreshNeeded=false;return;}
    if (busy || checking || composing || blocked || $('compare').open) return;
    checking=true;
    const old=current.version;
    try {
      const data=await api(key+'/state');
      refreshNeeded=false;
      if (current.version!==old || busy || data.version===old) return;
      if (dirty || composing || uploads.size) conflict(data);
      else { synced(data); indicator(); alertText('已载入其他设备的新版本'); }
    } catch (err) {refreshNeeded=true;failed(err);}
    finally {checking=false;}
  }
  function conflict(data) {
    blocked=data;
    clearTimeout(timer);
    indicator();
    compare(data,'conflict');
  }
  function download() {
    if (uploads.size) alertText('本机副本不包含未上传图片，请勿关闭页面。');
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([read().source],{type:'text/markdown;charset=utf-8'}));
    a.download=($('title').value||'本机草稿')+'.md';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  }
  async function action(name,extra={}) {
    if (dirty || busy || blocked || uploads.size || composing || !current.version) {
      alertText('请先完成同步并检查已保存的版本。'); return;
    }
    const v=current.version;
    const promptText=name==='publish'?'确认发布已同步的内容？':'确认恢复这个版本？它会替换最新草稿，已保留的历史版本不变。';
    if (!confirm(promptText)) return;
    busy=true;
    indicator();
    const sent=counter;
    try {
      const data=await api(key+'/'+name,{version:v,...extra});
      if (sent===counter) synced(data);
      else { current=data; record(); timer=setTimeout(save,500); }
      alertText(name==='publish'?'已发布 · '+data.url:'历史版本已恢复为私有草稿');
    } catch (err) { if (err.remote) conflict(err.remote); else alertText(err.message); }
    finally {finishRequest();}
  }
  function showDiff(el,a,b,label) {
    el.textContent=label+'\n';
    const other=new Set(b.source.split(/\r?\n/));
    const props=Object.fromEntries(Object.entries(a.props).filter(([k,v])=>JSON.stringify(b.props[k])!==JSON.stringify(v)));
    el.append(JSON.stringify(props,null,2)+'\n');
    for (const line of a.source.split(/\r?\n/)) {
      const item=document.createElement(other.has(line)?'span':'mark');
      item.textContent=line+'\n';
      el.append(item);
    }
  }
  function compare(other,type) {
    const dialog=$('compare'),local=read(),remote=type==='conflict',restore=type==='restore';
    const at=current.version;
    const copyKey=uid();
    dialog.querySelector('h2').textContent=remote?'版本冲突':restore?'恢复历史版本':type==='local'?'恢复本机内容':'从文件更新';
    const [a,b]=dialog.querySelectorAll('pre');
    showDiff(a,local,other,'当前 · '+when(dirty?Date.now():current.time||Date.now()));
    showDiff(b,other,local,(remote?'服务器':'待载入')+' · '+when(other.time||Date.now()));
    function images(s) {return s.match(/!\[[^\]]*\](?:\([^)]+\)|\[[^\]]*\])|^\[[^\]]+\]:.+/gm)||[];}
    $('difference').textContent='正文 '+local.source.length+' → '+other.source.length+' 字符 · 图片与引用 '+images(local.source).length+' → '+images(other.source).length+' · '+(different(local.props,other.props)?'属性有变化':'属性相同')+'。高亮显示不同的行。';
    if (type==='file' && (current.working || dirty)) {
      $('difference').textContent+=' 载入文件会替换最新草稿。如需保留当前内容，请先关闭对话框并点击「保存」。';
    }
    $('accept').textContent=remote?'采用服务器版本':restore?'恢复此版本':'确认载入';
    $('accept').onclick=()=>{
      dialog.close();
      if (current.version!==at || busy) {alertText('版本已变化，请重新比较');return;}
      if (remote) { synced(other); indicator(); }
      else if (restore) action('restore',{target:other.version});
      else {
        write(other); imported=type==='file';change();
        if (type==='local' && stored && other.slot) {
          try {localStorage.removeItem(other.slot);} catch {}
        }
        save();
      }
    };
    $('merge').hidden=!remote;
    $('merge').onclick=()=>{
      dialog.close();
      current=other;key=other.id;blocked=null;
      prefix=namespace+key+':';recovery=prefix+session;
      history.replaceState(null,'',base+key);
      src.value=local.source+'\n\n<<<<<<< 服务器 v'+other.version+'\n'+other.source+'\n>>>>>>>\n';
      lastInput=src.value;
      dirty=true;counter++;record();indicator();
      alertText('已保留本机属性，请手动合并两段正文并移除分隔标记，再保存。');
      setMode('edit');src.focus();
    };
    $('copy').onclick=async()=>{
      const payload=remote?local:other;
      try {
        const data=await api('',{...payload,id:copyKey,article:null,imported:type==='file',props:{...payload.props,slug:''}});
        if (remote) clearLocal();
        location.href=base+data.id;
      } catch(err){dialog.close();failed(err);}
    };
    if (!dialog.open) dialog.showModal();
  }
  function schedulePreview() {
    clearTimeout(previewTimer);
    const turn=++rendering;
    if (mode==='edit') return;
    previewTimer=setTimeout(async()=>{
      try {
        const data=read();
        const value=await api('preview',data);
        if (turn!==rendering) return;
        const prose=preview.querySelector('.prose');
        window.MathJax?.typesetClear?.([prose]);
        preview.querySelector('h1').textContent=data.props.title;
        prose.innerHTML=value.html;
        prose.querySelectorAll('img').forEach(img=>img.onerror=()=>alertText('部分原图暂不可用，原地址已保留。'));
        if (window.MathJax?.typesetPromise) await MathJax.typesetPromise([prose]);
        if (prose.querySelector('mjx-merror,.math-fallback')) alertText('有公式无法显示，原文已保留。');
      } catch(e){alertText('预览失败 · '+e.message);}
    },300);
  }
  function setMode(m) {
    if (composing) return;
    if (m==='preview' && mode!=='preview') selection=[src.selectionStart,src.selectionEnd,src.scrollTop];
    mode=mobile.matches && m==='split'?'edit':m;
    body.dataset.mode=mode;
    $('toggle').textContent=mode==='preview'?'编辑':'预览';
    document.querySelectorAll('[data-mode]').forEach(b=>{
      if (b.tagName==='BUTTON') b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
    });
    if (mode!=='preview' && selection) {
      src.focus({preventScroll:true});src.setSelectionRange(selection[0],selection[1]);src.scrollTop=selection[2];selection=null;
    }
    if (!mobile.matches) try {localStorage.setItem(namespace+'mode',mode);} catch {}
    schedulePreview();
  }
  src.onscroll=()=>{
    if (mode!=='split') return;
    const ratio=src.scrollTop/Math.max(1,src.scrollHeight-src.clientHeight);
    const paragraphs=src.value.split(/\n\s*\n/);
    const blocks=[...preview.querySelector('.prose').children];
    if (paragraphs.length===blocks.length && blocks.length>1) {
      let offset=ratio*src.value.length,i=0;
      while(i<blocks.length-1 && offset>paragraphs[i].length+2) offset-=paragraphs[i++].length+2;
      preview.scrollTop=blocks[i].offsetTop-blocks[0].offsetTop+blocks[i].offsetHeight*offset/(paragraphs[i].length+2);
    } else preview.scrollTop=ratio*(preview.scrollHeight-preview.clientHeight);
  };
  function insert(text,start=src.selectionStart,end=src.selectionEnd) {
    if (composing) return;
    src.focus(); src.setSelectionRange(start,end);
    if (!document.execCommand('insertText',false,text)) {
      src.setRangeText(text,start,end,'end');
      src.dispatchEvent(new Event('input'));
    }
  }
  function trackPositions() {
    const after=src.value,before=lastInput;
    if (uploads.size && before!==after) {
      let i=0,j=0;
      while(i<Math.min(before.length,after.length) && before[i]===after[i]) i++;
      while(j<Math.min(before.length,after.length)-i && before.at(-1-j)===after.at(-1-j)) j++;
      for(const job of uploads.values()) {
        if (job.pos>i) job.pos=job.pos>=before.length-j?job.pos+after.length-before.length:i;
      }
    }
    lastInput=after;
  }
  function upload(file) {
    const id=uid(), job={file,pos:src.selectionStart};
    uploads.set(id,job);
    const el=document.createElement('div');
    $('jobs').append(el);
    function remove() {
      uploads.delete(id);el.remove();indicator();
      if (dirty || uploads.size) record(); else clearLocal();
    }
    async function run() {
      el.textContent='上传中 · '+file.name;
      indicator();record();
      const form=new FormData();form.append('image',file);
      try {
        const data=await api('upload',form);
        const finish=()=>{
          const start=src.selectionStart,end=src.selectionEnd;
          const text='![图片]('+data.url+')';
          remove();insert(text,job.pos,job.pos);
          src.setSelectionRange(start+(start>=job.pos?text.length:0),end+(end>=job.pos?text.length:0));
        };
        if (composing) src.addEventListener('compositionend',finish,{once:true});else finish();
      } catch (e) {
        el.textContent=e.message+' · '+file.name;
        for (const [label,fn] of [['重试',run],['移除',remove]]) {
          const b=document.createElement('button');b.textContent=label;b.onclick=fn;el.append(b);
        }
        indicator();
      }
    }
    run();
  }
  // Finish the line before moving it. An IME or a slow response must never
  // replace text, a manual title or a different revision entered meanwhile.
  let movingTitle;
  function checkHeading(explicit=false) {
    const source=src.value, title=$('title').value;
    if (composing || blocked || !/^\uFEFF? {0,3}#[ \t]+\S/m.test(source)) return;
    if (!explicit && (title.trim() || !/^\uFEFF? {0,3}#[ \t]+\S.*\n/m.test(source))) return;
    if (movingTitle?.source===source && movingTitle.title===title) return;
    const job={source,title};
    movingTitle=job;
    job.done=api('preview',{source,props:{title},extract_title:true,title_only:true})
      .then(result=>{
        if (movingTitle!==job || composing || blocked || $('compare').open ||
            $('title').value!==title || !result.title) return;
        // Text typed on the next line while parsing is safe to keep.
        if (src.value!==source && !(source.endsWith('\n') && src.value.startsWith(source))) {
          checkHeading();
          return;
        }
        if (result.source!==undefined) {
          let start=0;
          while (start<result.source.length && source[start]===result.source[start]) start++;
          src.setRangeText('',start,start+source.length-result.source.length,'preserve');
          trackPositions();
        } else if (title===result.title) return;
        $('title').value=result.title;
        change();
      })
      .catch(()=>{
        if (movingTitle===job) alertText('未能提取标题，已保留完整正文。');
      })
      .finally(()=>{if (movingTitle===job) movingTitle=null;});
  }
  async function importFile(file) {
    if (!file || composing || busy || blocked || uploads.size) return alertText('请先完成当前编辑和上传');
    const form=new FormData();form.append('file',file);
    try {
      form.append('title',$('title').value);
      const inspected=await api('inspect',form);
      const props=read().props;
      delete props.import_heading;
      const data={source:inspected.source,props:{...props,...inspected.props}};
      if (current.version || current.article || dirty || src.value) compare(data,'file');
      else {
        write(data);imported=true;change();
        $('properties').open=true;
        alertText('请核对标题和主板块。仅保存到私有草稿。');
      }
    } catch(e){alertText(e.message);}
  }
  src.onpaste=e=>{
    const file=e.clipboardData.files[0];
    if (file) {e.preventDefault();upload(file);}
  };
  document.ondragover=e=>e.preventDefault();
  document.ondrop=e=>{
    e.preventDefault();
    const f=e.dataTransfer.files[0];
    if (f) /\.md$/i.test(f.name)?importFile(f):upload(f);
  };
  $('md').onchange=e=>{importFile(e.target.files[0]);e.target.value='';};
  $('photo').onchange=e=>{if (e.target.files[0]) upload(e.target.files[0]);e.target.value='';};
  $('image').onclick=()=>$('photo').click();
  $('toolbar').onmousedown=e=>e.preventDefault();
  document.querySelectorAll('[data-format]').forEach(btn=>btn.onclick=()=>{
    const text=src.value.slice(src.selectionStart,src.selectionEnd);
    const formats={
      heading:'## '+(text||'标题'),list:'- '+(text||'列表项'),quote:'> '+(text||'引用'),
      link:'['+(text||'链接')+'](https://)',table:'\n| A | B |\n| --- | --- |\n|  |  |\n',
      code:'\n~~~python\n'+text+'\n~~~\n',inline:'$'+(text||'x')+'$',block:'\n$$\n'+text+'\n$$\n'
    };
    if (btn.dataset.format==='heading') {
      const level=Number(prompt('标题层级 1–6','2'));
      if (Number.isInteger(level) && level>=1 && level<=6) insert('#'.repeat(level)+' '+(text||'标题'));
      return;
    }
    insert(formats[btn.dataset.format]);
  });
  for (const name of ['undo','redo']) $(name).onclick=()=>{src.focus();document.execCommand(name);};
  $('find').onclick=()=>{
    const q=prompt('查找正文');
    if (!q) return;
    let i=src.value.indexOf(q,src.selectionEnd);
    if (i<0) i=src.value.indexOf(q);
    if (i>=0) {src.focus();src.setSelectionRange(i,i+q.length);}
    else alertText('正文中未找到');
  };
  $('save').onclick=()=>blocked?conflict(blocked):save(false,true);
  $('sync').onclick=()=>{if(blocked) conflict(blocked);};
  $('more').onclick=()=>{$('versions').replaceChildren();$('actions').showModal();};
  document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
  for (const [id,fn] of Object.entries({
    import:()=>$('md').click(),backup:download,download,
    retry:async()=>{if (blocked) return conflict(blocked);await refresh();await save();},
    publish:()=>action('publish'),'publish-mobile':()=>action('publish'),
    export:()=>{
      if (dirty||busy||blocked||uploads.size||!current.version) {alertText('尚未同步，正在下载本机应急副本。');download();}
      else location.href=base+key+'/export';
    },
    'public-export':()=>location.href=base+key+'/export?public=1'
  })) $(id).onclick=()=>{$(id).closest('dialog')?.close();fn();};
  $('history').onclick=async()=>{
    const list=$('versions');list.replaceChildren();
    if (!current.version) {list.textContent='还没有历史版本';return;}
    try {
      const items=await api(key+'/history?legacy=1');
      list.replaceChildren();
      const archive=document.createElement('details');
      const summary=document.createElement('summary');
      archive.append(summary);
      let count=0;
      for (const item of items) {
        const b=document.createElement('button');
        const latest=item.version===current.version;
        const legacy=item.action==='保存' && !latest;
        b.textContent=(latest?'当前 · ':'')+item.action+' · '+when(item.time);
        b.disabled=latest;
        b.onclick=async()=>{
          $('actions').close();
          try { compare(await api(key+'/history/'+item.version),'restore'); }
          catch(e){alertText(e.message);}
        };
        if (legacy) {archive.append(b);count++;}
        else list.append(b);
      }
      if (count) {
        summary.textContent='旧版保存记录（'+count+'）';
        list.append(archive);
      }
    } catch(e) {list.textContent=e.message;}
  };
  document.querySelectorAll('button[data-mode]').forEach(b=>b.onclick=()=>setMode(b.dataset.mode));
  $('toggle').onclick=()=>setMode(mode==='preview'?'edit':'preview');
  document.addEventListener('compositionstart',()=>{composing=true;});
  document.addEventListener('compositionend',()=>{composing=false;change();});
  src.oninput=e=>{
    trackPositions();change();
    if (e.inputType==='insertFromPaste' || e.inputType==='insertFromDrop') checkHeading(true);
    else if (e.inputType==='insertLineBreak' || e.inputType==='insertParagraph' ||
             !e.inputType || e.data?.includes('\n')) checkHeading();
  };
  src.addEventListener('blur',()=>{if (!composing && dirty && !$('title').value) checkHeading(true);});
  $('fields').oninput=change;
  document.onkeydown=e=>{
    if (e.key.toLowerCase()==='s' && (e.ctrlKey||e.metaKey) && (e.isComposing||composing)) {
      e.preventDefault();return;
    }
    if (!e.isComposing && !composing && (e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='s') {
      e.preventDefault();
      if (!$('title').value) checkHeading(true);
      save(false,true);
    }
  };
  addEventListener('online',async()=>{await refresh();if (dirty) checkHeading();await save();});
  addEventListener('offline',()=>{refreshNeeded=true;failed(new Error('网络已断开'));});
  addEventListener('focus',refresh);
  addEventListener('pageshow',refresh);
  addEventListener('pagehide',()=>save(true));
  addEventListener('beforeunload',e=>{
    if (uploads.size || (dirty && !stored)) {e.preventDefault();e.returnValue='';}
  });
  document.onvisibilitychange=()=>document.hidden?save(true):refresh();
  if (window.visualViewport) visualViewport.onresize=()=>{
    body.style.height=visualViewport.height+'px';
    if (document.activeElement===src && !composing && mobile.matches) {
      $('properties').open=false;
      src.scrollIntoView({block:'nearest'});
    }
  };
  mobile.onchange=()=>setMode(mobile.matches?'edit':'split');
  let lastMode,local;
  try {
    lastMode=localStorage.getItem(namespace+'mode');
    local=Object.keys(localStorage).filter(k=>k.startsWith(prefix)).map(k=>({...JSON.parse(localStorage.getItem(k)),slot:k}))
      .sort((a,b)=>b.time.localeCompare(a.time))[0];
  } catch {}
  // A local recovery copy may predate the removal of per-article settings.
  if (local?.props) {
    delete local.props.recommended;
    delete local.props.theme;
  }
  write(current);setMode(mobile.matches?'edit':lastMode||'split');indicator();
  if (local && (local.source!==current.source || different(local.props,current.props))) {
    compare(local,'local');

  } else if (new URL(location.href).searchParams.has('import_md')) $('actions').showModal();
  if (local?.images?.length) alertText('请重新选择尚未上传的图片：'+local.images.join('、'));
})();
