'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const names = {knowledge:'知识',documents:'规范文档',clauses:'规范条款',scenarios:'测试场景',cases:'测试用例'};
  const definitions = {
    knowledge:[['title','标题','required'],['summary','摘要','required area'],['content','完整正文','area'],['examples','示例','area'],['pitfalls','易错点','area'],['related_ids','相关知识','multi knowledge'],['prerequisite_ids','前置知识','multi knowledge'],['contrast_ids','对照知识','multi knowledge'],['clause_ids','关联条款','multi clauses']],
    documents:[['title','标题','required'],['source_type','来源类型','enum manual imported reference'],['source_ref','来源文字或地址',''],['document_version','文档业务版本',''],['content','正文','required area']],
    clauses:[['document_id','所属文档','single documents required'],['clause_number','文档内唯一编号','required'],['title','标题','required'],['content','条款正文','required area']],
    scenarios:[['title','标题','required'],['domain','领域','required'],['difficulty','难度','required'],['requirement','需求','required area'],['risks','风险标签（每行一项）','lines'],['knowledge_ids','关联知识','multi knowledge'],['clause_ids','关联条款','multi clauses']],
    cases:[['scenario_id','所属场景','single scenarios required'],['title','标题','required'],['precondition','前置条件','area'],['steps','测试步骤','required area'],['expected','预期结果','required area'],['priority','优先级','enum P2 P0 P1 P3'],['risk_note','风险说明','area'],['risk_ids','关联风险 ID','multi risks'],['knowledge_ids','关联知识','multi knowledge'],['clause_ids','关联条款','multi clauses'],['source','来源','enum manual seed ai_adopted'],['source_run_id','来源生成运行','single runs']]
  };
  let cache = {}, runs = [], selected = null, kind = 'knowledge', busy = false, dirty = false;
  function guard () {
    if (!dirty) return true;
    return window.confirm('资产编辑区有未保存的修改，离开会丢失这些输入。继续离开？');
  }
  let teaching = null;
  const TEACHING = [['examples','补充示例'],['key_points','关键要点'],['mistakes','课程易错提醒'],['confusions','常见混淆'],['checklist','自查清单']];
  const node = (tag,text,cls) => {const el=document.createElement(tag); if(text!==undefined) el.textContent=text; if(cls) el.className=cls; return el;};
  const message = text => { $('asset-message').textContent=text; $('asset-message').hidden=false; $('asset-error').hidden=true; };
  const failure = error => { $('asset-message').hidden=true; $('asset-error').textContent=error.status===409?'版本冲突：服务器已有新修订，草稿已保留。请先复制草稿，再重新载入最新详情后合并保存。':error.message; $('asset-error').hidden=false; };
  async function api(path,data) {
    let response;
    try {response=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});}
    catch {throw new Error('网络请求失败，草稿已保留，请检查本地服务后重试。');}
    let result; try {result=await response.json();} catch {throw new Error('服务返回无效响应，草稿已保留。');}
    if(!response.ok) {const error=new Error(result.error||'服务请求失败，草稿已保留。');error.status=response.status;throw error;}
    return result;
  }
  function label(item) {return `${item.title||item.label||item.id} · ${item.id}${item.status==='archived'?'（已归档）':''}`;}
  function optionsFor(type,asset) {
    if(type==='risks') {const scenarioId=$('asset-fields').querySelector('[name=scenario_id]')?.value||asset.scenario_id;return (cache.scenarios||[]).find(s=>s.id===scenarioId)?.risk_items||[];}
    if(type==='runs') return runs.filter(r=>r.task==='generate'&&r.status==='completed').map(r=>({...r,title:`${r.mode==='demo'?'Demo':'Live'} · ${r.model||r.model_slot} · ${when(r.created_at)}`}));
    return cache[type]||[];
  }
  function populate(control,type,values,asset) {
    const ids = Array.isArray(values)?values:values?[values]:[];
    control.replaceChildren();
    if(!control.multiple) {const blank=node('option','请选择');blank.value='';control.append(blank);}
    for(const item of optionsFor(type,asset)) {
      if(type==='knowledge'&&item.id===asset.id) continue;
      if(item.status==='archived'&&!ids.includes(item.id)) continue;
      const option=node('option',label(item));option.value=item.id;option.selected=ids.includes(item.id);control.append(option);
    }
    for(const id of ids) if(!Array.from(control.options).some(o=>o.value===id)){const option=node('option',`历史引用 · ${id}`);option.value=id;option.selected=true;control.append(option);}
  }
  function when(value){if(!value)return '';const d=new Date(value);if(Number.isNaN(d.getTime()))return String(value);const p=n=>String(n).padStart(2,'0');return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;}
  function scenarioBrief(asset) {
    const box = $('case-scenario-brief');
    if (!box) return;
    const select = $('asset-fields').querySelector('[name=scenario_id]');
    const chosen = (cache.scenarios || []).find(s => s.id === (select ? select.value : asset.scenario_id));
    if (kind !== 'cases' || !chosen) { box.hidden = true; box.replaceChildren(); return; }
    box.hidden = false;
    box.replaceChildren(
      node('p', '你正在为这个场景写用例：' + chosen.title + '（' + [chosen.domain, chosen.difficulty].filter(Boolean).join(' · ') + '）', 'muted'),
      node('p', '场景需求（照着它写，不要用到需求里没有的规则）：', 'muted'),
      node('p', chosen.requirement || '这个场景还没写需求。', 'prose'));
  }

  function form(asset) {
    asset = asset || {};
    selected=asset.id?asset:null;
    $('asset-editor').dataset.id=asset.id||'';
    $('editor-title').textContent=(asset.id?'编辑':'新建')+names[kind];
    $('asset-meta').textContent=asset.id?`ID ${asset.id} · 修订 ${asset.version} · ${asset.status==='archived'?'已归档':'使用中'} · ${when(asset.updated_at)}`:'保存后建立修订 1';
    $('asset-fields').replaceChildren();$('asset-history').replaceChildren();$('asset-relations').replaceChildren();
    if(kind==='knowledge'&&asset.id){const teaching=node('a','打开知识学习与教学补充');teaching.href='/study.html#knowledge/'+encodeURIComponent(asset.id);$('asset-relations').append(teaching);}
    for(const [key,title,spec] of definitions[kind]) {
      const parts=spec.split(' '), multi=parts.includes('multi'), single=parts.includes('single');
      const field=node('div',undefined,parts.includes('area')||multi||parts.includes('lines')?'field wide':'field');
      const caption=node('label',title+(parts.includes('required')?' *':''));caption.htmlFor='field-'+key;field.append(caption);
      const control=node(multi||single||parts[0]==='enum'?'select':parts.includes('area')||parts.includes('lines')?'textarea':'input');
      control.id='field-'+key;control.name=key;control.required=parts.includes('required');
      if(control.tagName==='INPUT'||control.tagName==='TEXTAREA') control.maxLength=['title','clause_number','source_ref'].includes(key)?300:20000;
      if(multi||single) {control.multiple=multi;populate(control,parts[1],asset[key],asset);}
      else if(parts[0]==='enum') {for(const value of parts.slice(1)){const o=node('option',value==='seed'?'seed · 内置样例，非金标准':value);o.value=value;control.append(o);}control.value=asset[key]||parts[1];}
      else control.value=parts.includes('lines')?(asset[key]||[]).join('\n'):asset[key]||'';
      field.append(control);
      if(multi) {const help=node('span',key==='risk_ids'?'选择当前场景风险。显示标签及稳定 ID；已归档风险仅保留已有引用。':'可按住 Ctrl / Command 多选；清空选择即解除此类关联。','help');help.id='help-'+key;control.setAttribute('aria-describedby',help.id);field.append(help);}
      if(key==='source_run_id') field.append(node('span','仅 ai_adopted 来源需要选择同场景的生成运行。普通手工用例无需选择。','help'));
      $('asset-fields').append(field);
      if(key==='scenario_id') control.addEventListener('change',()=>{const risk=$('asset-fields').querySelector('[name=risk_ids]');if(risk)populate(risk,'risks',[],{});scenarioBrief(asset);});
    }
    const reason=node('div',undefined,'field wide');const caption=node('label','修订原因');caption.htmlFor='field-change_reason';const input=node('input');input.name='change_reason';input.id=caption.htmlFor;input.maxLength=20000;reason.append(caption,input);$('asset-fields').append(reason);
    $('asset-archive').hidden=!asset.id;$('asset-history-load').hidden=!asset.id;$('asset-reload').disabled=!asset.id;
    executions(asset);
    $('asset-archive').textContent=asset.status==='archived'?'恢复资产':'归档资产';
    if(kind==='cases'&&asset.provenance) $('asset-relations').append(node('p',`${asset.provenance.mode==='demo'?'Demo · 固定样例':'Live'} 收录来源：${asset.provenance.source_run_id}。${asset.provenance.notice||''}`,'badge'));
    scenarioBrief(asset);
    renderTeaching(asset);
    if(kind==='knowledge'&&asset.id) loadTeaching(asset.id).then(view=>{
      if(selected&&selected.id===asset.id) renderTeaching(selected, view);
    });
    if(kind==='knowledge'&&asset.id) {
      const inbound=(cache.knowledge||[]).filter(k=>k.id!==asset.id&&(k.related_ids?.includes(asset.id)||k.contrast_ids?.includes(asset.id)));
      if(inbound.length) $('asset-relations').append(node('p','其他知识指向此项的相关/对照关联：'+inbound.map(label).join('；')+'。上方表单编辑本项的出向关联。','muted'));
    }
    renderList();
  }
  function renderTeaching(asset, view) {
    const host = $('asset-teaching');
    host.replaceChildren();
    teaching = null;
    if(kind!=='knowledge') {host.hidden = true; return;}
    host.hidden = false;
    if(!asset.id) {
      host.append(node('h2','教学补充'),
                  node('p','先保存这条知识的基础信息，再回来补写教学补充（课程讲解）。','muted'));
      return;
    }
    host.append(node('h2','教学补充 · 课程讲解（与基础正文分开保存）'));
    if(view === undefined) {host.append(node('p','正在读取这条知识的教学补充…','muted'));return;}
    if(view === null) {
      host.append(node('p','教学补充暂时无法读取（学习数据未启用或服务不可用）。基础正文仍可正常编辑。','muted'));
      return;
    }
    const body = view;
    teaching = body;
    host.append(node('p',`教学补充版本 ${body.teaching_version} · 保存后只影响教学讲解，不改基础正文。`,'muted'));
    const sectionArea = node('div');
    const controls = [];
    const addSection = (title, text) => {
      const wrapper = node('div','','field wide');
      const heading = node('label',`教学小节 ${controls.length+1} · 标题`);
      const titleInput = node('input'); titleInput.value = title || '';
      titleInput.id = `teaching-section-title-${controls.length}`; titleInput.dataset.teaching='section-title';
      titleInput.maxLength = 300;
      const bodyInput = node('textarea'); bodyInput.value = text || '';
      bodyInput.id = `teaching-section-body-${controls.length}`; bodyInput.dataset.teaching='section-body';
      bodyInput.maxLength = 20000;
      wrapper.append(heading, titleInput, node('label','正文'), bodyInput);
      controls.push({title:titleInput, body:bodyInput});
      sectionArea.append(wrapper);
    };
    for(const section of (body.sections||[])) addSection(section.title, section.body);
    host.append(sectionArea);
    const add = node('button','增加教学小节'); add.type = 'button'; add.id = 'teaching-add-section';
    add.addEventListener('click',()=>{addSection('','');});
    host.append(add);
    for(const [key, caption] of TEACHING) {
      const wrapper = node('div','','field wide');
      const label = node('label',caption+'（每行一项）'); label.htmlFor = `teaching-${key}`;
      const control = node('textarea'); control.id = `teaching-${key}`; control.name = `teaching_${key}`;
      control.maxLength = 20000; control.value = (body[key]||[]).join('\n');
      wrapper.append(label, control); host.append(wrapper);
    }
    const actions = node('div','','actions');
    const save = node('button','保存教学补充','primary'); save.type='button'; save.id='teaching-save';
    save.addEventListener('click',()=>mutate(async()=>{
      const data = {expected_version: teaching.teaching_version,
                    sections: controls.map(c=>({title:c.title.value, body:c.body.value}))};
      for(const [key] of TEACHING) data[key] = $('teaching-'+key).value.split('\n').map(v=>v.trim()).filter(Boolean);
      const fresh = await api('/api/study/knowledge/'+encodeURIComponent(asset.id)+'/content', data);
      renderTeaching(asset, fresh);
      message('教学补充已保存 · '+asset.id);
    }));
    const back = node('a','在知识学习中查看这条知识');
    back.href = '/study.html#knowledge/'+encodeURIComponent(asset.id);
    actions.append(save, back);
    host.append(actions);
  }
  async function loadTeaching(id) {
    cache.__teaching = cache.__teaching || {};
    try {
      const state = await api('/api/study');
      for(const item of state.knowledge) cache.__teaching[item.id] = item;
    } catch {return null;}
    return cache.__teaching[id] || null;
  }
  function payload() {
    const result={};
    for(const [key,,spec] of definitions[kind]) {
      const control=$('asset-fields').querySelector(`[name="${key}"]`);
      if(spec.startsWith('multi')) result[key]=Array.from(control.selectedOptions).map(o=>o.value);
      else if(spec==='lines') result[key]=control.value.split('\n').map(v=>v.trim()).filter(Boolean);
      else result[key]=key==='source_run_id'?(control.value||null):control.value;
    }
    const reason=$('field-change_reason').value;if(reason)result.change_reason=reason;
    if(selected)result.expected_version=selected.version;
    return result;
  }
  function renderList() {
    $('asset-list').replaceChildren();
    const items=(cache[kind]||[]).filter(a=>$('include-archived').checked||a.status!=='archived');
    if(!items.length)$('asset-list').append(node('p','暂无资产，请新建。','muted'));
    for(const item of items){const button=node('button',`${item.title} · 修订 ${item.version}${item.status==='archived'?' · 已归档':''}`);button.type='button';button.setAttribute('aria-current',String(item.id===selected?.id));button.addEventListener('click',()=>{if(!guard())return;openAsset(item.id);});$('asset-list').append(button);}
  }
  async function openAsset(id) {try{const asset=await api(`/api/assets/${kind}/${encodeURIComponent(id)}`);form(asset);dirty=false;$('asset-message').hidden=true;$('asset-error').hidden=true;}catch(e){failure(e);}}
  async function load() {
    const values=await Promise.all(Object.keys(names).map(k=>api(`/api/assets/${k}?include_archived=1`)));
    Object.keys(names).forEach((key,i)=>cache[key]=values[i]);
    const bootstrap=await api('/api/bootstrap');runs=bootstrap.runs||[];
    $('run-list').replaceChildren();if(!runs.length)$('run-list').append(node('p','暂无运行。请在工作台发起 Demo 或 Live 实验。','muted'));
    for(const run of runs){const button=node('button',`${run.mode==='demo'?'Demo':'Live'} · ${run.task} · ${when(run.created_at)} · ${run.id}`);button.type='button';button.dataset.runId=run.id;button.addEventListener('click',()=>showRun(run.id));$('run-list').append(button);}
    renderList();$('asset-loading').hidden=true;$('asset-ready').hidden=false;
  }
  async function mutate(action) {
    if(busy)return;
    busy=true;
    const locked=['asset-fields','asset-kind','asset-new','asset-reload','asset-refresh','asset-save','asset-archive'];
    locked.forEach(id=>$(id).disabled=true);
    $('asset-list').inert=true;
    try {await action();} catch(e){failure(e);} finally {
      busy=false;locked.forEach(id=>$(id).disabled=false);$('asset-list').inert=false;
      $('asset-reload').disabled=!selected;
    }
  }
  const markDirty = () => { dirty = true; };
  $('asset-editor').addEventListener('input', markDirty);
  $('asset-editor').addEventListener('change', markDirty);
  window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
  document.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!link) return;
    const href = link.getAttribute('href') || '';
    if (!href || href.startsWith('#') || link.classList.contains('skip')) return;
    if (!guard()) event.preventDefault();
  });
$('asset-editor').addEventListener('submit',event=>{event.preventDefault();mutate(async()=>{const asset=await api(`/api/assets/${kind}${selected?'/'+encodeURIComponent(selected.id):''}`,payload());form(asset);dirty = false;message('资产已保存');try{await load();}catch(e){failure(new Error('资产已提交，但刷新失败：'+e.message));}});});
  $('asset-archive').addEventListener('click',()=>{if(!guard())return;if(selected&&selected.status!=='archived'&&!window.confirm('归档后这条'+names[kind]+'不再出现在学习与练习页面，历史修订仍保留。确定归档 '+selected.title+' ？'))return;mutate(async()=>{if(!selected)return;const archived=selected.status!=='archived';const asset=await api(`/api/assets/${kind}/${encodeURIComponent(selected.id)}`,{expected_version:selected.version,status:archived?'archived':'active'});form(asset);message(archived?'资产已归档，历史与原有关联保留':'资产已恢复');dirty=false;await load();});});
  $('asset-reload').addEventListener('click',()=>{if(!guard())return;if(selected)openAsset(selected.id);});
  $('asset-new').addEventListener('click',()=>{if(!guard())return;$('asset-message').hidden=true;$('asset-error').hidden=true;form();dirty=false;});
  $('asset-kind').addEventListener('change',()=>{if(!guard()){$('asset-kind').value=kind;return;}kind=$('asset-kind').value;form();dirty=false;});
  $('include-archived').addEventListener('change',renderList);
  $('asset-refresh').addEventListener('click',()=>load().then(()=>message('列表与运行已刷新；编辑草稿保留。')).catch(failure));
  function disclosure(title,body,target) {const detail=node('details');detail.append(node('summary',title),node('pre',JSON.stringify(body,null,2)));target.append(detail);}
  $('asset-history-load').addEventListener('click',async()=>{if(!selected)return;try{const history=await api(`/api/assets/${kind}/${encodeURIComponent(selected.id)}/revisions`);$('asset-history').replaceChildren();for(const revision of history)disclosure(`修订 ${revision.version} · ${revision.change_reason} · ${when(revision.created_at)}`,revision.body,$('asset-history'));}catch(e){failure(e);}});
  async function showRun(id) {
    try {
      const run=await api('/api/runs/'+encodeURIComponent(id));const target=$('run-detail');target.replaceChildren();
      target.append(node('h3',`${run.mode==='demo'?'Demo · 固定样例':'Live · 真实模型调用'} / ${run.task}`),node('p',`来源模式 ${run.mode} · ${run.model||run.model_slot||''} · ${run.status} · ${run.id}`),node('p',run.notice||'请人工核对输出，结构检查不代表模型准确率。'));
      target.append(node('h3','不可变快照'));
      target.append(node('p',run.snapshot_origin==='legacy_partial'?'legacy_partial：旧运行只保留部分证据，缺失的历史依据为 null，不使用当前资产补造。':'captured：保留本次运行当时的需求、知识和条款。'));
      disclosure('查看完整快照（含输入、依据、原始输出及检查）',run.snapshot,target);
      disclosure('人工复核历史',run.human_review_history||[],target);
      if(run.review)target.append(node('p','模型审查：'+run.review));
      const candidates=run.snapshot?.generated_cases||[];
      for(const [index,candidate] of candidates.entries()) {
        const block=node('div',undefined,'candidate');block.append(node('h3',`${run.mode==='demo'?'Demo 候选':'模型候选'} ${index+1}：${candidate.title||''}`));
        for(const key of ['precondition','steps','expected','risk','priority'])block.append(node('p',`${key}：${typeof candidate[key]==='string'?candidate[key]:JSON.stringify(candidate[key]??'')}`));
        if(run.task==='generate'&&run.status==='completed'){const button=node('button','将此候选收录为用例');button.type='button';button.dataset.adopt=String(index);button.addEventListener('click',async()=>{button.disabled=true;try{const item=await api(`/api/runs/${encodeURIComponent(id)}/adopt`,{index});message(`${run.mode==='demo'?'Demo 候选':'候选'}已收录为用例 ${item.id}；原始快照保持不变。`);await load();}catch(e){failure(e);}finally{button.disabled=false;}});block.append(button);}
        target.append(block);
      }
      if(!candidates.length)target.append(node('p','此运行没有可收录的生成候选。','muted'));
    } catch(e){failure(e);}
  }
  async function openFromHash() {
    const target = decodeURIComponent(location.hash.replace(/^#/,''));
    if(!target) return false;
    if(!(cache.knowledge||[]).some(item=>item.id===target)) return false;
    $('asset-kind').value = 'knowledge'; kind = 'knowledge';
    await openAsset(target);
    return true;
  }

  // Hand-run log: the only place the project keeps "I actually ran this and here
  // is what happened". It never edits the case, its AI review or its score.
  const EXEC_RESULTS=[['passed','通过'],['failed','失败'],['blocked','阻塞']];
  function todayStamp(){const now=new Date();const pad=n=>String(n).padStart(2,'0');return now.getFullYear()+'-'+pad(now.getMonth()+1)+'-'+pad(now.getDate());}
  function executions(asset){
    const host=$('asset-relations');
    let panel=$('case-executions');
    if(panel) panel.remove();
    if(kind!=='cases'||!asset.id) return;
    panel=node('section','');
    panel.id='case-executions';
    panel.append(node('h3','执行记录'));
    panel.append(node('p','这里是手动执行的结果：日期、环境、实际发生了什么、证据放在哪。它只做记录，不改用例，也不影响 AI 评审的分数。','help'));
    const summary=node('p','正在读取执行记录……','muted');
    summary.id='executions-summary';
    const list=node('ol','');
    list.id='executions-list';
    const form=node('form','');
    form.id='execution-form';
    const select=node('select','');
    select.name='result';
    for(const [value,text] of EXEC_RESULTS){const option=node('option',text);option.value=value;select.append(option);}
    const day=node('input','');
    day.type='date';day.name='executed_on';day.value=todayStamp();
    const env=node('input','');
    env.name='environment';env.placeholder='本地 / 预发 / 生产';env.maxLength=120;
    const actual=node('textarea','');
    actual.name='actual';actual.placeholder='实际结果：状态码、页面提示、库里的变化';actual.maxLength=4000;
    const evidence=node('textarea','');
    evidence.name='evidence';evidence.placeholder='证据：截图文件名、日志时间点、trace 号';evidence.maxLength=4000;
    const save=node('button','保存这次执行','primary');
    save.type='submit';
    form.append(node('label','结果'),select,node('label','执行日期'),day,node('label','环境'),env,
      node('label','实际结果'),actual,node('label','证据'),evidence,save);
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      if(busy) return;
      busy=true;
      try{
        const payload={result:select.value,executed_on:day.value,environment:env.value,actual:actual.value,evidence:evidence.value};
        const saved=await api('/api/cases/'+encodeURIComponent(asset.id)+'/executions',payload);
        actual.value='';evidence.value='';
        message('执行记录已保存 · '+saved.result_label+' · '+saved.executed_on);
        await loadExecutions(asset.id);
      }catch(error){failure(error);}finally{busy=false;}
    });
    panel.append(summary,list,form);
    host.append(panel);
    loadExecutions(asset.id);
  }
  async function loadExecutions(caseId){
    const summary=$('executions-summary'),list=$('executions-list');
    if(!summary||!list) return;
    try{
      const data=await api('/api/cases/'+encodeURIComponent(caseId)+'/executions');
      const s=data.summary;
      summary.textContent=s.total?'共 '+s.total+' 次 · 通过 '+s.passed+' · 失败 '+s.failed+' · 阻塞 '+s.blocked:'还没有执行记录。写完实际结果再保存，这一条才会出现。';
      list.replaceChildren();
      for(const item of data.entries){
        const row=node('li','');
        row.append(node('strong',item.executed_on+' · '+item.result_label+(item.environment?' · '+item.environment:'')),
          node('p','实际：'+item.actual),
          item.evidence?node('p','证据：'+item.evidence):node('p','没有记录证据。这个结论以后无法复查。','help'));
        list.append(row);
      }
    }catch(error){
      summary.textContent='执行记录暂时无法读取：'+error.message;
      list.replaceChildren();
    }
  }

  load().then(()=>openFromHash()).then(found=>{if(!found)form();}).catch(e=>{$('asset-loading').textContent='本地资产加载失败，可点击上方刷新重试。';failure(e);});
})();
