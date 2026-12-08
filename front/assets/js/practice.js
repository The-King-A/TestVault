'use strict';
const SCOPE_KEY='practice.scope.v1';
const app=document.querySelector('#app'),message=document.querySelector('#message'),error=document.querySelector('#error');
let state,mistakes,mistakesError='',dirty=false,busy=false,scope=readScope(),route=location.hash,rendered=null;
const el=(tag,text,attrs={})=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;for(const[k,v]of Object.entries(attrs))n.setAttribute(k,v);return n;};
const add=(p,...nodes)=>{p.append(...nodes);return p;};
const link=(text,href)=>el('a',text,{href});
function button(text,id,fn){const b=el('button',text,{id,type:'button'});b.onclick=fn;return b;}
function field(p,label,id,value='',tag='textarea'){const n=el(tag,undefined,{id});n.value=value;add(p,el('label',label,{for:id}),n);return n;}
const lines=id=>document.getElementById(id).value.split('\n').filter(x=>x.trim());
async function api(path,data){let r;try{r=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});}catch{throw Error('网络连接失败；文字和勾选仍保留，请重试。');}const b=await r.json();if(!r.ok)throw Error((r.status===409?'版本冲突；请先复制草稿，再刷新。 ':'')+(b.error||'服务暂不可用'));return b;}
async function action(fn){if(busy)return;busy=true;app.inert=true;document.querySelector('header').inert=true;error.textContent='';try{await fn();}catch(e){error.textContent=e.message;}finally{busy=false;app.inert=false;document.querySelector('header').inert=false;}}
function allow(){return !dirty||confirm('存在未保存文字，离开会丢失本页草稿。继续？');}
document.addEventListener('click',e=>{const skip=e.target.closest('a.skip');if(skip){e.preventDefault();const target=document.querySelector(skip.getAttribute('href'));if(!target)return;const head=target.querySelector('h1, h2');const focus=head||target;if(head)head.setAttribute('tabindex','-1');focus.focus();return;}const a=e.target.closest('a');if(a&&(busy||(!a.getAttribute('href').startsWith('#')&&!allow())))e.preventDefault();});app.addEventListener('input',()=>dirty=true);app.addEventListener('change',()=>dirty=true);window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});window.addEventListener('hashchange',()=>{if(busy||!allow()){history.replaceState(null,'',route);return;}route=location.hash;dirty=false;render();});
async function load(){const query=scopeQuery();const old=state?.today;const [bootstrap,review]=await Promise.all([api('/api/practice'+query),api('/api/practice/mistakes').then(value=>({value}),error=>({error}))]);state=bootstrap;mistakes=review.value;mistakesError=review.error?.message||'';if(old&&old!==state.today)message.textContent='服务日期变为 '+state.today+'；请检查当天清单。';}
function go(hash){location.hash=hash;}
function focusView(root){const head=root.querySelector('h1, h2');if(!head)return;head.setAttribute('tabindex','-1');head.focus({preventScroll:true});}
function render(){app.replaceChildren();const parts=location.hash.slice(1).split('/'),id=decodeURIComponent(parts[1]||'');if(parts[0]==='new'||parts[0]==='edit')editor(parts[0]==='edit'?state.questions.find(q=>q.id===id):null,parts[0]==='new'?id:'');else if(parts[0]==='answer')answer(state.questions.find(q=>q.id===id));else home();const head=app.querySelector('h2');document.title=((parts[0]==='new'?'新建题目':parts[0]==='edit'?'编辑题目':parts[0]==='answer'?('作答 · '+((head||{}).textContent||'题目')):'答题练习'))+' · 学习工作台';const next=location.hash||'#home';if(rendered!==null&&rendered!==next){window.scrollTo(0,0);focusView(app);}rendered=next;}
function chips(p,ids){for(const id of ids){const k=state.knowledge.find(k=>k.id===id);p.append(link(k?.title||id,'/study.html#knowledge/'+encodeURIComponent(id)));p.append(document.createTextNode(' · '));}}
function reviewPanel(){const panel=add(el('section',undefined,{id:'mistakes'}),el('h2',mistakesError?'待复习（暂不可用）':'待复习（自查未完成 '+mistakes.items.length+'）'),el('p','自查未勾全不代表答错；系统不判断答案正确性。提交只代表完成自查。',{class:'muted'}));if(mistakesError)panel.append(el('p','待复习加载失败：'+mistakesError+'；可继续原有练习，刷新页面可重试。',{role:'status'}));else if(!mistakes.items.length)panel.append(el('p','暂无待复习：没有未提交草稿或最新提交自查未勾全的题目。'));else for(const item of mistakes.items){const row=add(el('p'),link(item.title,'#answer/'+encodeURIComponent(item.question_id)),el('span',' · '+(item.state==='draft_only'?'草稿未提交':'最新提交自查未勾全')+' · '+item.checked_count+'/'+item.rubric_count));if(item.submitted_at)row.append(el('span',' · '+when(item.submitted_at)+'提交',{class:'muted'}));panel.append(row);}return panel;}
const SOURCE={plan:'来自当天清单',review:'手动复习范围',today:'今日已学',all:'全部已发布',pending:'待复习',fallback:'热身题'};
const PLAN_STATUS={untouched:'未开始',draft:'有草稿',submitted:'已提交待自查',completed:'已完成自查'};
function notice(text){message.textContent=text;}
function readScope(){try{const raw=localStorage.getItem(SCOPE_KEY);if(raw){const v=JSON.parse(raw);if(v&&['today','all','review'].includes(v.mode)&&Array.isArray(v.ids)){const ids=v.ids.filter(x=>typeof x==='string'&&x.trim());if(v.mode!=='review'||ids.length)return {mode:v.mode,ids};}}}catch{}return {mode:'today',ids:[]};}
function saveScope(next){try{localStorage.setItem(SCOPE_KEY,JSON.stringify(next));}catch{}}
function scopeQuery(){if(scope.mode==='all')return '?scope=all';if(scope.mode==='review'&&scope.ids.length)return '?'+scope.ids.map(id=>'knowledge_id='+encodeURIComponent(id)).join('&');return '';}
function scopeLabel(){if(scope.mode==='all')return '全部已发布';if(scope.mode==='review')return '手动复习（'+scope.ids.length+' 个知识点）';return '今日已学（'+((state&&state.scope&&state.scope.knowledge_ids)||[]).length+' 个知识点）';}
function applyScope(next){scope=next;saveScope(next);action(async()=>{await load();render();notice('复习范围已更新：'+scopeLabel());});}
function planSection(){
  const total=state.plan_questions.length,done=state.plan_questions.filter(q=>q.plan_status==='completed').length;
  const section=add(el('section',undefined,{id:'plan-section'}),el('h2','今日计划'+(total?'（已完成自查 '+done+' / '+total+'）':'')));
  if(!total)section.append(el('p','今天还没有清单。可以从下面的「智能建议」里挑题加入，或直接调整清单。',{class:'muted'}));
  for(const q of state.plan_questions)section.append(add(el('p'),link(q.title,'#answer/'+q.id),el('span',' · '+(PLAN_STATUS[q.plan_status]||q.plan_status),{class:'muted'})));
  const edit=add(el('details'),el('summary','调整当天清单（允许全部取消）'));
  for(const q of state.questions.filter(q=>q.status==='published'&&q.knowledge_ids.some(id=>state.knowledge.some(k=>k.id===id)))){
    const c=el('input',undefined,{type:'checkbox','data-plan':q.id});c.checked=state.plan.question_ids.includes(q.id);
    edit.append(add(el('label',undefined,{class:'check'}),c,document.createTextNode(q.title)));
  }
  edit.append(button('保存当天清单','save-plan',()=>action(async()=>{await api('/api/practice/plan',{expected_version:state.plan.version,question_ids:[...edit.querySelectorAll(':checked')].map(n=>n.dataset.plan)});dirty=false;await load();render();message.textContent='当天清单已保存';})));
  section.append(edit);
  return section;
}
function suggestSection(){
  const section=add(el('section',undefined,{id:'suggest-section'}),el('h2','智能建议'));
  if(!state.recommendations.length){section.append(el('p','还没有可练习的题目。先新建题目，或到知识学习点「今日已学习」。',{class:'muted'}));return section;}
  for(const q of state.recommendations){
    const row=add(el('section'),link(q.title,'#answer/'+q.id));
    row.append(el('span',' '+(q.sources||[]).map(x=>SOURCE[x]||x).join(' · '),{class:'tag'}));
    chips(row,q.matched_knowledge_ids||[]);coverageTags(row,q);
    section.append(row);
  }
  return section;
}
function scopeSection(){
  const section=add(el('section',undefined,{id:'scope-section'}),el('h2','复习范围'),el('p','当前：'+scopeLabel()+'。范围会保存在本机，刷新或从别的页面返回都不会丢。',{class:'muted'}));
  const modes=add(el('div',null,{class:'actions',id:'scope-modes'}));
  for(const [mode,label] of [['today','今日已学'],['all','全部已发布'],['manual','手动选择']]){
    const current=mode==='manual'?scope.mode==='review':scope.mode===mode;
    const b=button(label,'scope-'+mode,()=>applyScope(mode==='manual'?{mode:'review',ids:scope.mode==='review'?scope.ids:[]}:{mode,ids:[]}));
    if(current)b.setAttribute('aria-pressed','true');
    modes.append(b);
  }
  section.append(modes);
  const pick=add(el('details'),el('summary','手动选择知识复习'));
  if(scope.mode==='review')pick.open=true;
  for(const k of state.knowledge){
    const c=el('input',undefined,{type:'checkbox','data-review':k.id});c.checked=scope.mode==='review'&&scope.ids.includes(k.id);
    pick.append(add(el('label',undefined,{class:'check'}),c,document.createTextNode(k.title)));
  }
  pick.append(button('按所选知识复习','apply-review',()=>{const ids=[...pick.querySelectorAll(':checked')].map(n=>n.dataset.review);if(!ids.length){notice('没有勾选知识点；要清除范围请点「今日已学」。');return;}applyScope({mode:'review',ids});}));
  section.append(pick);
  return section;
}
function home(){
  const next=state.plan_questions.find(q=>q.plan_status!=='completed');
  add(app,el('p','服务日期 '+state.today+' · 推荐范围：'+scopeLabel(),{id:'practice-ready',class:'muted'}),
    el('p','保存草稿不会完成练习；提交后的勾选仅代表自查，不代表答案正确。',{class:'notice'}),
    add(el('div',null,{class:'actions'}),button('新建题目','new-question',()=>go('new')),...(next?[button('继续今天的第 1 题','start-plan',()=>go('answer/'+next.id))]:[])));
  app.append(planSection(),suggestSection(),scopeSection(),reviewPanel());
  for(const k of state.unmatched_knowledge)app.append(add(el('section'),el('h3',k.title+' · 待配题'),link('创建关联题目','#new/'+encodeURIComponent(k.id))));
  const all=add(el('details'),el('summary','题目维护与历史题目'));
  for(const q of state.questions)all.append(add(el('p'),link(q.title+' · '+q.status,'#edit/'+q.id),document.createTextNode(' / '),link('作答与历史','#answer/'+q.id)));
  app.append(all);
  const past=add(el('details'),el('summary','历史每日清单'));
  for(const p of state.plans)past.append(el('p',p.date+' · '+p.question_ids.map(id=>state.questions.find(q=>q.id===id)?.title||id).join('、')));
  app.append(past);
}
function editor(q,preselect){
  add(app,link('← 练习首页','#home'),el('h2',q?'编辑题目':'新建题目'));
  const f=el('section');
  const title=field(f,'题目标题','question-title',q?.title||'','input');
  const prompt=field(f,'完整题干','question-prompt',q?.prompt||'');
  const status=field(f,'题目状态','question-status','','select');
  for(const v of ['draft','published','archived'])status.append(el('option',statusText(v),{value:v}));
  status.value=q?.status||'draft';
  const kind=field(f,'题目类型','question-kind','','select');
  for(const [v,label] of [['open','开放题（自己写答案，不判分）'],['judge','判断题'],['choice','单选题'],['pick','多选题']])kind.append(el('option',label,{value:v}));
  kind.value=q?.kind||'open';
  f.append(el('h3','关联知识（可多选）'));
  for(const k of state.knowledge){const c=el('input',undefined,{type:'checkbox','data-link':k.id});c.checked=q?q.knowledge_ids.includes(k.id):k.id===preselect;f.append(add(el('label',undefined,{class:'check'}),c,document.createTextNode(k.title)));}
  field(f,'关联场景（逗号分隔，如 S01,S04）','question-scenarios',(q?.scenario_ids||[]).join(','),'input');
  field(f,'关联项目（逗号分隔，如 T01）','question-tasks',(q?.task_ids||[]).join(','),'input');
  field(f,'选项（每行一个，客观题必填）','question-options',(q?.options||[]).join('\n'));
  field(f,'正确答案（第几项，从 1 开始；多选用逗号）','question-key',(q?.answer_key||[]).map(n=>n+1).join(','),'input');
  field(f,'为什么这样判（客观题必填）','question-why',q?.why||'');
  for(const [id,label] of [['reference_answer','参考答案'],['explanation','解题思路'],['rubric','自查清单（每行一项）'],['hints','渐进提示（每行一项）'],['mistakes','常见错误（每行一项）']])field(f,label,id,Array.isArray(q?.[id])?q[id].join('\n'):q?.[id]||'');
  const split=id=>(document.getElementById(id).value||'').split(',').map(v=>v.trim()).filter(Boolean);
  f.append(el('p','开放题必须写自查清单；客观题必须写 2–6 个选项、答案键和「为什么」。场景与项目只填已有编号，写错的编号会被拒绝保存。',{class:'muted'}),button('保存题目','save-question',()=>action(async()=>{
    const open=kind.value==='open';
    const saved=await api('/api/practice/questions'+(q?'/'+q.id:''),{expected_version:q?.version||0,status:status.value,title:title.value,prompt:prompt.value,
      knowledge_ids:[...f.querySelectorAll('[data-link]:checked')].map(n=>n.dataset.link),
      scenario_ids:split('question-scenarios'),task_ids:split('question-tasks'),
      reference_answer:document.getElementById('reference_answer').value,explanation:document.getElementById('explanation').value,
      rubric:lines('rubric'),hints:lines('hints'),mistakes:lines('mistakes'),
      kind:kind.value,options:open?[]:lines('question-options'),
      answer_key:open?[]:split('question-key').map(n=>Number(n)-1),why:open?'':document.getElementById('question-why').value});
    q=saved;const index=state.questions.findIndex(item=>item.id===saved.id);if(index<0)state.questions.push(saved);else state.questions[index]=saved;
    history.replaceState(null,'','#edit/'+saved.id);route=location.hash;dirty=false;message.textContent='题目已保存 · '+statusText(saved.status);
    try{await load();render();}catch(e){message.textContent+='；列表刷新失败，已保留题目 ID，重试会更新原题。';throw e;}
  })));
  if(q)f.append(button('进入作答','open-answer',()=>go('answer/'+q.id)));
  app.append(f);
}
function reference(p,q,own){add(p,el('h3','自己的答案'),el('p',own||'尚未填写',{class:'prose'}),el('h3','参考答案'),el('p',q.reference_answer,{class:'prose'}),el('h3','解析'),el('p',q.explanation,{class:'prose'}));for(const[t,items]of [['常见错误',q.mistakes],['自查依据',q.rubric]]){p.append(el('h3',t));for(const text of items)p.append(el('p',text,{class:'prose'}));}}
function journalSection(q){
  const section=add(el('section',undefined,{id:'practice-journal'}),el('h3','练习过程记录'),
    el('p','只记录你自己的思路、疑问和待核对点；它不参与评分、提示与推荐。保存后刷新或从别的页面返回都还在。',{class:'muted'}));
  const note=field(section,'过程记录','journal-note','');
  note.maxLength=4000;
  const status=el('p','正在读取…',{class:'muted',id:'journal-state'});
  section.append(status,button('保存记录','save-journal',()=>action(async()=>{
    const saved=await api('/api/practice/questions/'+q.id+'/journal',{expected_version:version,note:note.value});
    version=saved.version;note.value=saved.note;dirty=false;
    status.textContent='已保存于 '+stamp(saved.updated_at)+' · 修订 '+saved.version;
    message.textContent='练习记录已保存';
  })));
  let version=0;
  api('/api/practice/questions/'+q.id+'/journal').then(view=>{
    version=view.version;note.value=view.note||'';
    status.textContent=view.version?'已保存于 '+stamp(view.updated_at)+' · 修订 '+view.version:'还没有记录；写完点下面的「保存记录」。';
  }).catch(e=>{status.textContent='记录暂时无法读取：'+e.message;});
  return section;
}
const STATUS_LABEL={draft:'草稿',published:'已发布',archived:'已归档'};
function statusText(value){return STATUS_LABEL[value]||value;}
function when(value){if(!value)return '';const d=new Date(value);if(Number.isNaN(d.getTime()))return String(value);const p=n=>String(n).padStart(2,'0');return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;}
function stamp(value){return when(value)||'—';}
function coverageTags(parent,q){
  for(const s of q.scenario_titles||[])parent.append(el('span','场景 '+s.id+' · '+s.title,{class:'tag'}));
  for(const t of q.task_titles||[])parent.append(el('span','项目 '+t.id+' · '+t.title,{class:'tag'}));
}
function kindText(kind){return kind==='judge'?'判断题':kind==='choice'?'单选题':kind==='pick'?'多选题':'问答题';}
function objective(q){
  const past=state.submissions.filter(s=>s.question_id===q.id);
  let version=(state.drafts[q.id]||{version:0}).version;
  add(app,link('← 练习首页','#home'),el('h2',q.title),
      el('p','服务日期 '+state.today+' · 题目 v'+q.version+' · '+kindText(q.kind),{class:'muted',id:'answer-date'}));
  chips(app,q.knowledge_ids);
  coverageTags(app,q);
  app.append(el('p',q.prompt,{class:'prose'}));
  const form=el('section',undefined,{id:'objective-form'});
  const multi=q.kind==='pick';
  q.options.forEach((text,i)=>{
    const input=el('input',undefined,{type:multi?'checkbox':'radio',name:'selection',value:String(i),'data-option':i});
    form.append(add(el('label',undefined,{class:'check'}),input,document.createTextNode(text)));
  });
  form.append(el('p',multi?'多选题：把认为对的都选上，少选或多选都算错。':'单选题：选一个。判分只看你选了什么，不看解释。',{class:'muted'}));
  const feedback=el('section',undefined,{id:'objective-feedback',hidden:''});
  feedback.append(el('h3','判定'));
  form.append(button('提交答案','grade-answer',()=>grade()));
  app.append(form,feedback);
  if(past.length){
    const last=past[past.length-1];
    form.append(el('p','上一次：'+(last.correct?'答对':'答错')+' · '+when(last.at)+' · 共 '+past.length+' 次',{class:'muted',id:'objective-last'}));
  }
  function grade(){
    const selection=[...form.querySelectorAll('input:checked')].map(n=>Number(n.value));
    if(!selection.length){notice('先选一个再提交。');return;}
    return action(async()=>{
      const saved=await api('/api/practice/questions/'+q.id+'/grade',{expected_version:version,selection});
      version=saved.draft.version;state.drafts[q.id]=saved.draft;state.submissions.push(saved.submission);
      feedback.hidden=false;
      feedback.replaceChildren(el('h3','判定'),el('p',saved.correct?'答对了。':'答错了。',{class:'verdict '+(saved.correct?'ok':'bad')}),
        el('p','正确答案：'+saved.answer_key.map(i=>q.options[i]).join('；'),{class:'prose'}),
        el('p','为什么：'+saved.why,{class:'prose'}),
        saved.explanation?el('p','补充：'+saved.explanation,{class:'muted prose'}):document.createTextNode(''));
      message.textContent=saved.correct?'已判分：答对。':'已判分：答错，原因写在下面。';
      dirty=false;
      form.querySelectorAll('input').forEach(n=>n.disabled=true);
      const next=[...state.plan_questions,...state.recommendations].find(r=>r.id!==q.id&&!state.submissions.some(s=>s.completed&&s.question_id===r.id));
      const row=el('div',undefined,{class:'actions'});
      row.append(link('去给这个知识点写一条用例','/compare.html'+(q.knowledge_ids&&q.knowledge_ids.length?'?knowledge='+encodeURIComponent(q.knowledge_ids[0]):'')),
        button('再答一次','retry-answer',()=>{feedback.hidden=true;form.querySelectorAll('input').forEach(n=>{n.disabled=false;n.checked=false;});form.scrollIntoView({block:'start'});}));
      if(next)row.append(button('继续下一题','next-question',()=>go('answer/'+next.id)));
      feedback.append(row);
      feedback.scrollIntoView({block:'start'});
    });
  }
}

function answer(q){if(!q){app.append(el('p','题目不存在。'));return;}if(q.kind&&q.kind!=='open'){objective(q);return;}add(app,link('← 练习首页','#home'),el('h2',q.title),el('p','服务日期 '+state.today+' · 题目 v'+q.version+' · '+statusText(q.status),{class:'muted',id:'answer-date'}));chips(app,q.knowledge_ids);coverageTags(app,q);app.append(el('p',q.prompt,{class:'prose'}));const hint=el('div',undefined,{id:'hint-list'});let count=0;app.append(hint,button('展开下一条提示','next-hint',()=>{if(count<q.hints.length)hint.append(el('p',q.hints[count++],{class:'notice'}));}));const draft=state.drafts[q.id]||{version:0,answer:'',self_checks:[]};let draftVersion=draft.version;const form=el('section');const stored=String(draft.answer||'').trim();const resumed=el('section',undefined,{id:'draft-notice',hidden:''});const answer=field(form,'我的答案','answer',stored?'':draft.answer);q.rubric.forEach((text,i)=>{const c=el('input',undefined,{type:'checkbox','data-check':i});c.checked=stored?false:draft.self_checks.includes(i);form.append(add(el('label',undefined,{class:'check'}),c,document.createTextNode(text)));});if(stored){resumed.hidden=false;resumed.append(el('p','这里有你在 '+when(draft.at)+' 保存过的草稿，共 '+stored.length+' 字。为了不让旧答案混成新答案，先空着。',{class:'notice'}),add(el('div',undefined,{class:'actions'}),button('接着改这份草稿','resume-draft',()=>{answer.value=draft.answer;form.querySelectorAll('[data-check]').forEach(n=>{n.checked=draft.self_checks.includes(Number(n.dataset.check));});resumed.hidden=true;answer.focus();}),button('清空重写','discard-draft',()=>{answer.value='';form.querySelectorAll('[data-check]').forEach(n=>{n.checked=false;});resumed.hidden=true;answer.focus();})));form.prepend(resumed);}form.append(el('p','自查勾选表示你核对过这些要点；系统不判断答案正确性。保存草稿会恢复为练习中。',{class:'muted'}));const ref=add(el('details',undefined,{id:'reference'}),el('summary','参考答案与解析（可提前查看，不等于答对）'));reference(ref,q,answer.value);const save=submit=>action(async()=>{const data={expected_version:draftVersion,answer:answer.value,self_checks:[...form.querySelectorAll(':checked')].map(n=>Number(n.dataset.check))};if(submit)data.question_version=q.version;const saved=await api('/api/practice/questions/'+q.id+(submit?'/submit':'/draft'),data);draftVersion=submit?saved.draft.version:saved.version;state.drafts[q.id]=submit?saved.draft:saved;if(submit){state.submissions.push(saved.submission);if(saved.today!==state.today){state.today=saved.today;document.getElementById('answer-date').textContent='服务日期 '+saved.today+' · 题目 v'+q.version+' · '+statusText(q.status);}}dirty=false;message.textContent=submit?'已提交自查；请查看参考答案与解析。没有自动判分。':'草稿已保存；尚未提交自查。';if(submit){ref.replaceChildren(el('summary','参考答案与解析'));reference(ref,saved.submission.question,saved.submission.answer);const view=document.getElementById('view-reference');view.hidden=false;historyView.append(historyItem(saved.submission));}try{const oldDay=state.today;await load();const dateLine=document.getElementById('answer-date');dateLine.textContent='服务日期 '+state.today+' · 题目 v'+q.version+' · '+statusText(q.status);if(oldDay!==state.today)message.textContent+=' 服务日期已变化，请检查当天清单。';}catch(e){message.textContent+=' 已保存；日期与清单刷新失败，请保留文字后重新载入。';error.textContent=e.message;} });const sameSubmit=()=>{const text=answer.value.trim(),checks=[...form.querySelectorAll(':checked')].map(n=>Number(n.dataset.check)).sort((a,b)=>a-b).join(',');return state.submissions.some(s=>s.question_id===q.id&&String(s.answer||'').trim()===text&&[...(s.self_checks||[])].sort((a,b)=>a-b).join(',')===checks);};
form.append(button('保存草稿','save-draft',()=>save(false)),button('提交自查','submit-answer',()=>{if(sameSubmit()&&!confirm('这次的内容与上一次提交完全相同；再提交会在历史里多一条一样的快照。继续提交？'))return;save(true);}));if(q.status!=='published'){form.querySelectorAll('button').forEach(b=>b.disabled=true);form.append(el('p','此题当前未发布，仅可查看已有历史。'));}app.append(form,journalSection(q));const view=button('查看参考答案与解析','view-reference',()=>{ref.open=true;ref.scrollIntoView({block:'start'});});view.hidden=!state.submissions.some(s=>s.question_id===q.id);app.append(view,ref);const historyView=add(el('section',undefined,{id:'history'}),el('h3','提交历史 · 保留当时题目与参考'));for(const s of state.submissions.filter(s=>s.question_id===q.id))historyView.append(historyItem(s));const done=new Set(state.submissions.filter(x=>x.completed).map(x=>x.question_id));
const pool=[...state.plan_questions,...state.recommendations];
const upcoming=pool.filter(r=>r.id!==q.id&&!done.has(r.id));
if(upcoming.length)app.append(add(el('section',undefined,{class:'actions'}),el('p','同一范围内的下一题：'+upcoming[0].title,{class:'muted'}),button('继续下一题','next-question',()=>go('answer/'+upcoming[0].id))));
app.append(historyView);}
function historyItem(s){const d=add(el('details'),el('summary',when(s.at)+' · 题目 v'+s.question.version+' · '+(s.correct===true?'已答对':s.correct===false?'已答错':s.completed?'已完成自查':'已提交')));reference(d,s.question,s.answer);for(const k of s.knowledge)d.append(link(k.title+' · 当时资产 v'+k.asset_version+' / 教学 v'+k.teaching_version,'/study.html#knowledge/'+encodeURIComponent(k.id)));return d;}
action(async()=>{await load();render();});
