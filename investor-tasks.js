/* Private task panels use the same records on the workbench and their parent pages. */
const investorTasks = (() => {
  const clock = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'});
  const today = () => clock.format(new Date());
  const pending = (task, day = today()) => task.status === '待验证' ||
    task.status === '暂缓' && Boolean(task.due && task.due<=day);
  function node(tag,text) {
    const el=document.createElement(tag);
    if (text) el.textContent=text;
    return el;
  }
  function button(title,action) {
    const el=node('button',title);
    el.type='button';
    el.onclick=action;
    return el;
  }
  function field(label, tag, name, initial='') {
    const host=node('label',label), input=node(tag);
    input.name=name;
    input.value=initial;
    host.append(input);
    return {host,input};
  }
  function href(owner) {
    if (owner.type==='judgment') return 'judgments.html?judgment='+owner.id;
    return 'projects.html?project='+owner.id+(owner.type==='candidate'?'#candidate-'+owner.entityId:'');
  }

  function mount(host,{owner,limit=6,parentName=()=>'',suggestion=''}={}) {
    let refreshVersion=0, mode='pending', shown=limit, editing=null;
    const list=node('div'), status=node('p');
    status.setAttribute('role','status');
    const controls=node('div');
    const filters=[['pending','待处理'],['deferred','暂缓'],['done','已处理'],['all','全部']];
    const modal=node('dialog');
    const heading=node('h3');
    heading.id='task-title-'+crypto.randomUUID();
    modal.setAttribute('aria-labelledby',heading.id);
    const form=node('form'), actions=node('div'), error=node('p');
    error.setAttribute('role','status');
    const content=field('任务内容','textarea','content');
    content.input.maxLength=2000;
    const due=field('复核日期（北京时间）','input','due');
    due.input.type='date';
    const result=field('处理结果','textarea','result');
    result.input.maxLength=4000;
    const submit=node('button','保存');
    submit.type='submit';
    const close=button('取消',()=>modal.close());
    actions.append(submit,close);
    form.append(heading,content.host,due.host,result.host,actions,error);
    modal.append(form);
    let opener;
    modal.addEventListener('close',()=>{
      editing=null;
      if (opener?.isConnected) opener.focus();
      else stateButtons.find(button=>button.getAttribute('aria-pressed')==='true')?.focus();
    });
    function edit(task,transition,initial='') {
      opener=document.activeElement;
      editing={task,transition};
      error.textContent='';
      heading.textContent=task ? transition+' · '+task.content : '创建下一步';
      content.host.hidden=Boolean(task);
      content.input.required=!task;
      content.input.value=initial;
      due.host.hidden=transition==='已处理';
      due.input.value=task?.due || '';
      result.host.hidden=transition!=='已处理';
      result.input.required=transition==='已处理';
      result.input.value='';
      modal.showModal();
      (task ? (transition==='已处理' ? result.input : due.input) : content.input).focus();
    }
    form.onsubmit=async event=>{
      event.preventDefault();
      if (!editing) return;
      const {task,transition}=editing;
      submit.disabled=true;
      try {
        if (task) await faStore.transitionTask(task.id,transition,{due:due.host.hidden?'':due.input.value,result:result.input.value,revision:task.revision});
        else await faStore.createTask(owner,content.input.value,due.input.value);
        modal.close();
        status.textContent='任务已保存。';
        refresh();
      } catch (failure) {error.textContent=failure.message || '保存失败，输入仍在，可重试。';}
      finally {submit.disabled=false;}
    };
    const stateButtons=filters.map(([key,label])=>button(label,()=>{mode=key;shown=limit;refresh();}));
    controls.append(...stateButtons);
    if (owner) controls.append(button('创建下一步',()=>edit(null,'',suggestion)));
    host.classList.add('investor-tasks');
    host.replaceChildren(controls,status,list,modal);
    function row(task,day) {
      const card=node('article');
      card.append(node('h4',task.content));
      if (!owner) {
        const link=node('a',parentName(task.owner)||'打开所属记录');
        link.href=href(task.owner);
        card.append(link);
      }
      const state=task.status==='暂缓' && pending(task,day) ? '复核已到期' : task.status;
      card.append(node('p',[state,task.due ? (pending(task,day) && task.due<day ? '已过复核日 '+task.due : '复核 '+task.due) : ''].filter(Boolean).join(' · ')));
      if (task.result) card.append(node('p',task.result));
      const bar=node('div');
      if (pending(task,day)) bar.append(button('标记已处理',()=>edit(task,'已处理')),button('暂缓',()=>edit(task,'暂缓')));
      else bar.append(button('重新开启',()=>edit(task,'待验证')));
      card.append(bar);
      if (task.history?.length) {
        const history=node('details');
        history.append(node('summary','处理历史'));
        for (const entry of [...task.history].reverse()) {
          history.append(node('p',[entry.at.slice(0,10),entry.status,entry.due,entry.result].filter(Boolean).join(' · ')));
        }
        card.append(history);
      }
      return card;
    }
    async function refresh() {
      const version=++refreshVersion;
      try {
        const tasks=await faStore.listTasks(owner);
        if (version!==refreshVersion || !host.isConnected) return;
        filters.forEach(([key],i)=>stateButtons[i].setAttribute('aria-pressed',String(key===mode)));
        const day=today();
        const rows=tasks.filter(task=>mode==='all' ||
          (mode==='pending' && pending(task,day)) || (mode==='done' && task.status==='已处理') ||
          (mode==='deferred' && task.status==='暂缓' && !pending(task,day)));
        rows.sort((a,b)=>(a.due||'9999').localeCompare(b.due||'9999') || b.updatedAt.localeCompare(a.updatedAt));
        list.replaceChildren(...rows.slice(0,shown).map(task=>row(task,day)));
        if (!rows.length) list.append(node('p',mode==='pending'?'暂无待处理任务。':'暂无此状态的任务。'));
        if (rows.length>shown) list.append(button('显示更多 · 剩余 '+(rows.length-shown)+' 项',()=>{shown+=20;refresh();}));
      } catch {if (version===refreshVersion) list.replaceChildren(node('p','暂时无法读取任务。'),button('重试',refresh));}
    }
    return {refresh};
  }
  return {mount,pending};
})();
