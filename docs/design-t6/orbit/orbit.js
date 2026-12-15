'use strict';
const $ = id => document.getElementById(id);
const field = $('field'), idea = $('idea'), dock = $('dock'), hint = $('hint');
const instructions = hint.textContent;
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const names = [
  '做旧飞行员皮夹克', '窄框绿片墨镜', '银扣软皮手提包', '压纹便士乐福鞋',
  '银扣细皮带', '马海毛护耳帽', '方跟尖头短靴', '酒红高领针织衫',
  '浅米灰单扣西装', '原色直筒牛仔裤', '拉链露指皮手套', '灯芯绒领工装夹克',
  '深棕软手提包', '粗针圆领开衫', '蓝白条纹衬衫', '麂皮乐福鞋'
];
// 空间坐标为画幅比例，近景的卡面更亮、视差更大。最后三列为滚转、偏航、俯仰角。
const places = [
  [ .439,.398,1.14,-13, 17, -9], [.247,.459,.85, 14,-24,  9],
  [ .769,.247,.79, 14,-21,  7], [.578,.591,.71, 10, 26, -8],
  [ .102,.275,.45,-24, 27,-21], [.560,.164,.53, 14,-33, 13],
  [ .863,.583,.81,-16, 31,-10], [.661,.395,.91, 13, 19,  8],
  [ .301,.199,.55,  9, 31,-13], [.367,.642,.51, 20,-28, 14],
  [ .923,.322,.40, 30, 28,-16], [.135,.649,.66,-22,-31, 12],
  [ .737,.674,.38, 24,-30, -7], [.072,.473,.31, 28, 39, 18],
  [ .531,.365,.30,-21, 31, -5], [.256,.722,.34,  9,-30, 17]
];
const mix = (a,b,t) => a+(b-a)*t;
const cap = n => Math.max(0,Math.min(1,n));
const smooth = n => n*n*(3-2*n);
const lerpPose = (a,b,t) => a.map((v,i)=>mix(v,b[i],t));
const pointer = {x:0,y:0}, view = {x:0,y:0};
let phase = 'idle', active = null, focusCard = null, upload = '';
let tick = 0, previous = 0, started = 0, frame, width, height, scale, mouth;
let picks = [], noticeTimer;
function sprite(i) {
  const face = document.createElement('span');
  face.className = 'pic';
  face.style.backgroundPosition = (i%4)*100/3 + '% ' + Math.floor(i/4)*100/3 + '%';
  return face;
}
function activate(i) {
  if(phase!=='idle') return;
  active = i;
  cards.forEach(c=>c.el.classList.toggle('active',c.i===i));
  wake();
}
const cards = names.map((name,i)=>{
  const el = document.createElement('button');
  el.className = 'card';
  el.type = 'button';
  el.setAttribute('aria-label',name);
  el.setAttribute('aria-pressed','false');
  el.innerHTML = '<span class="plaque"><span class="number">' + String(i+1).padStart(2,'0') +
    '</span><svg aria-hidden="true" class="seal"><use href="#spark"/></svg></span><span class="label"></span>';
  el.lastElementChild.textContent = name;
  el.firstElementChild.append(sprite(i));
  el.style.setProperty('--angle', (128+places[i][3])+'deg');
  field.append(el);
  el.onpointerenter = ()=>activate(i);
  el.onpointerleave = ()=>{ if(active===i) activate(focusCard); };
  el.onfocus = ()=>{if(el.matches(':focus-visible')) {focusCard=i;activate(i)}};
  el.onblur = ()=>{focusCard=null;if(active===i) activate(null)};
  el.onclick = ()=>toggle(i);
  return {el,i,hover:0,pose:null};
});

const stage=$('world'), tunnel=$('tunnel'), light=tunnel.getContext('2d');
const PI=Math.PI;
const ramp=(lo,hi,t)=>smooth(cap((t-lo)/(hi-lo)));
let mode='space', layoutStart=0, burst, reducedTrip, layoutActive=false;
const rail=$('rail');
const velocities=Array.from({length:520},(_,i)=>({
  angle:i*2.39996, phase:(i*.754877666)%1, speed:.39+.7*((i*.61803)%1),
  length:.12+.37*((i*.1277)%1), power:.14+.8*((i*.3455)%1)**3
}));

// 星点只在尺寸变化时绘制。让深空静止，运动由卡片本身呈现。
function sky(){
  const canvas=$('sky'), ctx=canvas.getContext('2d');
  const ratio=Math.min(devicePixelRatio,1.6,2600/width);
  const w=canvas.width=Math.round(width*ratio), h=canvas.height=Math.round(height*ratio);
  tunnel.width=w;tunnel.height=h;
  light.setTransform(ratio,0,0,ratio,0,0);
  let seed=192;
  const rand=()=> (seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296;
  ctx.fillStyle='#07080e';ctx.fillRect(0,0,w,h);
  ctx.save();ctx.scale(w,h);
  const skyLight=ctx.createRadialGradient(.51,.50,.01,.51,.50,.63);
  skyLight.addColorStop(0,'#262842');skyLight.addColorStop(.47,'#171929');
  skyLight.addColorStop(1,'#08090f');
  ctx.fillStyle=skyLight;ctx.fillRect(0,0,1,1);ctx.restore();
  const layer=ctx.getImageData(0,0,w,h);
  for(let p=0;p<layer.data.length;p+=4){
    const v=(rand()-.5)*5;
    for(let j=0;j<3;j++)layer.data[p+j]+=v;
  }
  ctx.putImageData(layer,0,0);
  for(let i=0;i<980;i++){
    const x=rand()*w,y=rand()*h;
    ctx.fillStyle='rgba(222,228,255,'+(.09+rand()**3*.75)+')';
    ctx.beginPath();ctx.arc(x,y,(.32+rand()**6*1.1)*w/1580,0,2*PI);ctx.fill();
    if(i%131===0) {
      ctx.save();ctx.translate(x,y);ctx.scale(w/1740,w/1740);
      ctx.fillStyle='#d9e1ffae';
      ctx.beginPath();ctx.moveTo(0,-5);ctx.quadraticCurveTo(.5,0,4,0);
      ctx.quadraticCurveTo(0,.5,0,5);ctx.quadraticCurveTo(-.4,0,-4,0);
      ctx.quadraticCurveTo(0,-.5,0,-5);ctx.fill();ctx.restore();
    }
  }
}
function measure(){
  width=stage.clientWidth;height=stage.clientHeight;
  scale=Math.min(width/1390,height/870);
  mouth=dock.offsetTop;
  sky();wake();
}
function drift(c){
  const [u,v,s,z,y,x]=places[c.i];
  const t=tick*.00033+c.i*4.7;
  const a=reduced.matches?0:1;
  return [u*width+scale*(a*17*Math.sin(t)+view.x*38*(s-.4)),
    v*height+scale*(a*13*Math.cos(t*1.34)+view.y*29*(s-.4)),s*scale,
    z+a*4*Math.sin(t*.95),y+a*7*Math.cos(t*.68)-view.x*5,x+a*4*Math.sin(t)+view.y*5,
    .38+.62*cap((s-.28)/.56),Math.max(0,.52-s)*6*scale];
}
// 飞牌和星轨共享投影中心，输入框始终留在底部。
const FLIGHT=850, LAST=1780, CUT=2010, REVEAL=2450;
const moving=()=>phase==='collecting'||phase==='returning';
function projection(ms){
  const lift=ramp(45,950,ms);
  const rush=ramp(1200,LAST,ms);
  const impact=ramp(LAST-45,LAST+115,ms);
  const breathe=ramp(0,260,ms);
  return {
    ms, rush, impact, breathe,
    x:width/2,
    y:mix(mouth,height*.54,lift),
    force:ramp(130,1030,ms)*(1-ramp(1800,1970,ms)),
    zoom:1+.28*breathe+.30*rush
  };
}
function fly(c,lens){
  const start=c.start;
  const p=cap((lens.ms-c.delay)/FLIGHT);
  if(p===1) return [lens.x,lens.y,0,0,0,0,0,0];
  const push=ramp(0,.32,p)*(1-ramp(.32,.78,p));
  const depth=1/(1-push*(.21+.44*c.near)+p**5*4.1);
  const pull=1-ramp(.18,1,p);
  const delta=1-ramp(.05,.85,p);
  const reach=pull*(1+.10*lens.breathe)*Math.sqrt(depth);
  const spin=Math.sin(PI*p);
  const arc=spin*(.19+.14*c.near)+.045*lens.breathe;
  const dx=start[0]-lens.x, dy=start[1]-lens.y;
  const spread=spin*c.turn*scale*124;
  const x=lens.x+(dx*Math.cos(arc)-dy*Math.sin(arc)+spread)*reach;
  const y=lens.y+(dy*Math.cos(arc)+dx*Math.sin(arc)-scale*54*spin)*reach;
  // 沿视轴改变深度，远端的投影面积连续收缩到零。
  const s=start[2]*depth*(1+.14*lens.breathe)*(1-ramp(.48,1,p));
  const roll=start[3]*delta+spin*(c.turn*42+28)+6*lens.breathe*delta;
  const yaw=mix(start[4],-Math.sign(dx)*56,spin)+c.turn*spin*10;
  const pitch=mix(start[5],34,spin)+76*ramp(.57,1,p);
  // 掠过镜头的牌稍微失焦，靠近汇聚点时恢复清晰。
  const defocus=lens.force*push*c.near;
  return [x,y,s,roll,yaw,pitch,mix(start[6],1,ramp(0,.34,p)),start[7]*delta+defocus];
}

// 预绘两端和两侧都渐隐的星轨，避免对数百条线逐帧做高斯模糊。
function starTrail(){
  const strip=document.createElement('canvas');
  strip.width=128;strip.height=32;
  const ctx=strip.getContext('2d');
  ctx.scale(128,32);
  const tint=ctx.createLinearGradient(0,0,1,0);
  tint.addColorStop(0,'#e2e6ff00');
  tint.addColorStop(.16,'#e2e6ff');
  tint.addColorStop(.55,'#b2c0ff88');
  tint.addColorStop(1,'#a9b0ff00');
  ctx.fillStyle=tint;
  ctx.fillRect(0,0,1,1);
  ctx.globalCompositeOperation='destination-in';
  const softness=ctx.createLinearGradient(0,0,0,1);
  for(const d of [0,.25,.4,.5,.6,.75,1]){
    const offset=Math.abs(d-.5);
    const alpha=.65*Math.exp(-125*offset**2)+.35*Math.exp(-20*offset**2);
    softness.addColorStop(d,'rgba(0,0,0,'+alpha+')');
  }
  ctx.fillStyle=softness;
  ctx.fillRect(0,0,1,1);
  return strip;
}
const trail=starTrail();

function softFocus(force,impact){
  // 单层渐变限定峰值。最后一张牌消失时让光向外扩散，不再叠加白光。
  const radius=scale*(355+impact*160);
  light.save();
  light.scale(1,.83);
  const halo=light.createRadialGradient(0,0,0,0,0,radius);
  halo.addColorStop(0,'#bac5f7d4');
  halo.addColorStop(.055,'#a9b7f5a0');
  halo.addColorStop(.15,'#919fea78');
  halo.addColorStop(.34,'#7785d84a');
  halo.addColorStop(.62,'#626ec022');
  halo.addColorStop(1,'#5864bc00');
  light.globalAlpha=force*(.84+.13*impact);
  light.fillStyle=halo;
  light.fillRect(-radius,-radius,2*radius,2*radius);
  light.restore();
}
function drawTunnel(lens){
  const {ms,x,y,impact,force,rush}=lens;
  dock.style.opacity=1-ramp(0,340,ms);
  $('sky').style.transformOrigin='50% '+y+'px';
  $('sky').style.transform='scale('+(lens.zoom+.23*impact)+')';
  $('sky').style.filter='blur('+(force*(.8+.65*rush)).toFixed(2)+'px)';
  light.clearRect(0,0,width,height);
  light.save();
  light.translate(x,y);
  if(force>0){
    // 星光的运动方向与飞牌一致，发散距离服从透视投影。
    const dist=Math.hypot(width,height)*.65;
    for(const v of velocities){
      const r=(v.phase+(2-ms/1050)*v.speed+1)%1;
      const radius=(.01+r*r)*dist;
      const len=radius*force*v.length*(.28+1.15*rush);
      const angle=v.angle+.14*r;
      const edge=ramp(.28,.85,r);
      const thickness=scale*(4+3*v.power+edge*7);
      light.globalAlpha=v.power*force*ramp(.09,.27,r)*(1-ramp(.48,1,r))*(.72-.26*edge);
      light.save();
      light.rotate(angle);
      light.drawImage(trail,radius,-thickness/2,len,thickness);
      light.restore();
    }
    softFocus(force,impact);
  }
  light.restore();
  $('blink').style.opacity=ramp(1860,1980,ms);
}
function clearTunnel(){
  for(const id of ['dock','sky','blink','receipt'])$(id).removeAttribute('style');
  light.clearRect(0,0,width,height);
}
function paint(c,pose,layer){
  const [x,y,s,rz,ry,rx,alpha,blur]=pose;
  const css=c.el.style;
  css.transform='translate3d('+(x-90)+'px,'+(y-114)+'px,0) perspective(750px) scale('+s+') rotateZ('+rz+'deg) rotateY('+ry+'deg) rotateX('+rx+'deg)';
  css.zIndex=layer;
  css.opacity=alpha;
  const filter=blur>.08?'blur('+blur.toFixed(1)+'px)':'none';
  if(css.filter!==filter) css.filter=filter;
  c.pose=pose;
}
function layout(c){
  if(mode==='space')return drift(c);
  const at=mode==='picked'?picks.indexOf(c.i):c.i;
  if(at<0)return [width/2,mouth*.5,.01,0,0,0,0,0];
  const columns=mode==='picked'?picks.length:8;
  const rows=mode==='picked'?1:2;
  const step=Math.min(width*.91/columns,(mouth-height*.22)/(rows*1.3),scale*245);
  const s=step/206;
  const x=width*.5+(at%columns-(columns-1)/2)*step;
  const y=mouth*.52+(Math.floor(at/columns)-(rows-1)/2)*step*1.32;
  return [x,y,s,0,0,0,1,0];
}
function wake(){if(!frame)frame=requestAnimationFrame(render)}
function render(now){
  frame=0;
  const dt=Math.min(50,Math.max(0,now-previous));previous=now;
  // 当帧的时间戳可能略早于提交事件，首帧从 0 开始。
  const elapsed=Math.max(0,now-started);
  if(phase==='done')return;
  if(phase==='waking'){
    const sharp=ramp(CUT,REVEAL,elapsed);
    $('blink').style.opacity=1-ramp(CUT,CUT+130,elapsed);
    $('receipt').style.filter='blur('+14*(1-sharp)+'px)';
    $('receipt').style.transform='translate(-50%,-50%) scale('+(1.12-.12*sharp)+')';
    if(elapsed>=REVEAL){phase='done';clearTunnel()}else wake();
    return;
  }
  if(moving()){
    const reverse=phase==='returning';
    if(reducedTrip||reduced.matches){
      if(reverse){edit();return}
      field.style.opacity=dock.style.opacity=1-cap(elapsed/180);
      if(elapsed>=180){finish(false);return}
    }else{
      const ms=reverse?LAST-elapsed*1.61:elapsed;
      if(ms<0){edit();idea.focus({preventScroll:true});return}
      if(ms>=CUT){finish(true);return}
      const lens=projection(ms);
      drawTunnel(lens);
      for(const c of burst) {
        const pose=fly(c,lens);
        paint(c,pose,Math.round(pose[2]*100));
      }
    }
    wake();return;
  }
  const rest=reduced.matches||focusCard!==null||$('info').open||mode!=='space';
  if(!rest)tick+=dt;
  const ease=reduced.matches?1:1-Math.exp(-dt/95);
  view.x=mix(view.x,rest?0:pointer.x,ease);
  view.y=mix(view.y,rest?0:pointer.y,ease);
  const transition=layoutActive&&!reduced.matches?ramp(0,560,now-layoutStart):1;
  let animate=!rest||transition<1;
  for(const c of cards) {
    let pose=layout(c);
    const goal=active===c.i?1:0;
    c.hover=mix(c.hover,goal,ease);
    if(Math.abs(c.hover-goal)>.001) animate=true;
    else c.hover=goal;
    if(c.hover>0&&pose[6]){
      const k=mode==='space'?Math.min(Math.max(.95,scale*1.28),height/315):pose[2]*1.10;
      const cx=Math.min(width-108*k,Math.max(108*k,pose[0]));
      const cy=Math.min(mouth-150*k,Math.max(144*k,pose[1]));
      pose=lerpPose(pose,[cx,cy,k,0,0,0,1,0],c.hover);
    }
    if(transition<1)pose=lerpPose(c.last,pose,transition);
    paint(c,pose,c.hover>.05?240:Math.round(pose[2]*100));
  }
  if(transition===1)layoutActive=false;
  if(animate)wake();
}
function setView(next,animate=true){
  if(phase!=='idle')edit();
  activate(null);
  mode=next;
  field.classList.toggle('arranged',mode!=='space');
  $('empty').hidden=mode!=='picked'||picks.length>0;
  for(const el of rail.querySelectorAll('[data-view]'))el.setAttribute('aria-pressed',el.dataset.view===next);
  for(const c of cards){
    c.el.inert=mode==='picked'&&!picks.includes(c.i);
    c.last=c.pose||layout(c);
    if(!animate){const pose=layout(c);paint(c,pose,Math.round(pose[2]*100))}
  }
  layoutActive=animate;layoutStart=performance.now();
  wake();
}
$('expand').onclick=()=>{
  const open=rail.classList.toggle('expanded');
  $('expand').setAttribute('aria-expanded',open);
  $('expand').setAttribute('aria-label',open?'收起侧栏':'展开侧栏');
};
function collapse(){
  if(rail.classList.contains('expanded'))$('expand').click();
}
rail.querySelectorAll('[data-view]').forEach(el=>el.onclick=()=>{collapse();setView(el.dataset.view)});
$('compose').onclick=()=>{collapse();if(phase!=='idle')edit();idea.focus()};
$('browse').onclick=()=>{setView('space');$('space').focus()};
stage.addEventListener('pointerdown',collapse);
function notice(message){
  clearTimeout(noticeTimer);
  hint.textContent=message;
  noticeTimer=setTimeout(()=>{hint.textContent=instructions},3200);
}
function updatePicks(){
  $('picks').replaceChildren();
  cards.forEach(c=>c.el.setAttribute('aria-pressed',picks.includes(c.i)));
  const refs=upload?[...picks,-1]:picks;
  for(const i of refs){
    const chip=document.createElement('button');
    chip.className='mini';
    chip.setAttribute('aria-label','移除'+(i===-1?'图片':names[i]));
    chip.title=chip.getAttribute('aria-label');
    chip.innerHTML='<svg><use href="#close"/></svg>';
    if(i===-1){
      const img=new Image();img.src=upload;img.alt='';chip.prepend(img);
      chip.onclick=()=>{URL.revokeObjectURL(upload);upload='';updatePicks()};
    }else{chip.prepend(sprite(i));chip.onclick=()=>toggle(i)}
    $('picks').append(chip);
  }
  idea.placeholder=refs.length?'想怎么搭配？':'今天想怎么穿？';
}
function toggle(i){
  if(picks.includes(i))picks=picks.filter(id=>id!==i);
  else if(picks.length<3)picks.push(i);
  else {notice('最多选 3 件，点一下已选卡片就能取下');return}
  updatePicks();
  if(mode==='picked')setView('picked');
}
$('add').onclick=()=>$('photo').click();
$('photo').onchange=async e=>{
  const file=e.target.files[0];e.target.value='';
  if(!file)return;
  if(!['image/jpeg','image/webp','image/png'].includes(file.type)||file.size>10*1024*1024){
    notice('请选择 10 MB 以内的 JPG、PNG 或 WebP 图片');return;
  }
  const img=new Image();img.src=URL.createObjectURL(file);
  try{await img.decode()}catch{URL.revokeObjectURL(img.src);notice('图片无法打开，请换一张');return}
  if(upload)URL.revokeObjectURL(upload);
  upload=img.src;updatePicks();
};
reduced.onchange=wake;
function beginFlight(reverse){
  clearTimeout(noticeTimer);hint.textContent=instructions;
  phase=reverse?'returning':'collecting';started=performance.now();
  reducedTrip=reduced.matches;
  dock.style.opacity=reverse?0:1;
  document.body.className='transit';
  $('receipt').hidden=true;
  field.hidden=false;
  field.inert=dock.inert=rail.inert=true;
  $('empty').hidden=true;
  wake();
}
function collect(){
  if(phase!=='idle')return;
  if(!idea.value.trim()&&!picks.length&&!upload){idea.focus();notice('写下你的想法，或挑一张喜欢的卡片');return}
  collapse();activate(null);focusCard=null;
  if(mode==='picked'&&!picks.length)setView('space',false);
  // 远景先入盒，选中单品最后入盒。所有延迟只改变出发时间。
  if(layoutActive)edit();
  burst=cards.filter(c=>!c.el.inert);
  const priority=c=>c.pose[2]+(picks.includes(c.i)?4:0);
  burst.sort((a,b)=>priority(a)-priority(b));
  burst.forEach((c,i)=>{
    const rank=burst.length===1?1:i/(burst.length-1);
    c.start=c.pose;
    c.near=cap(c.start[2]/scale);
    c.delay=LAST-FLIGHT-(1-rank)**.94*Math.min(790,100*(burst.length-1));
    c.turn=c.start[0]>width/2?1:-1;
  });
  layoutActive=false;
  beginFlight(false);
}
function finish(awaken){
  phase=awaken?'waking':'done';document.body.className='done';
  field.hidden=true;field.style.opacity='';
  rail.inert=false;
  $('receipt').hidden=false;
  const front=picks.length?picks:[0,1,7];
  $('stack').replaceChildren();
  for(const i of front){
    const el=document.createElement('div');
    el.className='sample';el.append(sprite(i));$('stack').append(el);
  }
  $('summary').textContent=[idea.value.trim(),...picks.map(i=>names[i]),upload?'已添加图片':''].filter(Boolean).join(' · ');
  if(awaken){$('blink').style.opacity=1;wake()}else clearTunnel();
  $('reset').focus({preventScroll:true});
}
function edit(){
  phase='idle';layoutActive=false;document.body.className='';
  clearTunnel();
  field.hidden=field.inert=dock.inert=rail.inert=false;field.style.opacity='';
  $('receipt').hidden=true;
  $('empty').hidden=mode!=='picked'||picks.length>0;
  for(const c of cards){
    c.hover=0;
    const pose=layout(c);
    paint(c,pose,Math.round(pose[2]*100));
  }
  wake();
}
$('reset').onclick=()=>{
  if(reduced.matches){edit();idea.focus();return}
  clearTunnel();beginFlight(true);
};
$('repeat').onclick=()=>{edit();collect()};
$('box').onsubmit=e=>{e.preventDefault();collect()};
$('help').onclick=()=>{$('info').showModal();wake()};
$('info').onclose=wake;
addEventListener('keydown',e=>{
  if(e.key!=='Escape'||$('info').open)return;
  if(phase!=='idle'){edit();idea.focus()}
  else if(rail.classList.contains('expanded'))collapse();
  else if(mode!=='space')setView('space');
});
stage.addEventListener('pointermove',e=>{
  pointer.x=2*(e.clientX-stage.offsetLeft)/width-1;
  pointer.y=2*e.clientY/height-1;
});
let resizeFrame;
addEventListener('resize',()=>{cancelAnimationFrame(resizeFrame);resizeFrame=requestAnimationFrame(measure)});
measure();edit();
