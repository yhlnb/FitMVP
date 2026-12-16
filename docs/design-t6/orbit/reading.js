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
  return s.temp+'，'+s.title+'怎么穿？';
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
$('demos').onclick=()=>$('previewOptions').showModal();
scenario.onchange=()=>{$('previewOptions').close();showPreview(true)};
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

// 只对确知取景位置的演示图展示局部。缺图时保留单品入口。
function itemPicture(id,item,missing){
  const frame=document.createElement('span');
  frame.className='itemPicture';
  frame.textContent='单品图待补';
  if(missing||!item.detail)return frame;
  const [x,y,width]=item.detail;
  const img=new Image();
  img.alt=item.short+'，搭配原图局部';
  img.draggable=false;
  img.style.width=10000/width+'%';
  img.style.transform='translate(-'+x+'%,-'+y+'%)';
  img.onerror=()=>{
    if(img.src.includes('/1200/'))img.src=photoPath(id,480);
    else img.remove();
  };
  img.src=photoPath(id,1200);
  frame.append(img);
  return frame;
}

// v0.1 上线版：单品还没有独立图，主图用整张搭配原图，完整显示。
function lookPicture(id,cls){
  const look=examples[id];
  const frame=document.createElement('span');
  frame.className=cls;
  frame.textContent='搭配图待补 · '+look.title;
  const img=new Image();
  img.alt=look.title;
  img.draggable=false;
  img.onload=()=>frame.replaceChildren(img);
  img.onerror=()=>{if(img.src.includes('/1200/'))img.src=photoPath(id,480)};
  img.src=photoPath(id,1200);
  return frame;
}
function openViewer(id){
  const large=$('viewer').querySelector('img');
  large.src=photoPath(id,1200);
  large.alt=examples[id].title;
  $('viewer').showModal();
}

function productDetails(id,item,missing,whole){
  const look=examples[id], sale=look.purchase;
  const picture=whole?lookPicture(id,'itemPicture whole'):itemPicture(id,item,missing);
  $('detailImage').replaceChildren(picture);
  $('photoCredit').textContent='';
  $('productTitle').textContent=item.short;
  $('description').textContent=item.name;
  $('price').textContent=sale.price_label||'价格待补';
  const destination=$('destination');
  destination.textContent='链接待补';
  if(!missing&&/^https?:\/\//i.test(sale.product_url)){
    const link=document.createElement('a');
    link.href=sale.product_url;
    link.target='_blank';
    link.rel='noopener noreferrer';
    link.innerHTML='<span></span>'+icon('external');
    link.firstChild.textContent=sale.link_label;
    const host=document.createElement('small');
    host.textContent=link.hostname;
    link.firstChild.append(host);
    destination.replaceChildren(link);
  }
  $('source').href=look.source_page_url;
  $('source').hidden=!missing&&sale.product_url===look.source_page_url;
  const full=$('viewLook');
  full.hidden=Boolean(whole);
  full.disabled=true;
  full.textContent='暂无整套图片';
  if(whole){
    $('photoCredit').textContent='搭配原图，单品图待补';
    $('product').showModal();
    return;
  }
  const photo=picture.querySelector('img');
  if(photo)photo.onload=()=>{
    if(!picture.isConnected)return;
    $('photoCredit').textContent='搭配原图局部';
    full.disabled=false;
    full.textContent='查看整套搭配';
    full.onclick=()=>{
      const large=$('viewer').querySelector('img');
      large.src=photo.src;
      large.alt=look.title;
      $('viewer').showModal();
    };
  };
  $('product').showModal();
}

// v0.1 上线版的单品清单：品类、名称、价格、链接类型，整行打开详情。
function launchRows(id){
  const look=examples[id], sale=look.purchase;
  const list=document.createElement('div');
  list.className='rows';
  for(const item of look.items){
    const row=document.createElement('button');
    row.className='row';
    row.setAttribute('aria-haspopup','dialog');
    row.setAttribute('aria-label',item.category+'，'+item.short+'，'+sale.price_label+'，查看单品详情');
    row.innerHTML='<span class="cat"></span><span class="name"></span><span class="price"></span><span class="kind"></span>'+icon('next');
    const [cat,name,price,kind]=row.children;
    cat.textContent=item.category;
    name.textContent=item.short;
    price.textContent=sale.price_label||'价格待补';
    kind.textContent=/^https?:\/\//i.test(sale.product_url)?(sale.link_kind==='product'?'商品页':'品牌页'):'链接待补';
    row.onclick=()=>productDetails(id,item,false,true);
    list.append(row);
  }
  return list;
}

// 编号只用于关联本轮样例，界面只呈现穿搭建议和单品信息。
function resultCard(key,intro){
  const ids=scenes[key]&&key!=='weekend'?[scenes[key].id]:['061','064'];
  const card=document.createElement('section');
  card.className=key==='launch'?'result launch':'result';
  card.tabIndex=0;
  card.setAttribute('aria-label','搭配推荐');
  card.innerHTML='<div class="items"></div><div class="options">'+
    '<nav aria-label="切换搭配">'+
    '<button aria-label="上一套">'+icon('prev')+'</button><span aria-live="polite"></span>'+
    '<button aria-label="下一套">'+icon('next')+'</button></nav></div>';
  card.prepend(intro);
  const note=paragraph(intro,'styling','');
  const longQuestion=intro.querySelector('.long');
  if(longQuestion)card.prepend(longQuestion);
  const items=card.querySelector('.items'), nav=card.querySelector('nav');
  const [prev,next]=nav.querySelectorAll('button');
  nav.hidden=ids.length===1;
  let index=0;
  function renderLook(at){
    const focus=[...items.querySelectorAll('button')].indexOf(document.activeElement);
    index=(at+ids.length)%ids.length;
    const id=ids[index], look=examples[id];
    nav.querySelector('span').textContent=(index+1)+' / '+ids.length;
    note.textContent=key==='v0'||key==='launch'?'':notes[id];
    if(key==='launch'){
      const picture=document.createElement('button');
      picture.className='lookButton';
      picture.setAttribute('aria-label',look.title+'，查看搭配大图');
      picture.append(lookPicture(id,'lookPicture'));
      picture.onclick=()=>openViewer(id);
      items.replaceChildren(picture,launchRows(id));
      if(focus>=0)items.querySelectorAll('button')[focus]?.focus({preventScroll:true});
      return;
    }
    items.replaceChildren(...look.items.map(item=>{
      const button=document.createElement('button');
      button.className='piece';
      button.setAttribute('aria-haspopup','dialog');
      button.setAttribute('aria-label',item.short+'，查看单品详情');
      button.innerHTML='<span class="labelRow">'+item.short+icon('next')+'</span>';
      button.prepend(itemPicture(id,item,key==='missing'));
      button.onclick=()=>productDetails(id,item,key==='missing');
      return button;
    }));
    if(focus>=0)items.querySelectorAll('button')[focus]?.focus({preventScroll:true});
  }
  prev.onclick=()=>renderLook(index-1);
  next.onclick=()=>renderLook(index+1);
  card.onkeydown=e=>{
    if(nav.hidden||!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();
    renderLook(index+(e.key==='ArrowLeft'?-1:1));
  };
  let start;
  items.onpointerdown=e=>{
    if(nav.hidden)return;
    start=e.clientX;
    e.target.setPointerCapture(e.pointerId);
  };
  items.onpointerup=e=>{
    if(start===undefined)return;
    if(Math.abs(e.clientX-start)>48)renderLook(index+(e.clientX<start?1:-1));
    start=undefined;
  };
  items.onpointercancel=()=>{start=undefined};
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
  const pager=turn.querySelector('.options nav');
  if(pager)pager.before(bar);
  else turn.append(bar);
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
  const intro=document.createElement('div');
  intro.className='intro';
  turn.append(intro);
  const request=document.createElement('h2');
  request.className='request';
  intro.append(request);
  for(const i of selected){
    const chip=document.createElement('span');
    chip.className='chosen';
    chip.setAttribute('role','img');
    chip.setAttribute('aria-label',names[i]);
    chip.title=names[i];
    chip.append(sprite(i));
    request.append(chip);
  }
  request.append(text||(selected.length>1?'这些怎么搭？':'这件怎么搭？'));
  if(text.length>52)request.classList.add('long');
  if(src){
    const img=new Image();img.src=src;img.alt='参考图';request.prepend(img);
  }
  thread.append(turn);
  following=true;
  const answer=paragraph(intro,'answer','');
  const status=paragraph(turn,'progress','正在理解需求…');
  status.setAttribute('role','status');
  followEnd();
  const scene=scenes[key]?key:'weekend';
  const events=[
    ['delta',key==='gap'?'你想找分趾鞋。':key==='chat'?'我们先定一下场合。':{weekend:'用一件工装夹克搭直筒牛仔裤，',office:'长大衣配阔腿裤，',gallery:'西装和长裙选同一种浅米灰，'}[scene]]
  ];
  if(key==='chat')events.push(['delta','你准备穿去哪里？']);
  else{
    events.push(['status','正在找搭配…']);
    if(key==='error')events.push(['error']);
    else if(key==='gap')events.push(['gap','暂时没找到合适的分趾鞋。愿意试试其他鞋头形状吗？']);
    else{
      const detail={weekend:'脚下换双乐福鞋。',office:'把上下的线条连起来。',gallery:'再穿一双黑色厚底鞋。'}[scene];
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
      const card=resultCard(key,intro);
      turn.insertBefore(card,status);
      // 保留本轮问题和单品的位置，后续状态更新不抢走滚动。
      if(following){
        const bounds=card.getBoundingClientRect();
        const area=thread.getBoundingClientRect();
        thread.scrollTop+=Math.max(0,Math.min(bounds.bottom-area.bottom+8,bounds.top-area.top-8));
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
