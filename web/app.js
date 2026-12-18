const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[c]));
const icon = name => `<svg class="icon" aria-hidden="true"><use href="/icons.svg#${name}"/></svg>`;
const num = n => String(n).padStart(2, '0');
const characters = {Necrobinder:'亡灵契约师', Silent:'静默猎手', Defect:'故障机器人', Regent:'储君', Ironclad:'铁甲战士'};
const rooms = {monster:'普通战斗', elite:'精英', unknown:'未知', shop:'商店', treasure:'宝箱', rest_site:'休息处', boss:'首领', event:'事件', ancient:'古代事件'};
const glyph = type => icon(type === 'unknown' ? 'event' : type);
const roomTitle = s => [s.event || rooms[s.room], s.enemies].filter(Boolean).join(' · ');
const rarities = {Common:'普通', Uncommon:'罕见', Rare:'稀有'};
const types = {Attack:'攻击', Skill:'技能', Power:'能力', Curse:'诅咒', Status:'状态', Quest:'任务'};
const acts = {'ACT.HIVE':'虫巢','ACT.GLORY':'荣耀之城','ACT.UNDERDOCKS':'地下码头','ACT.OVERGROWTH':'密林'};
const sources = {single:'current_run.save',multi:'current_run_mp.save'};
const modeName = mode => mode==='multi'?'多人':'单人';
const state = {
  data:null, mode:null, directory:'', defaultDirectory:'', route:0, variant:0, pins:new Map(),
  custom:null, actions:{}, search:false, found:[], cardsOnly:false, strict:false, page:0, busy:false,
};
const route = () => state.data.routes[state.route];
const stepsOf = (r, v) => r.variants[v].map(i => state.data.steps[i]);
const steps = () => state.custom || stepsOf(route(), state.variant);
const allCards = s => s.pickups?.length ? s.groups.flat().concat(s.pickups.flatMap(allCards)) : s.groups.flat();
const choiceName = (s,k=s.choice) => s.choices[k] + (characters[k] ? `（${characters[k]}）` : '');
function variantName(r,v) {
  const seq=stepsOf(r,v);
  const name=seq.filter(s=>s.choice)
    .map(s => `${s.raw==='ancient'?'起点':s.row+'层'} ${s.event || '事件'} · ${choiceName(s)}`).join(' / ') || '默认';
  return seq.at(-1)?.incomplete ? '未完成 · '+name : name;
}
const option = (value, label, selected) => `<option value="${esc(value)}" ${selected?'selected':''}>${esc(label)}</option>`;
const check = val => val ? 'checked' : '';
const elButton = (id, glyph, label, disabled=false) =>
  `<button id="${id}" class="square" title="${label}" aria-label="${label}" ${disabled?'disabled':''}>${icon(glyph)}</button>`;

document.querySelectorAll('[data-icon]').forEach(e => e.outerHTML = icon(e.dataset.icon));
const currentPage = () => ['#routes','#search'].includes(location.hash) ? location.hash : '#home';
const actName = d => '第' + (['一','二','三','四'][d.actIndex] || d.actIndex+1) + '幕 · ' + (acts[d.act] || d.act);
const prefersStill = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
let alternateSummary;

function drawHome(message) {
  const d=state.data;
  clearInterval(alternateSummary);
  $('homePlayer').hidden=!d;
  $('enterRoutes').disabled=!d;
  $('enterSearch').disabled=!d?.routes.length;
  if (!d) {
    $('overview').innerHTML=`<div class="act">${modeName(state.mode)}存档</div><div class="summary waiting">${esc(message)}</div>`;
    $('syncStatus').textContent='每 3 秒检查一次 · 可在设置中更换存档目录';
    return;
  }
  $('playerPicker').innerHTML=d.players.map((p,i)=>option(i,
    (d.players.length>1?'P'+(i+1)+'  ':'')+characters[p.character],i===d.player)).join('');
  $('playerPicker').disabled=d.players.length===1;
  const count=d.routes.reduce((total,r)=>total+r.variants.length,0);
  const summary=count?`<strong>${d.routes.length}</strong> 条路线 <span>·</span> <strong>${count}</strong> 个分支`:'本幕已结束';
  $('overview').innerHTML=`<div class="act">${esc(actName(d))} <span>A${d.ascension}</span></div><div class="summary">${summary}</div>`;
  $('syncStatus').textContent='只读同步  ·  '+new Date(d.file.modified*1000).toLocaleString('zh-CN',{hour12:false})+' 保存';
  // Only surface the next reward when every available route and variant agrees.
  const heads=new Set(d.routes.flatMap(r=>r.variants.map(v=>d.steps[v[0]])));
  const first=[...heads][0];
  if (first && !first.estimated && !first.stop && first.groups.length===1 &&
      ['monster','elite','boss'].includes(first.room) && [...heads].every(s=>
        !s.estimated && !s.stop && s.room===first.room && JSON.stringify(s.groups)===JSON.stringify(first.groups))) {
    const titles=first.groups[0].map(c=>esc(c.title)+(c.upgraded?'+':'')).join(' · ');
    let cards=false;
    alternateSummary=setInterval(()=>{
      if (currentPage()!=='#home' || document.hidden || prefersStill()) return;
      cards=!cards;
      const line=$('overview').lastElementChild;
      line.classList.toggle('preview',cards);
      line.innerHTML=cards?`<strong>下一战</strong>　${titles}`:summary;
      line.animate([{opacity:0,filter:'blur(5px)',transform:'translateY(6px)'},{opacity:1,filter:'blur(0)',transform:'translateY(0)'}],{duration:440});
    },4600);
  }
}

function navigate() {
  const page=currentPage();
  document.body.classList.toggle('at-home',page==='#home');
  window.dispatchEvent(new Event('scenechange'));
  if (page==='#home') {
    if (state.data) drawHome();
  } else if (state.data) showPage(page==='#search');
  window.scrollTo(0,0);
}
function openPage(hash) {
  if (location.hash!==hash) location.hash=hash;
  else navigate();
}
window.addEventListener('hashchange',navigate);
$('enterRoutes').onclick=$('forecast').onclick=()=>openPage('#routes');
$('enterSearch').onclick=$('finder').onclick=()=>openPage('#search');
$('homeLink').onclick=$('backHome').onclick=()=>openPage('#home');
$('modePicker').onchange=e=>$(e.target.value).click();
$('playerPicker').onchange=e=>load(state.mode, Number(e.target.value));
$('preferences').onclick=()=>$('settings').click();
$('about').onclick=()=>$('help').click();
$('readAgain').onclick=()=>$('refresh').click();
let toastTimeout;
function toast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => $('toast').hidden=true, 5200);
}

async function postJson(url,params) {
  const res = await fetch(url, {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(params),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || '无法处理此存档。');
  return data;
}
const request = params => postJson('/api/predict',{...params,directory:state.directory});
const saveInfo = directory => postJson('/api/saves',{directory});

async function runTask(fn) {
  if (state.busy) return;
  state.busy = true;
  const timer = setTimeout(()=>$('loading').hidden=false, 180);
  try {
    await fn();
  } catch (err) {
    toast(err instanceof TypeError ? '无法连接本地服务，请检查启动窗口是否仍在运行。' : err.message);
    if (state.data) {drawHero();drawRoute();}
    else showWaiting(err.message);
  } finally {
    clearTimeout(timer);
    state.busy=false;
    $('loading').hidden=true;
  }
}

function showWaiting(message) {
  state.data = null;
  drawHome(message);
  document.querySelector('footer').hidden=true;
  $('hero').hidden = $('workspace').hidden = $('searchPage').hidden = true;
  $('notes').textContent='';
  $('empty').hidden=false;
  $('empty').innerHTML=`${icon('file')}<h2>${esc(message)}</h2>
    <p>正在监测 ${sources[state.mode]||'对局存档'}，游戏保存后会自动读取。</p>
    <p>只读同步 · 可在设置中更换存档目录</p>`;
}
function changeMode(mode) {
  state.mode=mode;
  $('modePicker').value=mode;
  for(const key of Object.keys(sources)) {
    $(key).classList.toggle('active',key===mode);
    $(key).setAttribute('aria-pressed',String(key===mode));
  }
}
function load(mode=state.mode, player=0, updated=false) {
  return runTask(async()=>{
    const prior=state.data, oldRoute=state.route, oldVariant=state.variant;
    changeMode(mode);
    if (mode!==prior?.mode || updated) showWaiting('正在读取'+modeName(mode)+'存档…');
    const data=await request({mode,player});
    data.mode=mode;
    const same=prior?.mode===mode && prior.file.version===data.file.version;
    Object.assign(state,{data,pins:same?state.pins:new Map(), page:0,found:[],
      route:same && data.routes[oldRoute]?oldRoute:0,variant:0,custom:null,actions:{}});
    if (same && data.player===prior.player && route()?.variants[oldVariant]) state.variant=oldVariant;
    drawHero();
    drawHome();
    showPage(currentPage()==='#search');
    $('list').scrollTop=0;
    if (updated && prior) toast('已读取游戏新存档，按最新位置重新推演。');
  });
}

async function syncInfo(info,changed=false) {
  state.defaultDirectory=info.defaultDirectory;
  if (!state.mode || changed) {
    let preferred=state.mode;
    if (!preferred) try {preferred=localStorage.getItem('spire-mode');} catch {}
    const recent=info.multi.version && (!info.single.version || info.multi.modified>info.single.modified)?'multi':'single';
    changeMode(Object.hasOwn(sources,preferred) && (!changed || info[preferred].version)?preferred:recent);
  }
  for (const key of Object.keys(sources)) {
    $(key).title=info[key].version?'读取 '+sources[key]:'未找到 '+sources[key];
    $(key).classList.toggle('absent',!info[key].version);
  }
  const meta=info[state.mode];
  if (!info.available) showWaiting('请在设置中粘贴存档文件夹路径');
  else if (!meta.version) showWaiting(meta.error || '未检测到'+modeName(state.mode)+'进行中的存档');
  else if (state.data?.file.version!==meta.version)
    await load(state.mode,state.data?.player||0,true);
}

let polling=false;
async function watchSaves() {
  if (polling || state.busy) return;
  polling=true;
  const directory=state.directory;
  try {
    const info=await saveInfo(directory);
    if (!state.busy && directory===state.directory) await syncInfo(info);
  } catch (err) {
    if (directory===state.directory && !state.busy)
      showWaiting(err instanceof TypeError?'本地服务未连接，请检查启动窗口。':err.message);
  } finally {polling=false;}
}
function drawHero() {
  $('hero').hidden=false;
  document.querySelector('footer').hidden=false;
  const d=state.data, p=d.players[d.player];
  $('context').innerHTML=`<div class="filename">
    <span class="tag">只读同步</span>
    <span title="游戏保存时间">${sources[state.mode]} · ${new Date(d.file.modified*1000).toLocaleString('zh-CN',{hour12:false})}</span></div>
    <h1>${esc(actName(d))} <span class="asc">A${d.ascension}</span></h1>
    <div class="seed">${icon('seed')}${esc(d.seed)}<b>·</b>${d.current?.[1]?'本幕第 '+d.current[1]+' 层':'本幕起点'}${d.pending?'（含当前层）':''}</div>`;
  $('profile').innerHTML=`<div class="player">
    <span class="gem">${icon('star')}</span><select id="player" aria-label="切换玩家" ${d.players.length===1?'disabled':''}>
    ${d.players.map((p,i)=>option(i,(d.players.length>1?'P'+(i+1)+'  ':'') + characters[p.character],i===d.player)).join('')}</select>
    ${d.players.length>1?icon('down'):''}</div>
    <div class="stats">${[['heart',p.hp+'/'+p.maxHp,'生命'],['coin',p.gold,'金币'],['cards',p.deck,'牌组'],['relic',p.relics,'遗物']].map(([k,v,t])=>`<span class="${k}" title="${t}">${icon(k)}${v}</span>`).join('')}</div>`;
  $('player').onchange=e=>load(state.mode, Number(e.target.value));
  let notes=[...d.notes];
  if (d.routes.some(r=>r.limited)) notes.push('部分事件组合已达到自动枚举上限，可在对应房间手动切换其他选项。');
  $('notes').innerHTML=notes.map(t=>`<p>${icon('info')}${esc(t)}</p>`).join('');
}

function showPage(search) {
  if (!state.data) return;
  const available = !!state.data.routes.length;
  search = search && available;
  state.search = search;
  $('workspace').hidden=false;
  $('finder').disabled=!available;
  $('empty').hidden=true;
  $('options').hidden=!available;
  $('timeline').hidden=search;
  $('searchPage').hidden=!search || !available;
  $('forecast').classList.toggle('active',!search);
  $('finder').classList.toggle('active',search);
  if (!available) {
    drawMap();
    $('routeBar').innerHTML='<h2>本幕已结束</h2>';
    $('options').replaceChildren();
    $('list').innerHTML='<div class="notice">本幕没有后续房间。游戏在下一幕保存后会自动读取。</div>';
  } else if (search) {
    state.found=[];
    drawSearch();
    $('query').focus();
  } else drawRoute();
}

function filteredRoutes() {
  return state.data.routes.filter(r=>Array.from(state.pins).every(
    ([row,col])=>r.path.some(([x,y])=>x===col && y===row)));
}

function selectRoute(index,variant=0) {
  if (state.busy) return;
  Object.assign(state,{route:index,variant,custom:null,actions:{},found:[]});
  drawRoute();
  $('list').scrollTop=0;
}

function pin(row,col) {
  if (state.busy || state.search || !state.data || row <= (state.data.current?.[1] ?? 0)) return;
  if (!state.data.routes.some(r=>r.path.some(([x,y])=>x===col && y===row))) return;
  if (state.pins.get(row)===col) state.pins.delete(row);
  else state.pins.set(row,col);
  let paths=filteredRoutes();
  if (!paths.length) {
    state.pins = new Map([[row,col]]);
    paths=filteredRoutes();
    toast('新选点与原路线不相通，已按新选点筛选。');
  }
  if (!paths.includes(route())) selectRoute(paths[0].index);
  else drawRoute();
}

function drawMap(preview) {
  const data=state.data, paths=state.search?data.routes:filteredRoutes();
  const activeRoute=state.search?preview?.r:route();
  const seq=state.search?preview?.seq:activeRoute && steps();
  const activeSteps=new Map((seq || []).map(s=>[s.row,s]));
  const found=state.search?(preview?.found || []):state.found;
  const matches=new Map();
  for (const [s,c] of found) {
    if (!state.search && state.strict && s.estimated) continue;
    if (!matches.has(s.row)) matches.set(s.row,new Set());
    matches.get(s.row).add(c.title+(c.upgraded?'+':''));
  }
  const {nodes:points,edges,trail}=data.map;
  const key=([x,y])=>x+'-'+y;
  const link=(a,b)=>key(a)+'/'+key(b);
  const current=data.current || points.find(([,y])=>y===0);
  const visited=new Map(trail.map(t=>[key(t.coord),t]));
  const walked=new Set();
  const reachable=new Set(data.routes.flatMap(r=>r.path.map(key)));
  const selected=new Set(activeRoute?.path.filter(([,row])=>activeSteps.has(row)).map(key));
  if (current) {
    reachable.add(key(current));
    if (activeRoute) selected.add(key(current));
  }
  const pinActive=!state.search && state.pins.size>0;
  const valid=new Set(paths.flatMap(r=>r.path.map(key)));
  const rows=[...new Set(points.map(n=>n[1]))].sort((a,b)=>a-b);
  const last=rows.at(-1), first=rows[0];
  const minX=Math.min(...points.map(n=>n[0])), maxX=Math.max(...points.map(n=>n[0]));
  const W=410, gap=43, pad=29;
  const H=Math.max(220,(last-first)*gap+pad*2);
  const xy=([x,y])=>[W/2+8+(x-(minX+maxX)/2)*Math.min(54,306/(maxX-minX||1)),
      H/2+((last+first)/2-y)*gap];
  const connections=new Map(edges.map(([a,b])=>[link(a,b),[a,b]]));
  // A saved traversal can skip a normal map link, e.g. after a relic effect.
  trail.slice(1).forEach((t,i)=>{
    const a=trail[i].coord, b=t.coord;
    walked.add(link(a,b));
    connections.set(link(a,b),[a,b]);
  });
  const lines=[...connections].map(([k,[a,b]])=>{
    const [x,y]=xy(a), [u,v]=xy(b);
    let style='';
    if (walked.has(k)) style='walked';
    else if (selected.has(key(a)) && selected.has(key(b))) style='lit';
    else if (!reachable.has(key(a)) || !reachable.has(key(b))) style='muted';
    return [style==='lit'||style==='walked',`<path d="M${x} ${y} L${u} ${v}" class="edge ${style}"/>`];
  }).sort(([a],[b])=>a-b).map(([,line])=>line).join('');
  const labels=rows.map(row=>{
    const y=xy([0,row])[1], hit=matches.has(row);
    return `${hit?`<rect class="hit-band" x="2" y="${y-19}" width="${W-4}" height="38" rx="12"/>
      <rect class="hit-number" x="3" y="${y-12}" width="28" height="24" rx="8"/>`:''}
      <text x="17" y="${y+4}" class="floor ${hit?'match':''}">${row===0?'起':num(row)}</text>`;
  }).join('');
  const marks=points.map(n=>{
    const [col,row,type]=n, [x,y]=xy(n), id=key(n), chosen=selected.has(id);
    const past=visited.get(id), here=current && id===key(current);
    const locked=here || past || row<=(current?.[1]??0) || !reachable.has(id);
    const pinned=!locked && pinActive && state.pins.get(row)===col;
    const r=type==='boss'?19:14;
    const step=chosen?activeSteps.get(row):null;
    const hit=step && matches.get(row);
    const status=here?'当前位置 · 已锁定':past?'已走过 · 已锁定':locked?'不可到达':'';
    const room=step || past;
    const text=[status,row?`第 ${row} 层`:'本幕起点',`第 ${col+1} 列`,
      room?.room ? roomTitle(room) : rooms[type],hit?'匹配 '+[...hit].join('、'):''].filter(Boolean).join(' · ');
    let style='';
    if (here || past) style=here?'visited current':'visited';
    else if (locked || (pinActive && !valid.has(id))) style='muted';
    else if (chosen) style='chosen';
    return `<g transform="translate(${x} ${y})" class="node room-${type} ${style} ${pinned?'pinned':''} ${hit?'match':''}"
      ${locked || state.search?'':`role="button" tabindex="0" data-row="${row}" data-col="${col}" aria-pressed="${pinned}"`} aria-label="${esc(text)}"><title>${esc(text)}</title>
      <circle class="halo" r="${r+4}"/><circle class="base" r="${r}"/>
      <use href="/icons.svg#${type==='ancient'?'star':type==='unknown'?'event':type}" x="${-r*.68}" y="${-r*.68}" width="${r*1.36}" height="${r*1.36}"/>
      ${pinned?'<circle class="badge" cx="11" cy="-11" r="4"/>':''}</g>`;
  }).join('');
  $('map').innerHTML=`<svg viewBox="0 0 ${W} ${H}" aria-label="${state.search?'搜索路线预览':'点击地图节点筛选经过该处的路线'}">${labels+lines+marks}</svg>`;
  $('routeCount').textContent=state.search?(preview?'预览路线 '+num(preview.r.index+1):'暂无匹配'):
    `${pinActive?paths.length+' / ':''}${data.routes.length} 条路线`;
  $('resetPins').hidden=!pinActive;
  const hint=!data.routes.length?'本幕已结束':state.search?'悬停预览路线':'点击后续节点筛选路线';
  $('legend').innerHTML=['monster','elite','unknown','shop','treasure','rest_site','boss']
    .map(t=>`<span class="room-${t}">${glyph(t)}${t==='monster'?'战斗':rooms[t]}</span>`).join('')+
    `<p><b class="trail-key">蓝青色已锁定</b> · 双环为当前位置 · ${matches.size?'<b class="hit-key">白色为匹配</b> · ':''}${!state.search && found.length?'<button class="link" id="clearHits">清除高亮</button>':hint}</p>`;
  if ($('clearHits')) $('clearHits').onclick=()=>{state.found=[];drawRoute();};
}

function drawRoute() {
  if (!state.data?.routes.length) return;
  const top=$('list').scrollTop;
  drawMap();
  const r=route(), paths=filteredRoutes(), pos=paths.indexOf(r), seq=steps();
  const count=seq.reduce((n,s)=>n+allCards(s).length,0);
  const alert=seq.at(-1)?.incomplete ? seq.at(-1) : seq.find(s=>s.estimated || s.stop);
  const boundary=alert?.incomplete ? `${num(alert.row)}F 未完成` :
    alert && `${alert.row} 层起${alert.stop?'中断':'推测'}`;
  $('routeBar').innerHTML=`<div class="chooser">
   ${elButton('prev','left','上一条路线',pos===0)}
   <div class="dropdown"><select id="pathSelect" aria-label="选择路线">
   ${paths.map(p=>option(p.index,'路线 '+num(p.index+1),p===r)).join('')}</select>${icon('down')}</div>
   ${elButton('next','right','下一条路线',pos===paths.length-1)}</div>
   <span class="counts">${seq.length<r.path.length?seq.length+'/':''}${r.path.length} 层 <b>·</b> ${count} 张牌</span>
   ${alert?`<button id="uncertain" class="estimate" title="跳转至推演边界">${icon('info')}${boundary}</button>`:''}
   ${elButton('export','download','导出当前路线牌表')}`;
  $('options').innerHTML=`<div class="variant">
    ${state.custom?`<button class="link" id="clearActions">${icon('reset')}还原试算</button>`:
     `<span>事件分支</span><div class="dropdown"><select id="variant" aria-label="事件分支" title="${esc(variantName(r,state.variant))}">
       ${r.variants.map((_,v)=>option(v,variantName(r,v),v===state.variant)).join('')}</select>${icon('down')}</div>`}
   </div><label><input type="checkbox" id="cardsOnly" ${check(state.cardsOnly)}>只看有牌</label>
   <label><input type="checkbox" id="strict" ${check(state.strict)}>隐藏推测</label>`;
  $('prev').onclick=()=>selectRoute(paths[pos-1].index);
  $('next').onclick=()=>selectRoute(paths[pos+1].index);
  $('pathSelect').onchange=e=>selectRoute(Number(e.target.value));
  if ($('variant')) $('variant').onchange=e=>selectRoute(state.route,Number(e.target.value));
  if ($('clearActions')) $('clearActions').onclick=()=>selectRoute(state.route,state.variant);
  if (alert) $('uncertain').onclick=()=>jumpTo(alert.row);
  $('export').onclick=exportRoute;
  for (const k of ['cardsOnly','strict']) $(k).onchange=e=>{state[k]=e.target.checked; drawList();drawMap();};
  drawList();
  $('list').scrollTop=top;
}

function jumpTo(row) {
  state.strict=state.cardsOnly=false;
  drawRoute();
  const target=$('floor-'+row);
  if (target) {
    $('list').scrollTop=target.offsetTop;
    if (window.innerWidth<=840) target.scrollIntoView({block:'center'});
    target.classList.add('focus');
  }
}

function cardTile(c,gi,i) {
  const kind=types[c.type]?c.type:'cards';
  const label=c.title+(c.upgraded?'+':'');
  const hint=(c.fixed?'自动加入牌组':c.buy?'试算购买':c.picked?'取消选牌':'试算选牌')+' · '+label+' · '+c.id+
    (c.enchantment?' · '+c.enchantment.join(' × '):'');
  return `<button class="tile ${c.rarity} ${c.picked?'picked':''} ${state.found.some(([,card])=>card===c)?'match':''}" title="${esc(hint)}"
    ${c.fixed?'disabled':c.buy?`data-buy="${c.buy}"`:`data-card="${gi}/${i}" aria-pressed="${!!c.picked}"`}>
    <span class="sigil">${icon(['Attack','Skill','Power'].includes(kind)?kind:'cards')}</span>
    <span class="card-info"><strong class="${c.upgraded?'plus':''}">${esc(label)}</strong>
      <small>${rarities[c.rarity]||'特殊'} · ${types[c.type]||'其他'}${c.enchantment?' · 附魔':''}</small></span>
    ${c.price!=null?`<span class="cost">${c.sale?'特价 ':''}${c.price}${icon('coin')}</span>`:''}
    ${c.picked?icon('check'):''}</button>`;
}
function itemTag(item,kind,index,claimable=false) {
  const content=`${icon(kind)}${esc(item.title)}${item.price!=null?`<em>${item.price} 金</em>`:''}${item.picked?icon('check'):''}`;
  if (!item.buy && kind==='potion' && !claimable) return `<span class="loot potion">${content}</span>`;
  return `<button class="loot ${kind} ${item.picked?'picked':''}" ${item.buy?`data-buy="${item.buy}"`:`data-${kind}="${index}"`}
    title="${item.buy?'试算购买':item.picked?'取消领取':'试算领取'}">${content}</button>`;
}
function targetControls(selection) {
  const {title,slot,options,picked,limit,optional}=selection;
  const names=options.filter(o=>picked.includes(o.id)).map(o=>esc(o.title)).join('、');
  return `<details class="targets"><summary>${esc(title)} · ${names || '未选择'}（${picked.length}/${limit}）</summary>
    <div class="choices">${options.map(o=>`<button data-target="${esc(slot)}" data-index="${o.id}"
      aria-pressed="${picked.includes(o.id)}" class="${picked.includes(o.id)?'active':''}">${o.id+1} · ${esc(o.title)}</button>`).join('')}</div>
    <p class="note">${optional?'可再次点击取消选择。':'选满后点击另一张牌，会替换最早选中的牌。'}</p></details>`;
}
function groupCaption(s,g,j) {
  if (s.room==='shop') return j?'无色牌':'角色牌';
  if (g[0]?.fixed) return '自动加入牌组';
  if (s.bundle!=null) return `第 ${j+1} 组 · 点击任意牌选择整组`;
  if (s.pickLimit>1) return '可多选';
  if (s.pickCounts?.[j]) return `第 ${j+1} 组 · 选择 ${s.pickCounts[j]} 张`;
  if (s.choice==='GLASS_EYE'||s.id==='RELIC.GLASS_EYE') return `第 ${j+1} 组 · ${rarities[g[0]?.rarity]||'可选牌'}`;
  if (s.id==='RELIC.ORRERY') return `第 ${j+1} 组 · 可选一张`;
  return '';
}
function rewardHtml(s) {
  const loot=s.relics.map((o,i)=>itemTag(o,'relic',i)).join('')+
    s.potions.map((o,i)=>itemTag(o,'potion',i,s.room==='pickup')).join('')+
    (s.removal?`<span class="small">删牌 ${s.removal} 金</span>`:'');
  const details=[...(s.added||[]),...(s.obtained||[])];
  const groups=s.groups.map((g,j)=>{
    const caption=groupCaption(s,g,j);
    return g.length?`${caption?`<p class="caption">${caption}</p>`:''}<div class="card-row">${g.map((c,i)=>cardTile(c,j,i)).join('')}</div>`:'';
  }).join('');
  return `${s.note?`<p class="note">${esc(s.note)}</p>`:''}
    ${(s.selections||[]).map(targetControls).join('')}
    ${details.length?`<p class="note">获得 ${details.map(esc).join('、')}</p>`:''}
    ${groups}${loot?`<div class="loot-row">${loot}</div>`:''}
    ${(s.pickups||[]).map(p=>`<section class="pickup" data-pickup="${esc(p.key)}">
      <div class="floor-head">${icon('relic')}<strong>${esc(p.title)}</strong>
      <span class="rng">RNG ${p.start} → ${p.end}</span></div>
      ${p.warning?`<p class="warning">${esc(p.warning)}</p>`:''}${rewardHtml(p)}</section>`).join('')}`;
}
function goldInfo(s) {
  const [low,high]=s.goldBounds;
  return `金币 ${low===high?low:low+'–'+high} · 比例 ${+(100*s.goldProportion).toFixed(2)}%${s.savedCombat?' · 存档结算':''}`;
}
function encounterHtml(s) {
  if (!s.goldBounds) return '';
  const id=esc(s.encounterId||'未知遭遇');
  if (s.savedCombat || s.room!=='monster') return `<p class="note" title="${id}">${goldInfo(s)}</p>`;
  const e=s.escape;
  const inputs=s.encounterId==='ENCOUNTER.GREMLIN_MERC_NORMAL'
    ? `<label>胖地精<select data-gremlin>
       <option value="full">未逃跑</option>
       <option value="half" ${e?.fatGremlinEscaped&&!e.goldStolen?'selected':''}>逃跑，未偷金</option>
       <option value="none" ${e?.fatGremlinEscaped&&e.goldStolen?'selected':''}>逃跑，已偷金</option>
       </select></label>`
    : `<label>敌人总数（含增援）<input type="number" min="1" max="2147483647" required data-spawned value="${esc(e?.spawned)}"></label>
       <label>逃跑数<input type="number" min="0" required data-escaped value="${esc(e?.escaped??0)}"></label>`;
  return `<details class="targets encounter"><summary>${goldInfo(s)} · ${e?'已试算逃跑':'试算逃跑'}</summary>
    <div class="choices">${inputs}<button data-escape>应用</button>
    ${e?'<button data-clear-escape>恢复全额</button>':''}</div></details>`;
}
function floorHtml(s) {
  const shop=s.room==='shop';
  const title=s.event||rooms[s.room];
  return `<article id="floor-${s.row}" data-step="${s.row}">
    <div class="floor-head"><span class="level">${s.raw==='ancient'?'起点':num(s.row)+'F'}</span>
    <span class="room-${s.room}">${glyph(s.room)}</span><h3>${esc(title)}</h3>
    ${s.enemies?`<span class="enemy-names" title="${esc(s.encounterId)}">${esc(s.enemies)}</span>`:''}
    ${s.raw==='unknown'?'<span class="fromUnknown">问号房</span>':''}
    ${s.incomplete?'<span class="tag approx">未完成</span>':''}
    ${s.estimated?'<span class="tag approx">推测</span>':''}
    ${s.goldDelta?`<span class="gold">${icon('coin')}${s.goldDelta>0?'+':''}${s.goldDelta}</span>`:''}
    <span class="rng" title="本局第 ${s.floor} 层 · 第 ${s.col+1} 列 · 商店随机计数 ${s.shopStart} → ${s.shopEnd??'—'}">RNG ${s.start} → ${s.end??'—'}</span></div>
    ${s.choice?`<div class="choices">${Object.keys(s.choices).map(k=>`<button data-choice="${esc(k)}"
      class="${s.choice===k?'active':''}">${esc(choiceName(s,k))}</button>`).join('')}</div>`:''}
    ${s.stop?`<p class="warning error">${esc(s.stop)}</p>`:''}
    ${s.warning?`<div class="warning">${esc(s.warning)}
      <label>校正次数 <input type="number" value="${s.offset}" min="0" max="256" data-offset aria-label="额外奖励随机抽取次数"></label></div>`:''}
    ${encounterHtml(s)}
    ${rewardHtml(s)}
    ${shop?`<div class="wallet">剩余 ${s.gold} 金币${s.bought?.length?` · 已购 ${s.bought.map(esc).join('、')} <button class="link" data-undo>撤销上次购买</button>`:''}</div>`:''}
  </article>`;
}
function drawList() {
  let html='';
  for (const s of steps()) {
    if (state.strict && s.estimated) {
      html+=`<div class="notice">第 ${s.row} 层起依赖未覆盖的规则，已隐藏后续推测。</div>`;
      break;
    }
    if (!state.cardsOnly || allCards(s).length || s.stop || s.runEnded) html+=floorHtml(s);
  }
  $('list').innerHTML=html||'<div class="notice">没有符合当前筛选条件的卡牌。</div>';
}

function replay(row,edit,resetEvents=false) {
  const actions=structuredClone(state.actions);
  const seq=steps();
  // Do not silently apply a prior pick by slot to a different downstream offer.
  let reset=false;
  for (const k in actions) if (+k>row) {
    if (Object.keys(actions[k]).some(t=>t!=='choice')) reset=true;
    delete actions[k];
  }
  for (const s of seq) if (s.choice) {
    if (resetEvents && s.row>row) reset=true;
    else (actions[s.row]??={}).choice=s.choice;
  }
  edit(actions[row]??={},seq.find(s=>s.row===row));
  runTask(async()=>{
    const result=await request({mode:state.mode,version:state.data.file.version,player:state.data.player,
      route:state.route,actions});
    state.actions=actions;
    state.found=[];
    state.custom=result.routes[0].variants[0].map(i=>result.steps[i]);
    drawRoute();
    if (reset) toast(resetEvents?'金币和奖励可能变化，已重置后续选择。':'前面的选择有变化，已重置后续取牌、购物和校正。');
  });
}

$('list').onclick=e=>{
  const button=e.target.closest('button');
  if (!button || state.busy) return;
  const row=+button.closest('article').dataset.step, data=button.dataset;
  if ('escape' in data || 'clearEscape' in data) {
    let scenario;
    if ('escape' in data) {
      const panel=button.closest('.encounter'), gremlin=panel.querySelector('[data-gremlin]');
      if (gremlin) scenario={fatGremlinEscaped:gremlin.value!=='full',goldStolen:gremlin.value==='none'};
      else {
        const total=panel.querySelector('[data-spawned]'), gone=panel.querySelector('[data-escaped]');
        if (!total.checkValidity() || !gone.checkValidity() || gone.valueAsNumber>total.valueAsNumber) {
          toast('请填写敌人总数和逃跑数，逃跑数不能超过总数。');
          return;
        }
        scenario={spawned:total.valueAsNumber,escaped:gone.valueAsNumber};
      }
    }
    replay(row,a=>{
      for (const key of Object.keys(a)) delete a[key];
      if (scenario) a.escape=scenario;
    },true);
    return;
  }
  const path=[];
  for (let node=button.closest('[data-pickup]');node;node=node.parentElement.closest('[data-pickup]')) {
    path.unshift(node.dataset.pickup);
  }
  replay(row,(a,s)=>{
    for (const key of path) {
      s=s.pickups.find(p=>p.key===key);
      a.pickups??={};
      a=a.pickups[key]??={};
    }
    if (data.choice) {
      for (const key of Object.keys(a)) delete a[key];
      a.choice=data.choice;
    } else if (data.target) {
      const t=s.selections.find(t=>t.slot===data.target);
      const i=Number(data.index);
      a[t.slot]=togglePick(t.picked,i,t.optional?0:t.limit,t.limit);
    } else if (data.card) {
      const [g,i]=data.card.split('/').map(Number);
      a.picks??={};
      if (s.bundle!=null) a.bundle=g;
      else {
        const min=s.choice==='GORGE'?2:s.pickCounts?.[g]??Number(s.requiredPick||0);
        const picked=a.picks[g]??s.groups[g].flatMap((c,k)=>c.picked?[k]:[]);
        a.picks[g]=togglePick(picked,i,min,s.pickLimit||min||1);
      }
    } else if (data.potion!=null) {
      a.potions=togglePick(a.potions||[],+data.potion,0,s.potions.length);
    } else if (data.relic!=null) {
      const i=+data.relic, ids=a.relics||[];
      a.relics=ids.includes(i)?ids.filter(n=>n!==i):s.room==='treasure'?[i]:[...ids,i];
      if (ids.includes(i) || s.room==='treasure') delete a.pickups;
    } else if (data.buy) (a.buys??=[]).push(data.buy);
    else if ('undo' in data) {
      const last=a.buys.length-1;
      for (const p of s.pickups||[]) if (p.purchase===last && a.pickups) delete a.pickups[p.key];
      a.buys.pop();
    }
  });
};
function togglePick(picked,index,min,max) {
  if (picked.includes(index)) return picked.length>min?picked.filter(i=>i!==index):picked;
  return [...picked,index].slice(-max);
}
$('list').onchange=e=>{
  if (e.target.matches('[data-offset]')) {
    const row=+e.target.closest('article').dataset.step;
    if (!e.target.checkValidity()) {toast('校正次数必须是 0 到 256 的整数。');drawList();return;}
    replay(row,a=>a.offset=Number(e.target.value));
  }
};

let pageHits=[];
function previewHit(btn) {
  if (btn?.classList.contains('preview')) return;
  $('results').querySelector('.preview')?.classList.remove('preview');
  btn?.classList.add('preview');
  drawMap(btn ? pageHits[btn.dataset.hit] : null);
}
function drawSearch() {
  const q=$('query').value.trim().toLowerCase(), source=$('source').value, rarity=$('rarity').value;
  const filtered=q || source || rarity || $('upgraded').checked || $('certain').checked;
  const hits=[];
  for (const r of state.data.routes) {
    r.variants.forEach((_,v)=>{
      const seq=stepsOf(r,v), cards=[];
      for (const s of seq) {
        if ($('certain').checked && s.estimated) continue;
        const where=['monster','elite','boss'].includes(s.room)?'fight':s.room;
        if (source && source!==where) continue;
        for (const c of allCards(s)) {
          if (rarity && c.rarity!==rarity || $('upgraded').checked && !c.upgraded) continue;
          if (!q || (c.title+(c.upgraded?'+':'')+' '+c.id).toLowerCase().includes(q)) cards.push([s,c]);
        }
      }
      if (cards.length) hits.push({r,v,cards,seq,found:filtered?cards:[]});
    });
  }
  hits.sort((a,b)=>a.cards[0][0].row-b.cards[0][0].row || b.cards.length-a.cards.length);
  const pages=Math.ceil(hits.length/10);
  state.page=Math.max(0,Math.min(state.page,pages-1));
  $('matches').textContent=`${new Set(hits.map(o=>o.r)).size} 条路线 · ${hits.length} 个分支 · 按最早出现层排序，仅搜索默认推演结果`;
  pageHits=hits.slice(state.page*10,state.page*10+10);
  $('results').innerHTML=pageHits.map(({r,v,cards,seq,found},index)=>{
    const s=cards[0][0], name=esc(variantName(r,v));
    const matchSteps=new Set(found.map(([step])=>step));
    return `<button class="result" data-hit="${index}">
     <span class="result-id"><strong>路线 ${num(r.index+1)}</strong><small title="${name}">${name}</small></span>
     <span class="mini">${seq.map(a=>`<span title="${a.row} 层 ${esc(roomTitle(a))}" class="room-${a.room} ${matchSteps.has(a)?'match':''}">${glyph(a.room)}</span>`).join('')}</span>
     <span class="result-cards"><strong title="${esc(roomTitle(s))}">${s.raw==='ancient'?'起点':num(s.row)+'F'} · ${esc(roomTitle(s))}${s.estimated?'（推测）':''}</strong><small>${cards.slice(0,4).map(([,c])=>esc(c.title)+(c.upgraded?'+':'')).join('、')}${cards.length>4?'…':''}</small></span>
     <span class="hitCount">${cards.length} 张</span>${icon('right')}</button>`;
  }).join('')||'<div class="notice">未找到匹配的卡牌，试试其他牌名或减少筛选条件。</div>';
  $('results').scrollTop=0;
  previewHit($('results').querySelector('.result'));
  $('pagination').innerHTML=pages?`${elButton('lastPage','left','上一页',state.page===0)}${state.page+1} / ${pages}${elButton('more','right','下一页',state.page===pages-1)}`:'';
  if (pages) {
    $('lastPage').onclick=()=>{state.page--; drawSearch();};
    $('more').onclick=()=>{state.page++; drawSearch();};
  }
}
for (const event of ['pointerover','focusin']) $('results').addEventListener(event,e=>{
  const btn=e.target.closest('[data-hit]');
  if (btn && state.search) previewHit(btn);
});
$('results').onclick=e=>{
  const btn=e.target.closest('[data-hit]');
  if (!btn || state.busy) return;
  const {r,v,cards,found}=pageHits[btn.dataset.hit];
  state.pins.clear();
  Object.assign(state, {route:r.index,variant:v,custom:null,actions:{},found});
  history.replaceState(null,'','#routes');
  showPage(false);
  jumpTo(cards[0][0].row);
};
for (const id of ['query','source','rarity','upgraded','certain']) $(id).oninput=()=>{
  state.page=0;
  drawSearch();
};
function exportRoute() {
  const d=state.data, seq=steps(), last=seq.at(-1);
  let lines=[`尖塔观星台 · ${modeName(state.mode)}存档 · ${d.seed} · 第 ${d.actIndex+1} 幕 · A${d.ascension} · P${d.player+1} ${characters[d.players[d.player].character]} · 路线 ${state.route+1}`,
    '基于存档状态模拟，默认只领金币。未模拟战斗过程、队友选择及部分事件效果。',...d.notes];
  if (last?.incomplete) lines.push(`${num(last.row)}F 事件战斗未完成，已停止该分支。`);
  function writeRewards(s) {
    const name=o=>o.title+(o.upgraded?'+':'')+(o.price!=null?' ('+o.price+'金)':'')+(o.picked?' ✓':'');
    for (const t of s.selections||[]) lines.push(t.title+' · '+t.options.filter(o=>t.picked.includes(o.id)).map(o=>o.title).join('、'));
    for (const [j,group] of s.groups.entries()) {
      const caption=groupCaption(s,group,j);
      lines.push((caption?caption+' · ':'')+group.map(name).join(' / '));
    }
    if (s.obtained?.length) lines.push('获得遗物 '+s.obtained.join('、'));
    if (s.relics.length || s.potions.length) lines.push([...s.relics,...s.potions].map(name).join(' / '));
    if (s.bought?.length) lines.push('已购 '+s.bought.join('、'));
    lines.push(...[s.note,s.warning,s.stop].filter(Boolean));
    for (const p of s.pickups||[]) {
      lines.push(`遗物 · ${p.title} · RNG ${p.start} → ${p.end}`);
      writeRewards(p);
    }
  }
  for (const s of seq) {
    if (state.strict && s.estimated) {lines.push('已隐藏后续推测。');break;}
    lines.push('',`${s.raw==='ancient'?'起点':s.row+'层'} 第${s.col+1}列 · ${roomTitle(s)}${s.choice?' / '+choiceName(s):''}${s.estimated?' [推测]':''} · RNG ${s.start} → ${s.end??'—'}`);
    if (s.goldBounds) lines.push(`${s.encounterId||'未知遭遇'} · ${goldInfo(s)} · 余额 ${s.gold} 金`);
    writeRewards(s);
  }
  const a=document.createElement('a');
  a.download=`第${d.actIndex+1}幕-路线${num(state.route+1)}.txt`;
  a.href=URL.createObjectURL(new Blob(['\uFEFF'+lines.join('\r\n')],{type:'text/plain;charset=utf-8'}));
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}

function modal(title,html) {
  $('modalTitle').textContent=title;
  $('body').innerHTML=html;
  $('modal').showModal();
}
$('close').onclick=()=>$('modal').close();
$('modal').onclick=e=>{if(e.target===$('modal')) $('modal').close();};
$('settings').onclick=()=>{
  modal('设置',`<h3>背景主题</h3>
    <div class="themes"><button data-theme="sky">天蓝流光</button><button data-theme="night">深海夜色</button></div>
    <form id="directoryForm">
      <div class="folder-heading"><label for="saveDirectory">存档位置</label>
        <button class="link" type="button" id="resetDirectory">恢复默认</button></div>
      <textarea id="saveDirectory" rows="2" autocomplete="off" spellcheck="false" maxlength="4096"
        aria-describedby="folderHint folderError" placeholder="粘贴 saves 文件夹的完整路径"></textarea>
      <p id="folderHint">使用其他账号或 profile 时，请粘贴对应的 saves 文件夹路径。也可以直接粘贴单人或多人存档的完整路径。</p>
      <p id="folderError" role="alert" hidden></p>
      <div class="settings-actions"><span>仅读取本地存档</span><button class="primary" id="apply" type="submit">完成</button></div>
    </form>`);
  const root=document.documentElement;
  const themes=document.querySelectorAll('[data-theme]');
  const highlight=()=>themes.forEach(btn=>btn.setAttribute('aria-pressed',String(btn.dataset.theme===(root.dataset.palette||'sky'))));
  highlight();
  for (const btn of themes) btn.onclick=()=>{
    root.dataset.palette=btn.dataset.theme;
    highlight();
    try {localStorage.setItem('spire-palette',root.dataset.palette);} catch {}
    window.dispatchEvent(new Event('scenechange'));
  };
  const input=$('saveDirectory'), error=$('folderError'), apply=$('apply'), reset=$('resetDirectory');
  input.value=state.directory||state.defaultDirectory;
  const warn=message=>{error.textContent=message;error.hidden=false;};
  input.oninput=()=>{error.hidden=true;};
  input.onfocus=()=>input.select();
  reset.onclick=async()=>{
    try {
      const info=await saveInfo('');
      state.defaultDirectory=info.defaultDirectory;
      input.value=info.defaultDirectory;
      error.hidden=true;
      if (!info.available) warn('未找到唯一的默认存档位置，请手动粘贴路径。');
    } catch {warn('无法连接本地服务。');}
  };
  if (!input.value) reset.click();
  input.onkeydown=e=>{
    if(e.key==='Enter' && !e.isComposing) {e.preventDefault();apply.click();}
  };
  $('directoryForm').onsubmit=async e=>{
    e.preventDefault();
    if (state.busy) return warn('正在读取存档，请稍后再试。');
    const value=input.value.trim();
    const requested=value===state.defaultDirectory?'':value;
    if (requested===state.directory) {$('modal').close();return;}
    apply.disabled=reset.disabled=input.disabled=true;
    try {
      const info=await saveInfo(requested);
      if (!$('modal').open || !input.isConnected) return;
      if (!info.available) return warn('未找到默认存档目录，请手动粘贴路径。');
      if (state.busy) return warn('正在读取存档，请稍后再试。');
      state.directory=info.directory===info.defaultDirectory?'':info.directory;
      try {
        if (state.directory) localStorage.setItem('spire-directory',state.directory);
        else localStorage.removeItem('spire-directory');
      } catch {toast('路径本次有效，未能保存到本机。');}
      $('modal').close();
      Object.assign(state,{custom:null,actions:{},route:0,variant:0,found:[],pins:new Map(),page:0});
      showWaiting('正在检查新存档目录…');
      await syncInfo(info,true);
    } catch (err) {
      warn(err instanceof TypeError?'无法连接本地服务。':err.message);
    } finally {apply.disabled=reset.disabled=input.disabled=false;}
  };
};
$('scope').onclick=$('help').onclick=()=>modal('如何读懂预测',`
  <h3>路线与找牌</h3>
  <p>地图从下往上读。蓝青色实线是已走路线，双环是当前位置，均已锁定。浅蓝色实线是预览路线。点击后续可达节点设为必经点，再次点击取消。</p>
  <p>战斗标题显示预计开场敌人和数量，不含中途召唤的敌人。悬停已走过的战斗节点，可查看存档记录的敌人。</p>
  <p>“按牌找路”支持牌名和筛选。悬停结果可预览路线，白色行号和白圈标出所有匹配位置，点击跳到最早出现的一层。切换路线、试算或刷新存档后清除标记。</p>
  <h3>事件与试算</h3>
  <p>已接入全部 66 个有效事件，部分效果受限。未结算的古代事件显示在幕起点。玻璃眼珠五组各选一张，海玻璃可多选，固定获得的牌自动加入牌组。展开目标列表可更换升级、移除或变化的牌。事件战斗分支标“未完成”并停在战前，水晶球等小游戏结果标“推测”。</p>
  <p>每条路线最多 48 个分支，全图最多 2304 个，超限会提示。默认领取金币、跳过可选奖励、不购物，满屋芝士默认取前两张。点击卡牌或遗物可试算领取，点击商店商品可试算购买。切换路线或分支恢复默认选择。</p>
  <h3>可信范围</h3>
  <p>RNG 是玩家奖励随机数调用计数，推演按存档状态继续。“推测”表示经过未实现事件或起算存疑。已知事件消耗的奖励随机数时，可手动校正本层次数，但不能还原其他效果。无法执行的规则会停止分支。</p>
  <p>未来战斗默认无人逃跑，可用“试算逃跑”调整金币比例，重算本层奖励和后续选择。战后存档使用已记录的结算比例。领取遗物后，可在其下方试算选牌、附魔或领取药水。</p>
  <p>仅覆盖存档中已有的本幕地图，最多 1024 条路线。战斗失血、营火操作、部分遗物触发和重掷尚未模拟。多人局只推演所选玩家，队友保持存档状态，共享宝箱给出候选遗物。</p>`);
for (const mode of Object.keys(sources)) $(mode).onclick=()=>{
  if (state.busy || mode===state.mode) return;
  try {localStorage.setItem('spire-mode',mode);} catch {}
  state.search=currentPage()==='#search';
  changeMode(mode);
  showWaiting('正在检查'+modeName(mode)+'存档…');
  watchSaves();
};
$('refresh').onclick=()=>state.data?load(state.mode,state.data.player):watchSaves();
$('map').onclick=e=>{
  const node=e.target.closest('[data-row]');
  if (node) pin(+node.dataset.row,+node.dataset.col);
};
$('map').onkeydown=e=>{
  if (['Enter',' '].includes(e.key)) {e.preventDefault();$('map').onclick(e);}
};
$('resetPins').onclick=()=>{state.pins.clear();drawRoute();};
try {
  document.documentElement.dataset.palette=localStorage.getItem('spire-palette')==='night'?'night':'sky';
  state.directory=localStorage.getItem('spire-directory')||'';
} catch {}
navigate();
watchSaves();
setInterval(watchSaves,3000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)watchSaves();});
