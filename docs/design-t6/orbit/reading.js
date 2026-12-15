'use strict';
// 离线交互稿。只演示固定样例，用户输入不参与检索，也不发往服务端。
const thread = $('thread'), scenario = $('scenario'), question = $('question');
const icon = id => '<svg aria-hidden="true"><use href="#'+id+'"/></svg>';
const photoPath = (id, width) => '../../../build/images/'+width+'/'+examples[id].file;
const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
const previews = new Set();
let generation=0, attachment='', sceneChoice='', following=true;

function paragraph(parent,cls,text){
  const p=document.createElement('p');
  p.className=cls;
  p.textContent=text;
  parent.append(p);
  return p;
}
function sceneText(key){
  const s=scenes[key];
  return '帮我搭一套 '+s.title+' 穿搭，'+s.temp;
}
for(const [key,s] of Object.entries(scenes)){
  const b=document.createElement('button');
  b.innerHTML='<img alt="" src="'+photoPath(s.id,480)+'"><strong>'+s.title+'</strong><span>'+s.subtitle+' · '+s.temp+'</span>';
  b.querySelector('img').onerror=e=>{e.target.hidden=true};
  b.onclick=()=>{
    $('scenes').close();
    if(phase!=='idle')edit();
    idea.focus();
    const next=[idea.value.trim(),sceneText(key)].filter(Boolean).join('。');
    if(next.length>idea.maxLength){notice('字数不足以添加场景，请先缩短需求');return}
    idea.value=next;
    sceneChoice=key;
  };
  $('scenes').querySelector('div').append(b);
}
$('scene').onclick=()=>{collapse();$('scenes').showModal()};
$('scenes').onclose=wake;
$('arrangement').onchange=()=>$('receipt').classList.toggle('split',$('arrangement').value==='split');
$('scenario').onchange=()=>showPreview(true);
$('attach').append($('add').firstElementChild.cloneNode(true));
$('ask').append($('send').firstElementChild.cloneNode(true));
$('attach').onclick=()=>$('attachment').click();
function warn(message){$('warning').textContent=message}
function setAttachment(src){
  if(attachment){
    URL.revokeObjectURL(attachment);
    previews.delete(attachment);
  }
  attachment=src;
  if(src){
    previews.add(src);
    $('remove').querySelector('img').src=src;
  }
  $('remove').hidden=!src;
  warn('');
}
$('remove').onclick=()=>{setAttachment('');question.focus()};
$('attachment').onchange=async e=>{
  const token=generation;
  const src=await readPhoto(e,warn);
  if(!src)return;
  if(token===generation)setAttachment(src);
  else URL.revokeObjectURL(src);
};
function closePreview(){
  generation++;
  for(const src of previews)URL.revokeObjectURL(src);
  previews.clear();
  attachment='';
  $('remove').hidden=true;
  thread.replaceChildren();
  question.value='';
  warn('');
}
function showPreview(change=false){
  closePreview();
  if(!change)scenario.value=sceneChoice&&idea.value.includes(sceneText(sceneChoice))?sceneChoice:'weekend';
  const key=scenario.value;
  const prompts={
    gap:'想找一双分趾鞋，只看完全符合的款式。',
    chat:'想穿得特别一点。'
  };
  const sample=prompts[key]||sceneText(scenes[key]?key:'weekend');
  startTurn(change?sample:idea.value.trim(),change?'':upload,change?[]:picks,key);
}

// 卡片只读固定样例；示例里的匹配类型是待对齐的设计字段。
function resultCard(key){
  const ids=scenes[key]&&key!=='weekend'?[scenes[key].id]:['061','064'];
  const card=document.createElement('section');
  card.className='result';
  card.tabIndex=0;
  card.setAttribute('aria-label','搭配推荐');
  card.innerHTML='<div class="plate"></div><div class="caption"><nav aria-label="切换搭配">'+
    '<button aria-label="上一套">'+icon('prev')+'</button><span aria-live="polite"></span>'+
    '<button aria-label="下一套">'+icon('next')+'</button></nav><div class="copy"></div></div>'+
    '<div class="items"></div>';
  const plate=card.querySelector('.plate'), nav=card.querySelector('nav');
  const [prev,next]=nav.querySelectorAll('button');
  nav.hidden=ids.length===1;
  let index=0;
  function renderLook(at){
    const restoreFocus=card.contains(document.activeElement);
    index=(at+ids.length)%ids.length;
    const id=ids[index], look=examples[id];
    const missing=key==='missing', reference=id==='064';
    const link=label=>'<a href="'+look.source_page_url+'" target="_blank" rel="noopener noreferrer">'+label+icon('external')+'</a>';
    nav.querySelector('span').textContent=(index+1)+' / '+ids.length;
    function fallback(){
      plate.innerHTML='<span>暂缺搭配图 · #'+id+'</span>';
    }
    if(missing)fallback();
    else{
      plate.innerHTML='<button aria-label="放大搭配图"><img alt="#'+id+' '+look.title+'">'+icon('zoom')+'</button>';
      const img=plate.querySelector('img');
      img.onerror=()=>{
        if(!plate.contains(img))return;
        if(img.src.includes('/1200/'))img.src=photoPath(id,480);
        else fallback();
      };
      img.src=photoPath(id,1200);
      plate.firstChild.onclick=()=>{
        const large=$('viewer').querySelector('img');
        large.src=img.src;large.alt=img.alt;
        $('viewer').showModal();
      };
    }
    const [style,scene,season]=look.title.split(' · ');
    const match=key==='v0'?'':reference?'<strong class="reference">风格参考</strong>':'<strong>精确命中</strong>';
    card.querySelector('.copy').innerHTML=
      '<h2>'+style+'</h2><div class="byline"><i>#'+id+'</i>'+
      '<span class="season">'+scene+' · '+season+'</span>'+match+'</div>'+
      (reference&&match?'<p class="difference">同样是工装搭配，这套单穿适合 12–20℃，比需求的下限高 2℃。</p>':'')+
      (key==='v0'?'':'<p>'+notes[id]+'</p>')+link('查看出处');
    const list=card.querySelector('.items');
    list.innerHTML='<h3>搭配单品</h3><div>'+look.items.map(item=>
      '<section><small>'+item.id+'</small><h4>'+item.name+'</h4><div>价格待补'+
      (missing?'<span>链接待补</span>':link('品牌页（同款待找）'))+'</div></section>'
    ).join('')+'</div>';
    if(restoreFocus&&!card.contains(document.activeElement))card.focus({preventScroll:true});
  }
  prev.onclick=()=>renderLook(index-1);
  next.onclick=()=>renderLook(index+1);
  card.onkeydown=e=>{
    if(nav.hidden||!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();
    renderLook(index+(e.key==='ArrowLeft'?-1:1));
  };
  let start;
  plate.onpointerdown=e=>{
    if(nav.hidden)return;
    start=e.clientX;
    e.target.setPointerCapture(e.pointerId);
  };
  plate.onpointerup=e=>{
    if(start===undefined)return;
    if(Math.abs(e.clientX-start)>48)renderLook(index+(e.clientX<start?1:-1));
    start=undefined;
  };
  plate.onpointercancel=()=>{start=undefined};
  renderLook(0);
  return card;
}
function feedback(turn,fail){
  const bar=document.createElement('div');
  bar.className='votes';
  const notice=document.createElement('span');
  notice.className='feedback-message';
  notice.setAttribute('role','status');
  for(const label of ['赞','踩']){
    const button=document.createElement('button');
    button.setAttribute('aria-label',label);
    button.setAttribute('aria-pressed','false');
    button.innerHTML=icon('like');
    button.onclick=async()=>{
      for(const b of bar.querySelectorAll('button'))b.disabled=true;
      await wait(240);
      for(const b of bar.querySelectorAll('button'))b.disabled=false;
      if(fail){
        fail=false;
        notice.textContent='反馈未保存，请重试';
        return;
      }
      notice.textContent='';
      for(const b of bar.querySelectorAll('button'))b.setAttribute('aria-pressed',b===button);
    };
    bar.append(button);
  }
  bar.append(notice);
  turn.append(bar);
}
thread.onscroll=()=>{following=thread.scrollHeight-thread.scrollTop-thread.clientHeight<32};
function followEnd(){if(following)thread.scrollTop=thread.scrollHeight}
function lock(value){
  for(const id of ['attach','ask','question','remove'])$(id).disabled=value;
}
async function startTurn(text,src,selected,key){
  const token=++generation;
  lock(true);
  warn('');
  const turn=document.createElement('article');
  const request=paragraph(turn,'request',[...selected.map(i=>names[i]),text].filter(Boolean).join(' · '));
  if(src){
    const img=new Image();img.src=src;img.alt='参考图';request.prepend(img);
  }
  thread.append(turn);
  following=true;
  const answer=paragraph(turn,'answer','');
  const status=paragraph(turn,'progress','正在理解需求…');
  status.setAttribute('role','status');
  followEnd();
  const scene=scenes[key]||scenes.weekend;
  const events=[
    ['delta',key==='gap'?'你想找分趾鞋。':key==='chat'?'我们先定一下场合。':'这次看'+scene.title+'，气温 '+scene.temp+'。']
  ];
  if(key==='chat')events.push(['delta','你准备穿去哪里？']);
  else{
    events.push(['status','正在找搭配…']);
    if(key==='error')events.push(['error']);
    else if(key==='gap')events.push(['gap','当前库内缺口：没有符合要求的分趾鞋。愿意试试其他鞋头形状吗？']);
    else{
      const detail={weekend:'选一件短工装夹克，下面接直筒裤。',office:'长大衣和阔腿裤能让上下的线条连起来。',gallery:'同色西装和长裙能让上下连成一片。'}[scenes[key]?key:'weekend'];
      events.push(['status','正在核对单品…']);
      if(key==='v0')events.push(['delta',detail],['cards']);
      else events.push(['cards'],['status','正在整理回答…'],['delta',detail]);
    }
  }
  for(const [type,value] of events){
    await wait(350);
    if(token!==generation)return;
    if(type==='status')status.textContent=value;
    if(type==='delta')answer.append(value);
    if(type==='cards'){
      const card=resultCard(key);
      turn.insertBefore(card,status);
      // 先读整套搭配，不因下方单品和反馈出现而直接滚过大图。
      if(following){
        const plate=card.querySelector('.plate').getBoundingClientRect();
        const area=thread.getBoundingClientRect();
        thread.scrollTop+=Math.max(0,Math.min(plate.bottom-area.bottom+8,plate.top-area.top-8));
        following=false;
      }
    }
    if(type==='gap')paragraph(turn,'gap',value);
    if(type==='error'){
      status.className='failure';
      status.innerHTML='连接中断，回答未完成。<button>重试</button><button>修改需求</button>';
      const [retry,modify]=status.querySelectorAll('button');
      retry.onclick=()=>{turn.remove();scenario.value='weekend';startTurn(text,src,selected,'weekend')};
      modify.onclick=()=>{
        if(thread.children.length===1){idea.value=text;$('reset').click();return}
        question.value=text;setAttachment(src);turn.remove();lock(false);question.focus();
      };
      followEnd();
      retry.focus({preventScroll:true});
      return;
    }
    followEnd();
  }
  status.remove();
  feedback(turn,key==='vote');
  lock(false);
  followEnd();
}
$('follow').onsubmit=e=>{
  e.preventDefault();
  if(question.disabled)return;
  const text=question.value.trim();
  if(!text&&!attachment){warn('请写下想法或添加一张图片');question.focus();return}
  const src=attachment;
  attachment='';$('remove').hidden=true;question.value='';
  startTurn(text,src,[],scenario.value);
};
