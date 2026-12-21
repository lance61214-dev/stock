{
const $=i=>document.getElementById(i);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fm=(x,d=2)=>x==null||isNaN(x)?'無資料':Number(x).toLocaleString('zh-TW',{minimumFractionDigits:d,maximumFractionDigits:d});
const sg=(x,d=0)=>x==null||isNaN(x)?'無資料':(x>0?'+':'')+fm(x,d);
const cls=x=>x>0?'up':x<0?'dn':'';
const link=u=>/^https:\/\//.test(u||'')?esc(u):'';
const today=()=>{const d=new Date();return`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
const t2=sh=>sh%1000?fm(sh,0)+' 股':fm(sh/1000,0)+' 張';
const md=s=>String(s||'').slice(5).replace('-','/');
const STY={保守:{sl:8,tp:25,add:5,red:-2,maxw:25},穩健:{sl:10,tp:30,add:4,red:-3,maxw:30},積極:{sl:15,tp:50,add:3,red:-4,maxw:40}};
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}},del(k){try{localStorage.removeItem(k)}catch(e){}}};

let DATA=null,DB={},NEWS={},ITEMS=[],HIST=null,cur='home';
let TR;try{TR=JSON.parse(store.get('tw_trades'))}catch(e){}
if(!Array.isArray(TR))TR=[];
let style=store.get('tw_style');if(!STY[style])style='保守';
let H=[],REAL=[];
const save=()=>{store.set('tw_trades',JSON.stringify(TR));store.set('tw_style',style)};

function derive(list){const pos=new Map(),real=[];
for(const t of [...list].sort((a,b)=>a.date.localeCompare(b.date)||a.id-b.id)){const p=pos.get(t.code)||{code:t.code,sh:0,cost:0};
if(t.side=='買入'){p.cost=(p.cost*p.sh+t.price*t.sh)/(p.sh+t.sh);p.sh+=t.sh}
else{if(t.sh>p.sh+1e-9)return{bad:t,have:p.sh};const amt=t.price*t.sh,tax=t.code.startsWith('00')?0.001:0.003;
real.push({...t,pnl:amt-p.cost*t.sh-Math.max(20,amt*0.001425)-amt*tax-Math.max(20,p.cost*t.sh*0.001425)});p.sh-=t.sh}
pos.set(t.code,p)}
return{H:[...pos.values()].filter(p=>p.sh>0),real}}
function apply(){const d=derive(TR);if(!d.bad){H=d.H;REAL=d.real}return d}
apply();

const held=()=>new Set(H.map(h=>h.code));
const pct=s=>s.ch==null||s.c==s.ch?null:s.ch/(s.c-s.ch)*100;
const newsOf=(code)=>{const s=DB[code];return ITEMS.filter(x=>x.codes.includes(code)||(s?.ind&&x.industries.includes(s.ind)))};

function score(s){const w=[];let p=0;const a=(ok,g,b)=>{p+=ok?1:-1;w.push((ok?'＋':'－')+(ok?g:b))};
if(s.ma20!=null)a(s.c>s.ma20,`站上月線 ${fm(s.ma20)}`,`跌破月線 ${fm(s.ma20)}`);
if(s.ma60!=null){a(s.c>s.ma60,`站上季線 ${fm(s.ma60)}`,`跌破季線 ${fm(s.ma60)}`);
if(s.ma5>s.ma20&&s.ma20>s.ma60)a(1,'均線多頭排列','');else if(s.ma5<s.ma20&&s.ma20<s.ma60)a(0,'','均線空頭排列')}
if(s.mh!=null)a(s.mh>0,'MACD 柱狀體為正','MACD 柱狀體為負');
if(s.k!=null)a(s.k>s.d,`KD 偏多（K ${fm(s.k,0)}>D ${fm(s.d,0)}）`,`KD 偏弱（K ${fm(s.k,0)}<D ${fm(s.d,0)}）`);
if(s.rsi!=null){if(s.rsi>=75)a(0,'',`RSI ${fm(s.rsi,0)} 過熱`);else if(s.rsi>=50)a(1,`RSI ${fm(s.rsi,0)} 偏強`,'');else if(s.rsi<40)a(0,'',`RSI ${fm(s.rsi,0)} 偏弱`)}
if(s.f5!=null){const net=s.f5+s.t5;if(net)a(net>0,`外資+投信近5日買超 ${fm(net,0)} 張`,`外資+投信近5日賣超 ${fm(-net,0)} 張`)}
return[p,w]}

function rows(){const L=H.map(h=>({...h})),tot=L.reduce((a,h)=>a+(DB[h.code]?DB[h.code].c*h.sh:0),0),st=STY[style];
return L.map(h=>{const s=DB[h.code];if(!s)return{...h,s:null,act:'無法判斷',main:DATA?'今天的資料裡找不到這檔股票（股號有誤、已下市或資料來源失敗）':'資料讀取中'};
const val=s.c*h.sh,pnl=val-h.cost*h.sh,ret=pnl/(h.cost*h.sh)*100,wt=tot?val/tot*100:0,[p,w]=score(s);
const tax=h.code.startsWith('00')?0.001:0.003,fee=x=>Math.max(20,x*0.001425);
const net=val-fee(val)-val*tax-(h.cost*h.sh+fee(h.cost*h.sh));
let act,main;
if(ret<=-st.sl){act='停損';main=`虧損 ${fm(-ret,1)}% 超過停損線 ${st.sl}%`}
else if(s.ma60==null||s.mh==null){act='無法判斷';main='歷史資料不足 60 天，無法判斷趨勢'}
else if(p<=st.red){act='減碼';main=`綜合分數 ${sg(p)}，達減碼門檻 ${st.red}`}
else if(ret>=st.tp&&s.c<s.ma20){act='減碼';main=`獲利 ${fm(ret,1)}% 且跌破月線，考慮先落袋部分獲利`}
else if(p>=st.add&&wt<st.maxw){act='加碼';main=`綜合分數 ${sg(p)}，達加碼門檻，占比 ${fm(wt,0)}% 未超過上限`}
else{act='續抱';main=p>=st.add?`分數 ${sg(p)} 偏強，但占比 ${fm(wt,0)}% 已達上限 ${st.maxw}%`:`綜合分數 ${sg(p)}，未觸發加碼、減碼或停損`}
const notes=[];if(s.ex)notes.push('近 60 日內有除權息，均線未還原，訊號可能失真；損益不含已領股利');
if(DATA&&s.date<DATA.close_date)notes.push(`這檔最新成交資料是 ${s.date}，不是 ${DATA.close_date}（可能暫停交易）`);
if(s.prov)notes.push(`價格為 ${DATA.live_time} 揭示價，指標以此暫算，晚上以官方收盤重算`);
return{...h,s,val,pnl,ret,wt,net,p,w,act,main,notes,day:(s.ch||0)*h.sh}})}

function plan(r){const s=r.s,st=STY[style],c=s.c,B={},S={},L={};
if(s.ma60==null||s.ma20==null)return null;
if(r.act=='停損')Object.assign(B,{lv:'不建議加碼',t:'等停損處理完、趨勢重新轉強再評估',why:`虧損已超過停損線 ${st.sl}%，攤平會放大風險`});
else if(r.wt>=st.maxw)Object.assign(B,{lv:'不加碼',t:'占比降到上限以下才考慮',why:`市值占比 ${fm(r.wt,0)}% 已達上限 ${st.maxw}%，避免單押`});
else if(c<s.ma60)Object.assign(B,{lv:`站回 ${fm(s.ma60)} 以上`,t:'收盤站回季線，且 MACD 柱轉正後再分批',why:'目前在季線下，趨勢偏空，先不接刀'});
else if(c>s.ma20)Object.assign(B,{lv:`${fm(s.ma20)} ～ ${fm(Math.min(s.ma20*1.02,c))}`,t:'回檔到月線附近、量縮且 KD 未跌破 20 時分批',why:'均線偏多，等回檔再買可降低追高風險'+(s.rsi>=70?`；目前 RSI ${fm(s.rsi,0)} 偏熱，不追價`:'')});
else Object.assign(B,{lv:`${fm(s.ma60)} ～ ${fm(s.ma60*1.02)}`,t:`守住季線並重新站上月線 ${fm(s.ma20)} 時分批`,why:'股價介於季線與月線之間，等確認止跌'});
const tgt=r.cost*(1+st.tp/100);
if(r.ret>=st.tp){if(c<s.ma20)Object.assign(S,{lv:`現價附近或反彈至 ${fm(s.ma20)}`,t:'已跌破月線，可先分批減碼；反彈到月線不過再減',why:`獲利 ${fm(r.ret,1)}% 已超過停利標準 ${st.tp}%，且跌破月線轉弱`});
else Object.assign(S,{lv:`跌破 ${fm(s.ma20)} 時`,t:'收盤跌破月線、隔日未站回就分批停利',why:`獲利已超過 ${st.tp}%，用月線移動停利，讓獲利續跑`})}
else if(c<s.ma60)Object.assign(S,{lv:`${fm(s.ma60)} 附近`,t:'反彈到季線附近但站不上時，減碼降低部位',why:'季線是目前上方壓力'});
else Object.assign(S,{lv:fm(tgt),t:'收盤達到此價，或 RSI 超過 75 過熱時分批',why:`成本加 ${st.tp}% 是你設定的停利標準`});
if(r.ret<0||c<r.cost*1.03)Object.assign(L,{lv:fm(r.cost*(1-st.sl/100)),t:'收盤跌破就執行，不等反彈',why:`成本 ${fm(r.cost)} 減 ${st.sl}%，是你設定的停損線`});
else if(c>s.ma60)Object.assign(L,{lv:fm(s.ma60),t:'收盤跌破季線、2 日內未站回，減碼一半以上',why:'跌破季線代表中期趨勢轉弱，保護已有獲利'});
else Object.assign(L,{lv:fm(s.l20),t:'收盤跌破近 20 日低點就出清或大幅減碼',why:'已在季線下，近期低點是最後防守線'});
return{B,S,L}}

const srcLinks=ids=>ids.map(i=>NEWS[i]).filter(Boolean).map(n=>link(n.link)?`<a href="${link(n.link)}" target="_blank" rel="noopener">${esc(n.id)}｜${esc(n.source)}</a>`:`${esc(n.id)}｜${esc(n.source)}`).join('、');
const affected=x=>{const hs=held(),pk=new Set((DATA?.picks?.top||[]).map(p=>p.code)),out=[];
for(const c of new Set([...hs,...pk])){if(x.codes.includes(c)||(DB[c]?.ind&&x.industries.includes(DB[c].ind)))out.push(`${c} ${esc(DB[c]?.n||'')}${hs.has(c)?'（持股）':'（選股）'}`)}return out};
const newsHTML=x=>{const a=affected(x);return`<div class="news"><span class="dir d${x.direction}">${x.direction}</span> <span class="sub">影響 ${esc(x.industries.join('、')||'整體市場')}・程度${x.impact}・${x.horizon}</span><h3>${esc(x.headline)}</h3>${a.length?`<div class="mini">影響：${a.join('、')}</div>`:''}<div>${esc(x.reason)}</div><div class="src">依據 ${srcLinks(x.news_ids)}</div></div>`};

function tabs(){$('tabs').parentElement.style.setProperty('--n',5);
$('tabs').innerHTML=TABS.map(([i,t])=>`<button data-t="${i}" class="${i==cur?'on':''}">${t}</button>`).join('');for(const [i] of TABS)$(i).classList.toggle('on',i==cur)}

function header(){if(!DATA)return;const d=DATA,u=new Date(d.updated_at),hm=`${u.getMonth()+1}/${u.getDate()} ${String(u.getHours()).padStart(2,'0')}:${String(u.getMinutes()).padStart(2,'0')}`;
$('upAt').textContent=`上次更新 ${hm}（${d.kind}）・收盤資料 ${d.close_date?md(d.close_date):'抓不到'}`+(d.live_time?`・揭示價 ${d.live_time}`:'');
const hrs=(Date.now()-u)/36e5,f=$('fresh');
if(hrs>14){f.hidden=false;f.textContent=`已 ${Math.floor(hrs)} 小時未更新`}else f.hidden=true;
const bad=d.status.filter(x=>!x[0]).length;
$('banner').innerHTML=bad?`<div class="banner">今天有 ${bad} 項資料異常，詳見「買賣」頁最下方的資料狀態。</div>`:''}

function render(){const R=rows(),ok=R.filter(r=>r.s);
const val=ok.reduce((a,r)=>a+r.val,0),pnl=ok.reduce((a,r)=>a+r.pnl,0),cost=ok.reduce((a,r)=>a+r.cost*r.sh,0),day=ok.reduce((a,r)=>a+r.day,0),net=ok.reduce((a,r)=>a+r.net,0);
$('hVal').textContent=fm(val,0);$('hDay').textContent=sg(day);$('hPnl').textContent=H.length?sg(pnl)+' 元':'尚無持股';$('hRet').textContent=cost?sg(pnl/cost*100,2)+'%':'—';$('hNet').textContent=H.length?sg(net):'—';
$('holdList').innerHTML=R.map(r=>{const p=r.s&&plan(r);return`<button class="item" data-c="${esc(r.code)}"><span><span class="nm">${esc(r.code)} ${esc(r.s?.n||'')}</span> <span class="act a${r.act}">${r.act}</span><br><span class="sub">${r.s?`損益 <b class="n ${cls(r.pnl)}">${sg(r.pnl)}</b>（${sg(r.ret,2)}%）`+(p?`<br>停利/減碼 ${esc(p.S.lv)}・停損 ${esc(p.L.lv)}`:''):esc(r.main)}</span></span><span class="r">${r.s?`<span class="px n">${fm(r.s.c)}</span><br><span class="n ${cls(r.s.ch)}">${pct(r.s)==null?'除權息':sg(pct(r.s),2)+'%'}</span>`:''}</span></button>`}).join('')||'<p class="sub">還沒有持股。買進後到「買賣」頁登記。</p>';
const rp=REAL.reduce((a,x)=>a+x.pnl,0);$('realized').innerHTML=`<b>已實現損益（扣費稅後估計）</b><div class="n ${cls(rp)}" style="font:800 22px Manrope,sans-serif">${REAL.length?sg(rp)+' 元':'尚無賣出'}</div>`+REAL.map(x=>`<div class="sub">${esc(md(x.date))} 賣出 ${esc(x.code)} ${esc(DB[x.code]?.n||'')} ${t2(x.sh)}：<span class="${cls(x.pnl)}">${sg(x.pnl)}</span></div>`).join('');
$('hEdit').innerHTML=[...TR].sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id).map(t=>`<div class="tl"><span class="side ${t.side}">${t.side}</span><span><b>${esc(t.code)} ${esc(DB[t.code]?.n||'')}</b><br><span class="sub n">${esc(t.date.replace(/-/g,'/'))}・${t2(t.sh)}・每股 ${fm(t.price)}</span></span><button class="del" data-id="${t.id}">刪除</button></div>`).join('')||'<p class="sub">還沒有交易紀錄。</p>';
$('fStyle').value=style;const st=STY[style];$('styleNote').textContent=`停損線 ${st.sl}%、獲利 ${st.tp}% 且轉弱時提示減碼、單檔占比上限 ${st.maxw}%`;
tokState();
if(!DATA)return;
const P=DATA.picks;
if(P){$('pickWhen').textContent=`依 ${md(P.data_date)} 收盤資料，於 ${md(P.picked_at.slice(0,10))} ${P.picked_at.slice(11,16)} 選出；下次盤後更新前固定不變`;
$('funnel').innerHTML=[['掃描有足夠成交量的上市櫃股票',`${P.scanned} 檔`],['5 面向至少 4 項偏多、無過熱',`${P.okn} 檔通過`],['依綜合分數取前 3 名',P.okn>=3?'3 檔':`${P.okn} 檔通過，其餘以次佳股票補上並標示未通過`]].map(([a,b])=>`<div><span>${a}</span><b>${b}</b></div>`).join('');
$('pickList').innerHTML=P.top.map((x,i)=>{const s=DB[x.code];return`<button class="item" data-c="${esc(x.code)}" data-p="${i}"><span><span class="rank">${i+1}</span><span class="nm">${esc(x.code)} ${esc(x.n)}</span>${x.fail?` <span class="act a停損">第 ${i+1} 名（未通過）</span>`:''}${held().has(x.code)?' <span class="act a續抱">已持有</span>':''}<br><span class="sub">${x.fail?'未通過原因：'+esc(x.risk.length?x.risk.join('；'):'偏多面向不足 4 項')+'<br>':''}${x.pass}/5 面向偏多・買進 ${esc(x.plan.B.lv)}<br>目標 ${esc(x.plan.S.lv)}・停損 ${esc(x.plan.L.lv)}</span></span><span class="r">${s?`<span class="px n">${fm(s.c)}</span><br><span class="n ${cls(s.ch)}">${sg(pct(s),2)}%</span>`:''}</span></button>`}).join('')||'<p class="sub">沒有符合基本條件的股票。</p>';
$('nearList').innerHTML=P.near.map(x=>`<div class="card"><b>${esc(x.code)} ${esc(x.n)}</b>　<span class="sub">${x.pass}/5 面向偏多</span><div class="sub">${x.risk.length?'落選原因：'+esc(x.risk.join('；')):x.pass>=4?'通過交叉確認，但綜合分數排在前 3 名之後':'未達偏多的面向：'+esc(x.D.filter(d=>!d[1]).map(d=>d[0]).join('、'))}</div></div>`).join('')||'<p class="sub">沒有。</p>'}
else{$('pickWhen').textContent='還沒有選股資料，第一次盤後更新後會出現。';$('pickList').innerHTML='';$('nearList').innerHTML='';$('funnel').innerHTML=''}
const rep=DATA.report,mk=DATA.market||{};
if(rep){$('mView').textContent=rep.market_view;$('mWhy').textContent=rep.market_reason}else{$('mView').textContent='AI 分析未完成';$('mWhy').textContent=DATA.ai_error||'今天沒有抓到新聞'}
const live=mk.live,idx=live||mk;
$('mkt').innerHTML=[['加權指數'+(live?`（${live.time}）`:''),fm(idx.close,0),idx.chg!=null?`<span class="${cls(idx.chg)}">${sg(idx.chg,0)} (${sg(idx.pct,2)}%)</span>`:''],['成交金額',mk.turnover!=null?fm(mk.turnover,0)+' 億':'無資料',md(mk.date)],
['外資',mk.inst?sg(mk.inst['外資'],1)+' 億':'無資料',''],['投信',mk.inst?sg(mk.inst['投信'],1)+' 億':'無資料',''],['月線',fm(mk.ma20,0),mk.ma20?(mk.close>mk.ma20?'站上':'跌破'):''],['季線',fm(mk.ma60,0),mk.ma60?(mk.close>mk.ma60?'站上':'跌破'):'']].map(([a,b,c])=>`<div><span>${a}</span><b>${b}</b><span>${c}</span></div>`).join('');
$('glob').innerHTML=(DATA.global||[]).map(g=>`<div class="gl"><span>${esc(g.name)}</span><span class="n">${fm(g.close)}</span><span class="n ${cls(g.diff)}">${g.pct==null?sg(g.diff,3)+' 點':sg(g.pct,2)+'%'}</span></div>`).join('')+'<p class="note">來源 Yahoo Finance，非官方、可能延遲。</p>';
const rel=ITEMS.filter(x=>affected(x).length),raw=!rep&&DATA.news.length;
$('newsList').innerHTML=(rel.length?rel.map(newsHTML).join(''):'<p class="sub">今天沒有和你持股或推薦選股直接相關的新聞。</p>')+
(ITEMS.length>rel.length?`<h2>其他重點新聞</h2>`+ITEMS.filter(x=>!rel.includes(x)).map(newsHTML).join(''):'')+
(raw?`<p class="sub">AI 分析未完成（${esc(DATA.ai_error)}），以下只列出新聞標題，未經分析：</p>`+DATA.news.slice(0,20).map(n=>`<div class="news"><a href="${link(n.link)}" target="_blank" rel="noopener">${esc(n.title)}</a><div class="src">${esc(n.source)}</div></div>`).join(''):'')+
(rep?.uncovered?.length?`<p class="note">今天沒有抓到相關資料的主題：${esc(rep.uncovered.join('、'))}</p>`:'');
$('homeNews').innerHTML=(rel.length?rel:ITEMS).slice(0,3).map(newsHTML).join('')+(ITEMS.length?'<p class="note">完整新聞在「新聞」頁。</p>':'<p class="sub">今天沒有新聞分析。</p>');
$('watch').innerHTML=R.filter(r=>r.s).map(r=>{const p=plan(r);return`<div class="card"><b>${esc(r.code)} ${esc(r.s.n)}</b> <span class="act a${r.act}">${r.act}</span><div class="sub">${p?`停利/減碼：${esc(p.S.lv)}<br>停損/防守：${esc(p.L.lv)}<br>加碼：${esc(p.B.lv)}`:esc(r.main)}</div></div>`}).join('')+
(P?P.top.map((x,i)=>`<div class="card"><b>推薦第 ${i+1} 名${x.fail?'（未通過）':''} ${esc(x.code)} ${esc(x.n)}</b><div class="sub">買進：${esc(x.plan.B.lv)}<br>目標：${esc(x.plan.S.lv)}<br>停損：${esc(x.plan.L.lv)}</div></div>`).join(''):'')+
(rep?.watch||[]).map(w=>`<div class="card"><b>${esc(w.title)}</b><div class="sub">${esc(w.why)}${w.news_ids.length?'・依據 '+srcLinks(w.news_ids):''}</div></div>`).join('');
$('status').innerHTML=DATA.status.map(([o,n,t])=>`<div class="st"><b class="${o?'dn':'up'}">${o?'正常':'異常'}</b>　${esc(n)} ${esc(t)}</div>`).join('')}

async function loadHist(){if(HIST)return HIST;try{const r=await fetch('data/hist.json?t='+Date.now(),{cache:'no-store'});HIST=await r.json()}catch(e){HIST={}}return HIST}
function chart(code){const pts=(HIST||{})[code];if(!pts||pts.length<5)return'<p class="sub">走勢圖資料不足。</p>';
const n=pts.length,ma=k=>pts.map((_,i)=>i<k-1?null:pts.slice(i-k+1,i+1).reduce((a,b)=>a+b)/k),m20=ma(20),m60=ma(60),all=pts.concat(m20,m60).filter(v=>v!=null),lo=Math.min(...all),hi=Math.max(...all)||1;
const W=600,Hh=170,P=arr=>arr.map((v,i)=>v==null?'':`${(i/(n-1)*W).toFixed(1)},${(Hh-8-(v-lo)/((hi-lo)||1)*(Hh-16)).toFixed(1)}`).filter(Boolean).join(' ');
return`<svg viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none" aria-label="近 ${n} 個交易日走勢"><polyline fill="none" stroke="var(--ink)" stroke-width="2" points="${P(pts)}"/><polyline fill="none" stroke="#c77700" stroke-width="1.5" points="${P(m20)}"/><polyline fill="none" stroke="var(--acc)" stroke-width="1.5" points="${P(m60)}"/></svg><div class="legend">近 ${n} 個交易日。黑：收盤　橘：月線 MA20　藍：季線 MA60</div>`}

const blk=(k,t,y)=>`<div class="plan ${k}"><h3><span>${t}</span><span class="lv n">${esc(y.lv)}</span></h3><dl><dt>時機</dt><dd>${esc(y.t)}</dd><dt>原因</dt><dd>${esc(y.why)}</dd></dl></div>`;
async function open(code,pi){const s=DB[code];if(!s)return;await loadHist();const r=rows().find(x=>x.code==code);let adv='';
if(pi!=null&&DATA.picks){const x=DATA.picks.top[pi];
adv=(x.fail?`<p class="card"><b>未通過交叉確認</b>：只是今天的次佳選擇，條件比前面幾名弱，買進前請更謹慎。</p>`:'')+`<h2>交叉比對（${x.pass}/5 偏多）</h2><table class="mx"><tbody>${x.D.map(d=>`<tr><th>${d[0]}</th><td class="${d[1]?'ok':'no'}">${d[1]?'偏多':'未達'}</td><td>${esc(d[2])}</td></tr>`).join('')}<tr><th>過熱</th><td class="${x.risk.length?'no':'ok'}">${x.risk.length?'有':'無'}</td><td>${esc(x.risk.join('；')||`距月線 ${fm(x.bias,1)}%`)}</td></tr></tbody></table>
<h2>操作計畫（選出時價格 ${fm(x.plan.c)}）</h2>`+blk('pb','買進',x.plan.B)+blk('ps','賣出（目標）',x.plan.S)+blk('pl','停損',x.plan.L)+
`<p class="note">價位由 5 日線、月線、近 20 日低點與風險報酬比計算，選出後當天固定；時機是觸發條件，無法預測確切日期。</p>`+(x.news.length?`<p><b>新聞依據：</b>${srcLinks(x.news)}</p>`:'')}
else if(r){const p=plan(r),ns=newsOf(code);adv=`<h2>處理建議：<span class="act a${r.act}">${r.act}</span></h2>
<div class="kv"><div><span>損益</span><b class="${cls(r.pnl)}">${sg(r.pnl)}</b><span>${sg(r.ret,2)}%</span></div><div><span>扣費稅後</span><b class="${cls(r.net)}">${sg(r.net)}</b></div><div><span>市值占比</span><b>${fm(r.wt,0)}%</b><span>成本 ${fm(r.cost)}</span></div></div>
<p><b>程式規則：</b>${esc(r.main)}</p>${r.notes.map(n=>`<p class="note">提醒：${esc(n)}</p>`).join('')}`+(p?`<h2>操作計畫</h2>`+blk('pb','買進（加碼）',p.B)+blk('ps','賣出（停利／減碼）',p.S)+blk('pl','停損（防守）',p.L)+`<p class="note">價位由均線、近期低點和你的${style}風格門檻計算；時機是觸發條件，無法預測確切日期。以收盤價確認，每次更新後重算。</p>`:'')+
(ns.length?`<h2>相關新聞</h2>`+ns.map(x=>`<p><span class="dir d${x.direction}">${x.direction}</span> ${esc(x.headline)}<br><span class="src">${esc(x.reason)}・依據 ${srcLinks(x.news_ids)}</span></p>`).join(''):'<p class="sub">今天沒有直接相關的新聞。</p>')}
const[p,w]=score(s);
$('detail').innerHTML=`<div class="ph"><div><h2 id="dTitle">${esc(code)} ${esc(s.n)}</h2><div class="sub">${s.prov?`${DATA.live_time} 揭示價（非正式收盤）`:`${md(s.date)} 收盤`}${s.ind?'・'+esc(s.ind):''}</div></div><button class="x" id="close" aria-label="關閉">×</button></div>
<div class="price n ${cls(s.ch)}">${fm(s.c)}</div><div class="n ${cls(s.ch)}">${s.ch==null?'除權息日，不比價':`${sg(s.ch,2)}（${sg(pct(s),2)}%）`}　成交 ${fm(s.v,0)} 張</div>
${chart(code)}
${s.bv!=null&&s.av!=null?`<div class="ob"><div class="b">委買 ${fm(s.bp)}<br><b class="n">${fm(s.bv,0)} 張</b></div><div class="a">委賣 ${fm(s.ap)}<br><b class="n">${fm(s.av,0)} 張</b></div></div><p class="note">${s.prov?'揭示時的最佳一檔委買委賣':'收盤最後揭示的最佳一檔'}，不是即時五檔。</p>`:'<p class="note">沒有委買委賣資料。</p>'}
<div class="kv"><div><span>MA5</span><b>${fm(s.ma5)}</b></div><div><span>MA20</span><b>${fm(s.ma20)}</b></div><div><span>MA60</span><b>${fm(s.ma60)}</b></div><div><span>RSI(14)</span><b>${fm(s.rsi,0)}</b></div><div><span>KD</span><b>${fm(s.k,0)} / ${fm(s.d,0)}</b></div><div><span>MACD 柱</span><b class="${cls(s.mh)}">${sg(s.mh,2)}</b></div><div><span>本益比</span><b>${fm(s.pe,1)}</b></div><div><span>殖利率</span><b>${s.y==null?'無資料':fm(s.y,1)+'%'}</b></div><div><span>法人5日</span><b class="${cls((s.f5||0)+(s.t5||0))}">${s.f5==null?'無資料':sg(s.f5+s.t5)}</b><span>張</span></div></div>
${adv}<h2>技術面細項（分數 ${sg(p)}）</h2><ul class="why">${w.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
<p class="note"><b>分析參考，不是投資建議。</b>下單前請自行查證。</p>`;
$('sheet').classList.add('on');$('close').focus()}
const close=()=>$('sheet').classList.remove('on');

const TABS=[['home','總覽'],['hold','持股'],['pick','選股'],['news','新聞'],['set','買賣']];
tabs();
$('tabs').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;cur=b.dataset.t;tabs();scrollTo(0,0)});
document.addEventListener('click',e=>{const it=e.target.closest('.item');if(it)open(it.dataset.c,it.dataset.p==null?null:+it.dataset.p);
const d=e.target.closest('.del');if(d&&d.dataset.id){const keep=TR.filter(t=>t.id!=+d.dataset.id),chk=derive(keep);if(chk.bad){$('err').textContent=`不能刪除：刪掉後 ${chk.bad.date.replace(/-/g,'/')} 賣出的 ${chk.bad.code} 會超過當時持有的股數，請先刪除那筆賣出。`;return}TR=keep;apply();save();render();$('err').textContent='已刪除。'}
if(e.target.id=='close'||e.target.id=='sheet')close()});
addEventListener('keydown',e=>{if(e.key=='Escape')close()});
$('tDate').value=today();$('tDate').max=today();
const sideNow=()=>$('sSell').checked?'賣出':'買入';
const paint=()=>{$('tBtn').textContent='登記'+sideNow();$('tBtn').style.background=sideNow()=='賣出'?'var(--dn)':'var(--up)';$('tBtn').style.color='#fff'};
for(const x of ['sBuy','sSell'])$(x).addEventListener('change',paint);paint();
$('tForm').addEventListener('submit',e=>{e.preventDefault();let c=$('tCode').value.trim().toUpperCase();const q=parseFloat($('tQty').value.replace(/,/g,'')),price=parseFloat($('tPrice').value.replace(/,/g,'')),date=$('tDate').value,side=sideNow();
if(/^\d{1,3}$/.test(c))c=c.padStart(4,'0');
const sh=Math.round($('tUnit').value=='張'?q*1000:q);
if(!/^\d{4,6}[A-Z]?$/.test(c)){$('err').textContent='請填正確的股號，例如 2330';return}
if(!(sh>0)){$('err').textContent='數量要大於 0';return}
if(!(price>0)){$('err').textContent='成交價要大於 0';return}
if(!date||date>today()){$('err').textContent='請選今天或之前的日期';return}
const t={id:Math.max(0,...TR.map(x=>x.id))+1,date,side,code:c,sh,price},chk=derive(TR.concat(t));
if(chk.bad){$('err').textContent=`不能賣出：${chk.bad.date.replace(/-/g,'/')} 你在 ${c} 只持有 ${t2(chk.have)}。`;return}
TR.push(t);apply();save();render();
$('err').textContent=`已登記：${date.replace(/-/g,'/')} ${side} ${c} ${DB[c]?.n||''} ${t2(sh)}，每股 ${fm(price)}。`+(DATA&&!DB[c]?'注意：今天的資料裡找不到這檔股票，請確認股號。':'');
$('tCode').value='';$('tQty').value='';$('tPrice').value=''});
$('fStyle').addEventListener('change',e=>{style=e.target.value;save();render()});

// ---------- 資料讀取 ----------
async function load(){try{const r=await fetch('data/latest.json?t='+Date.now(),{cache:'no-store'});if(!r.ok)throw new Error('HTTP '+r.status);const d=await r.json();
DATA=d;DB={};for(const[c,v]of Object.entries(d.stocks)){const o={};d.fields.forEach((f,i)=>o[f]=v[i]);DB[c]=o}
NEWS={};for(const n of d.news||[])NEWS[n.id]=n;ITEMS=d.report?.items||[];HIST=null;header();render();return d}
catch(e){$('upAt').textContent='讀不到資料：'+e.message+'。第一次安裝請先到 GitHub 執行一次更新。';render();return null}}

// ---------- 立即更新：請 GitHub 雲端重跑 ----------
const SLOTS=[[8,0,'盤前'],[13,30,'收盤'],[20,0,'盤後完整']];
function nextSlot(){const d=new Date(),m=d.getHours()*60+d.getMinutes(),wk=d.getDay();
if(wk>0&&wk<6)for(const [h,mi,l] of SLOTS)if(h*60+mi>m)return`${String(h).padStart(2,'0')}:${String(mi).padStart(2,'0')}（${l}）`;
return'下個交易日 08:00（盤前）'}
$('upNext').textContent='下次自動更新：'+nextSlot();
const repo=()=>{const h=location.hostname.match(/^([\w-]+)\.github\.io$/i),p=location.pathname.split('/').filter(Boolean)[0];return h?{o:h[1],r:p||`${h[1]}.github.io`}:null};
function tokState(){const t=store.get('tw_tok');$('tokState').textContent=t?'已設定授權碼，可以使用「立即更新」。':'尚未設定。沒有授權碼時，只會在 08:00、13:30、20:00 自動更新。'}
$('tokForm').addEventListener('submit',e=>{e.preventDefault();const v=$('tok').value.trim();if(!/^(github_pat_|ghp_)\w+$/.test(v)){$('tokState').textContent='格式不對，授權碼應該是 github_pat_ 開頭。';return}store.set('tw_tok',v);$('tok').value='';tokState()});
$('tokDel').addEventListener('click',()=>{store.del('tw_tok');tokState()});
const gh=async(path,opt={})=>{const r=await fetch('https://api.github.com'+path,{...opt,headers:{Accept:'application/vnd.github+json',Authorization:'Bearer '+store.get('tw_tok'),'X-GitHub-Api-Version':'2022-11-28',...(opt.headers||{})}});
if(r.status==401)throw new Error('授權碼無效或已過期，請到「買賣」頁重新設定');if(r.status==403||r.status==404)throw new Error('授權碼沒有這個儲存庫的 Actions 權限（HTTP '+r.status+'）');if(!r.ok&&r.status!=204)throw new Error('GitHub 回應 HTTP '+r.status);return r.status==204?null:r.json()};
const wait=ms=>new Promise(r=>setTimeout(r,ms));
let busy=false;
$('upBtn').addEventListener('click',async()=>{if(busy)return;const msg=t=>$('upMsg').textContent=t,b=$('upBtn'),rp=repo();
if(!rp){msg('這個網頁不是從 GitHub Pages 開啟，無法使用立即更新。');return}
if(!store.get('tw_tok')){msg('要先設定 GitHub 授權碼。');cur='set';tabs();$('tok').focus();return}
const last=+store.get('tw_last')||0,left=Math.ceil((last+600000-Date.now())/60000);if(left>0){msg(`為了避免太頻繁，請 ${left} 分鐘後再按。`);return}
busy=true;b.disabled=true;b.textContent='更新中…';const before=DATA?.updated_at;
try{const info=await gh(`/repos/${rp.o}/${rp.r}`),start=new Date(Date.now()-60000).toISOString();
await gh(`/repos/${rp.o}/${rp.r}/actions/workflows/update.yml/dispatches`,{method:'POST',body:JSON.stringify({ref:info.default_branch,inputs:{kind:'手動'}})});
store.set('tw_last',String(Date.now()));msg('已通知雲端開始更新，約需 3 到 5 分鐘，可以先做別的事。');
let run=null;for(let i=0;i<60;i++){await wait(10000);const j=await gh(`/repos/${rp.o}/${rp.r}/actions/workflows/update.yml/runs?event=workflow_dispatch&per_page=5`);
run=j.workflow_runs.find(x=>x.created_at>=start.slice(0,19));if(run&&run.status=='completed')break;if(run)msg(`雲端更新中（${run.status=='queued'?'排隊中':'執行中'}）…`)}
if(!run||run.status!='completed')throw new Error('等了 10 分鐘還沒完成，請稍後重新整理頁面');
if(run.conclusion!='success')throw new Error('雲端更新失敗，請到 GitHub 的 Actions 頁看錯誤訊息');
for(let i=0;i<20;i++){const d=await load();if(d&&d.updated_at!=before){msg('更新完成。');break}await wait(15000)}
if(DATA?.updated_at==before)msg('雲端已更新，但網頁還在刷新快取，請 1 到 2 分鐘後下拉重新整理。')}
catch(e){msg('更新失敗：'+e.message)}
finally{busy=false;b.disabled=false;b.textContent='立即更新'}});

render();load();
setInterval(()=>{if(document.visibilityState=='visible'&&!busy)load()},600000);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState=='visible'&&DATA&&Date.now()-new Date(DATA.updated_at)>600000)load()});
}
