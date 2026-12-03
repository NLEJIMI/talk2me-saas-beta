
(()=>{'use strict';
const $=id=>document.getElementById(id),params=new URLSearchParams(location.search),demo=false;
if(params.get('bg')==='green')document.body.classList.add('green');
const token=location.pathname.split('/').filter(Boolean).pop(),board=$('board'),cases=[],srcBlue='/giveaway-crate-blue.webp',srcGold='/giveaway-crate-gold.webp';

const cardBoard=$('card-board'),cardTiles=[],cardBlue='/giveaway-card-blue.webp',cardGold='/giveaway-card-gold.webp';
const revealBuild='1.9.1';
const liveRoute=location.pathname.includes('/live-overlay/');
let activeRevealStyle=null;
document.body.classList.add('awaiting-reveal');

function slotIsEmpty(slot){return !!slot && (slot.name===null || slot.name===undefined || String(slot.name).trim()==='')}
function slotDisplayName(slot){return slotIsEmpty(slot)?'EMPTY':String(slot.name)}
function initCardTiles(){
 for(let i=0;i<8;i++){
  const outer=document.createElement('div');outer.className='t2-card';outer.dataset.slot=String(i);
  const rot=document.createElement('div');rot.className='t2-card-rotator';
  const front=document.createElement('div');front.className='t2-card-face front';
  const im=document.createElement('img');im.src=cardBlue;im.alt='';front.append(im);
  const back=document.createElement('div');back.className='t2-card-face back';
  const name=document.createElement('span');name.className='t2-card-name';back.append(name);
  rot.append(front,back);outer.append(rot);cardBoard.append(outer);cardTiles.push(outer);
 }
}
initCardTiles();
function resetCardTiles(){cardTiles.forEach(card=>{
 card.className='t2-card';card.querySelector('img').src=cardBlue;card.querySelector('.t2-card-name').textContent='';
})}
function setRevealStyle(next){
 const mode=['cases','cards','slots'].includes(next)?next:null;
 document.body.classList.toggle('awaiting-reveal',!mode);if(!mode)return;
 if(mode===activeRevealStyle)return;
 activeRevealStyle=mode;document.body.classList.toggle('card-reveal',mode==='cards');document.body.classList.toggle('slot-reveal',mode==='slots');resetReel();
 resetCards();resetCardTiles();lastPhase='';
}
// A single authoritative stop target, a continuous trajectory, and no winner text substitution.
const REEL_SPEED=9;
let reelRound=-1,reelPool=[],reelPoolKey='',reelIndex=-1,reelState='',reelRows=[],reelTravel=0,reelLastTime=null,reelBrake=null;
function resetReel(){reelRound=-1;reelTravel=0;reelIndex=-1;reelPool=[];reelPoolKey='';reelState='';reelLastTime=null;reelBrake=null;$('slot-machine').classList.remove('won');$('slot-final').textContent='';$('slot-progress').style.width='0%';$('slot-state').textContent='WAITING';$('slot-track').style.transform='none';}
function reelRowsInit(){if(reelRows.length)return;for(let i=0;i<6;i++){const row=document.createElement('div');row.className='slot-name';const text=document.createElement('span');row.append(text);$('slot-track').append(row);reelRows.push(text)}}
function reelNameAt(index,pool){if(reelBrake&&index===reelBrake.target)return reelBrake.name;return pool[((index%pool.length)+pool.length)%pool.length];}
function reelPaint(pos,pool){reelRowsInit();const base=Math.floor(pos),frac=pos-base;
 if(base!==reelIndex){for(let i=0;i<6;i++)reelRows[i].textContent=reelNameAt(base+i-2,pool);reelIndex=base;}
 $('slot-track').style.transform='translate3d(0,'+(-frac*100/6)+'%,0)';
}
function updateReelPoolFromData(){
 const names=(Array.isArray(data.reel_names)?data.reel_names:[]).filter(n=>typeof n==='string'&&n.trim());
 const nextPool=names.length?names:['WAITING FOR PLAYERS'];
 const nextKey=JSON.stringify(nextPool);
 if(nextKey!==reelPoolKey){reelPool=nextPool;reelPoolKey=nextKey;reelIndex=-1;}
 return reelPool;
}
function planReelBrake(t,end,name,pool){
 // The landing row is always outside the six currently rendered rows. Prefer a
 // natural occurrence of the winner; for long lists insert it only in an unseen row.
 const seconds=Math.max(1.6,end-t),origin=reelTravel,desired=Math.max(7,REEL_SPEED*seconds/2);
 const nominal=Math.ceil(origin+desired),minimum=Math.ceil(origin+6);
 let target=nominal,best=Infinity;
 for(let j=Math.max(minimum,nominal-3);j<=nominal+3;j++){
   if(reelNameAt(j,pool)===name && Math.abs(j-(origin+desired))<best){target=j;best=Math.abs(j-(origin+desired));}
 }
 reelBrake={from:origin,target,name,start:t,end:t+seconds};
}
function brakePosition(t){
 const b=reelBrake,u=Math.max(0,Math.min(1,(t-b.start)/(b.end-b.start)));
 // Quadratic ease-out: positive speed until the exact destination, then zero.
 return u===1?b.target:b.from+(b.target-b.from)*(2*u-u*u);
}
function tickSlotMode(t){const phase=data.phase||'collecting',start=Number(data.started_at||0),end=Number(data.ends_at||0),duration=Number(data.duration||45),elapsed=t-start;
 const machine=$('slot-machine');$('countdown').style.display='none';$('heading').querySelector('h1').textContent='SLOT MACHINE GIVEAWAY';$('sub').textContent='ONE REEL · ONE WINNER';
 if(reelRound!==data.round_number){resetReel();reelRound=data.round_number;}
 const dt=reelLastTime===null?0:Math.max(0,t-reelLastTime);reelLastTime=t;
 if(!start||phase==='collecting'||phase==='cancelled'||phase==='unclaimed'||(phase==='claimed'&&data.claimed_at&&t>=Number(data.claimed_at)+3)){
  const key=phase==='unclaimed'?'unclaimed':phase==='claimed'?'claimed':'ready';if(reelState!==key){reelState=key;machine.classList.remove('won');$('slot-final').textContent='';reelIndex=-1;reelBrake=null;reelTravel=0;$('slot-progress').style.width='0%';}
  const pool=updateReelPoolFromData();reelTravel+=Math.min(dt,.1)*.22;reelPaint(reelTravel,pool);
  const liveCount=(Array.isArray(data.reel_names)?data.reel_names:[]).filter(n=>typeof n==='string'&&n.trim()).length;
  $('slot-state').textContent=liveCount>0?('LIVE · '+liveCount):'WAITING';
  if(key==='unclaimed'){setBanner('WINNER DID NOT RESPOND','PRESS DRAW WINNER TO DRAW AGAIN',true);return;}
  if(key==='claimed'){setBanner('PRIZE CLAIMED','READY FOR NEXT DRAW',true);return;}
  setBanner(liveCount>0?'LIVE ENTRIES UPDATING':'WAITING FOR ENTRIES','');return;
 }
 // Freeze the cosmetic list for the entire active draw. New participants can
 // still enter the following draw; a list change cannot shift the current reel.
 if(reelState!=='running'&&reelState!=='won'){reelState='running';reelTravel=0;reelIndex=-1;reelBrake=null;updateReelPoolFromData();machine.classList.remove('won');}
 const pool=reelPool.length?reelPool:updateReelPoolFromData();
 const target=typeof data.reel_stop_name==='string'&&data.reel_stop_name?data.reel_stop_name:data.winner;
 if(reelState!=='won'){
  if(!reelBrake&&target&&elapsed>=5)planReelBrake(t,end,String(target),pool);
  const previous=reelTravel;
  if(reelBrake)reelTravel=Math.max(reelTravel,brakePosition(t));
  else if(elapsed>=5)reelTravel+=Math.min(dt,.1)*REEL_SPEED;
  reelPaint(reelTravel,pool);
  if(Math.floor(previous)!==Math.floor(reelTravel))sfx.play('hop',Math.floor(reelTravel)%8);
  const stopped=reelBrake&&reelTravel===reelBrake.target;
  $('slot-progress').style.width=(Math.min(1,Math.max(0,elapsed/duration))*100)+'%';
  $('slot-state').textContent=elapsed<5?'GET READY':reelBrake?'SLOWING DOWN':'SPINNING';
  if(elapsed<5){$('countdown').style.display='block';$('countdown').textContent=String(Math.max(1,Math.ceil(5-elapsed)));}
  if(!stopped||!data.winner||t<end){setBanner('DRAW IN PROGRESS','');return;}
  // Never repaint, jump, or announce a different name when stopped.
  if(String(data.winner)!==reelRows[2].textContent){$('slot-state').textContent='RESULT MISMATCH';setBanner('ANIMATION NOT AVAILABLE','RESULT MISMATCH — CHECK ADMIN',true);return;}
  reelState='won';machine.classList.add('won');$('slot-state').textContent='WINNER';$('slot-progress').style.width='100%';sfx.play('win');particles();
 }
 if(phase==='claimed'){setBanner('WINNER CONFIRMED!','GET READY FOR THE NEXT DRAW',true);return;}
 setClaimBanner(data.winner,Math.max(0,end+Number(data.claim_seconds||30)-t),data.claim_seconds||30);
}
function tickCardMode(t){
 const phase=data.phase||'collecting',start=Number(data.started_at||0),end=Number(data.ends_at||0);
 const slots=Array.isArray(data.slots)?data.slots:[],elapsed=t-start,duration=Number(data.duration||45);
 $('countdown').style.display='none';
 const setGold=(index,mode)=>cardTiles.forEach((card,i)=>{
   const gold=i===index;card.classList.toggle('gold',gold);
   card.classList.toggle('gold-hopping',gold&&mode==='hop');
   card.classList.toggle('gold-selected',gold&&mode==='selected');
   card.classList.remove('final-shake','shake-hard');
   const im=card.querySelector('img');const file=gold?cardGold:cardBlue;
   if(im.getAttribute('src')!==file)im.src=file;
 });
 if(!start||phase==='collecting'||phase==='cancelled'){
   resetIfNeeded('card-idle');setBanner('WAITING FOR ADMIN TO START','');return;
 }
 if(phase==='unclaimed'){resetIfNeeded('card-unclaimed');setBanner('WINNER DID NOT RESPOND','ADMIN: PRESS DRAW WINNER TO DRAW AGAIN',true);return;}
 if(phase==='claimed'&&data.claimed_at&&t>=Number(data.claimed_at)+3){
   resetIfNeeded('card-closed');setBanner('PRIZE CLAIMED · GIVEAWAY COMPLETE','');return;
 }
 const gold=slots.find(s=>s.gold),target=gold?Number(gold.slot):0;
 if(t<end){
   if(elapsed<5){resetIfNeeded('card-countdown');setGold(-1,'');$('countdown').style.display='block';$('countdown').textContent=String(Math.max(1,Math.ceil(5-elapsed)));return}
   if(elapsed<10){
     const marks=[0,.18,.37,.58,.8,1.05,1.34,1.67,2.04,2.45,2.9,3.42,4.0,4.52,5];
     const cycle=[3,0,6,2,7,1,5,4,0,7,2,6,1,4,target];
     let j=0;while(j<marks.length-1&&elapsed-5>=marks[j+1])j++;
     setGold(cycle[j],'hop');return;
   }
   setGold(target,'selected');
   const revealStart=11,revealEnd=Math.max(revealStart+6,duration-4.8),step=(revealEnd-revealStart)/7;
   const revealed=Math.min(7,Math.max(0,Math.floor((elapsed-revealStart)/step)+1));
   for(const s of slots.filter(s=>!s.gold)){
     const c=cardTiles[s.slot];if(!c)continue;
     c.querySelector('.t2-card-name').textContent=slotDisplayName(s);
     c.classList.toggle('flip',s.order<revealed);
     c.classList.toggle('empty',slotIsEmpty(s)&&s.order<revealed);
   }
   if(gold&&cardTiles[target]){
     const card=cardTiles[target];card.classList.remove('flip');
     const shake=elapsed>=duration-3.5;
     card.classList.toggle('final-shake',shake);
     card.classList.toggle('shake-hard',shake&&elapsed>=duration-1.65);
     if(shake)card.classList.remove('gold-selected');
   }
   return;
 }
 // Winner is revealed only after the draw duration; 30 second claim follows.
 for(const s of slots.filter(s=>!s.gold)){
   const c=cardTiles[s.slot];if(c){c.querySelector('.t2-card-name').textContent=slotDisplayName(s);c.classList.add('flip');c.classList.toggle('empty',slotIsEmpty(s))}
 }
 if(gold&&cardTiles[target]){
   const c=cardTiles[target];c.classList.remove('final-shake','shake-hard','gold-hopping','gold-selected');c.classList.add('gold','flip');
   c.querySelector('.t2-card-name').textContent=data.winner||gold.name||'WINNER';
   if(c.querySelector('img').getAttribute('src')!==cardGold)c.querySelector('img').src=cardGold;
 }
 if(phase==='claimed'){
   setBanner('WINNER CONFIRMED!','LOCKING ALL CARDS…',true);if(!sparked)particles();return;
 }
 if(phase==='unclaimed'){
   setBanner('WINNER DID NOT RESPOND','ADMIN: PRESS DRAW WINNER TO DRAW AGAIN',true);return;
 }
 particles();const remaining=Math.max(0,Math.ceil(end+Number(data.claim_seconds||30)-t));
 setClaimBanner(data.winner,remaining,data.claim_seconds||30);
}

let data=null,offset=0,seenRound=-1,lastPhase='',sparked=false,lastPoll=0;
// TALK2ME ORIGINAL STREAM SOUND EFFECTS (synthesized locally; no music or external audio files)
function createTalk2MeSoundFX(){
 let context=null, master=null, noiseBuffer=null, enable=true, volume=.42;
 const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
 function getContext(){
   if(!context){
     const AC=window.AudioContext||window.webkitAudioContext;
     if(!AC)return null;
     context=new AC();master=context.createGain();master.gain.value=volume;
     const limiter=context.createDynamicsCompressor();limiter.threshold.value=-12;limiter.knee.value=9;limiter.ratio.value=9;limiter.attack.value=.004;limiter.release.value=.18;
     master.connect(limiter);limiter.connect(context.destination);
     noiseBuffer=context.createBuffer(1,Math.round(context.sampleRate*.52),context.sampleRate);
     const samples=noiseBuffer.getChannelData(0);
     for(let i=0;i<samples.length;i++)samples[i]=Math.random()*2-1;
   }
   if(context.state==='suspended')context.resume().catch(()=>{});
   return context;
 }
 function setVolume(percent){const next=clamp(Number(percent)||0,0,100)/100;if(volume===next)return;volume=next;if(master)master.gain.setTargetAtTime(enable?volume:0,context.currentTime,.04)}
 function setEnabled(value){const next=Boolean(value);if(next===enable)return;enable=next;if(master)master.gain.setTargetAtTime(enable?volume:0,context.currentTime,.03)}
 function unlock(){if(!enable)return;getContext()}
 function panNode(ctx,pan){if(!ctx.createStereoPanner)return master;const p=ctx.createStereoPanner();p.pan.value=clamp(pan,-.65,.65);p.connect(master);return p}
 function tone(hz,sec=.12,type='sine',gain=.14,delay=0,endHz=null,pan=0){
   if(!enable)return;const ctx=getContext();if(!ctx)return;
   let now=ctx.currentTime+Math.max(0,delay),end=now+Math.max(.025,sec);
   const osc=ctx.createOscillator(),amp=ctx.createGain(),target=panNode(ctx,pan);
   osc.type=type;osc.frequency.setValueAtTime(Math.max(40,hz),now);
   if(endHz&&endHz>0)osc.frequency.exponentialRampToValueAtTime(Math.max(40,endHz),end);
   amp.gain.setValueAtTime(.0001,now);amp.gain.exponentialRampToValueAtTime(Math.max(.0002,gain),now+.007);
   amp.gain.exponentialRampToValueAtTime(.0001,end);
   osc.connect(amp);amp.connect(target);osc.start(now);osc.stop(end+.015);
 }
 function noise(sec=.11,gain=.08,delay=0,filterHz=2000,pan=0){
   if(!enable)return;const ctx=getContext();if(!ctx||!noiseBuffer)return;
   const now=ctx.currentTime+Math.max(0,delay),end=now+Math.min(.5,Math.max(.025,sec));
   const source=ctx.createBufferSource(),filter=ctx.createBiquadFilter(),amp=ctx.createGain(),target=panNode(ctx,pan);
   source.buffer=noiseBuffer;filter.type='highpass';filter.frequency.value=filterHz;
   amp.gain.setValueAtTime(.0001,now);amp.gain.exponentialRampToValueAtTime(Math.max(.0002,gain),now+.006);amp.gain.exponentialRampToValueAtTime(.0001,end);
   source.connect(filter);filter.connect(amp);amp.connect(target);source.start(now);source.stop(end+.01);
 }
 function play(kind,slot=0){
  if(!enable||volume<=0)return;
  const position=((slot%4)-1.5)*.22;
  switch(kind){
    case 'countdown':tone(430,.10,'triangle',.075,0,310);tone(860,.055,'sine',.035);break;
    case 'hop':tone(760+(slot%8)*55,.15,'triangle',.12,0,440+(slot%8)*42,position);tone(1680+(slot%8)*66,.07,'sine',.065,0,null,position);noise(.035,.042,0,3500,position);break;
    case 'selected':tone(523,.34,'triangle',.09);tone(659,.4,'sine',.095,.08);tone(784,.56,'triangle',.12,.18);noise(.13,.038,.08,5000);break;
    case 'empty':tone(350,.08,'sine',.03);noise(.08,.015,0,1200);break;
    case 'flip':tone(870,.13,'sine',.035,0,290,position);noise(.18,.045,0,1450,position);tone(480,.17,'triangle',.035,.08,680,position);break;
    case 'open':tone(185,.16,'triangle',.12,0,83,position);tone(625,.105,'square',.045,.025,290,position);noise(.16,.075,0,1100,position);tone(1090,.20,'sine',.052,.12,780,position);break;
    case 'shake':tone(90,.16,'sawtooth',.065,0,60);noise(.14,.07,0,750);break;
    case 'shake-hard':tone(74,.16,'sawtooth',.09,0,45);noise(.15,.11,0,650);tone(180,.09,'square',.032);break;
    case 'win':
      noise(.42,.10,0,2800);tone(392,.20,'triangle',.075);tone(523,.32,'triangle',.105,.13);tone(659,.35,'triangle',.13,.28);tone(784,.53,'sine',.15,.48);tone(1047,.88,'sine',.17,.72);
      [0,.1,.23,.37,.51,.67,.84].forEach((d,i)=>tone(1230+(i%4)*180,.22,'sine',.04,d));break;
    case 'claim-tick':tone(560,.09,'sine',.065,0,490);break;
    case 'claimed':tone(659,.22,'sine',.12);tone(988,.55,'triangle',.14,.14);break;
    case 'unclaimed':tone(350,.24,'triangle',.095,0,240);tone(260,.42,'triangle',.08,.23,150);break;
  }
 }
 return {play,setVolume,setEnabled,unlock};
}
const sfx=createTalk2MeSoundFX();
let sfxRound=null,sfxPrevious=-Infinity,sfxPhase='collecting';
function syncSfx(serverNow){
 if(!data)return;
 sfx.setEnabled(!demo&&data.sfx_enabled!==false&&data.sfx_enabled!==0);
 sfx.setVolume(data.sfx_volume===undefined?42:data.sfx_volume);
 const round=Number(data.round_number||0),phase=data.phase||'collecting',start=Number(data.started_at||0),duration=Number(data.duration||45);
 const elapsed=serverNow-start;
 if(sfxRound!==round){
   const firstLoad=sfxRound===null;sfxRound=round;
   sfxPrevious=firstLoad?elapsed:-.02;
   sfxPhase=phase;
   if(firstLoad||!start)return;
 }
 if(!start||!round||phase==='collecting'||phase==='cancelled'){sfxPrevious=elapsed;sfxPhase=phase;return}
 const past=sfxPrevious;
 const cross=(time)=>past<time && elapsed>=time && elapsed-time<.85;
 // The OBS source may reconnect mid-reveal: never replay sounds that already happened.
 for(let i=0;i<5;i++)if(cross(i))sfx.play('countdown');
 if(data.reveal_style==='slots'){
   for(let seconds=5;seconds>=1;seconds--)if(cross(duration+30-seconds))sfx.play('claim-tick');
   if(phase!==sfxPhase){if(phase==='claimed')sfx.play('claimed');else if(phase==='unclaimed')sfx.play('unclaimed')}
   sfxPrevious=elapsed;sfxPhase=phase;return;
 }
 const hopMarks=[0,.18,.37,.58,.8,1.05,1.34,1.67,2.04,2.45,2.9,3.42,4.0,4.52];
 const hopSlots=[3,0,6,2,7,1,5,4,0,7,2,6,1,4];
 for(let j=0;j<hopMarks.length;j++)if(cross(5+hopMarks[j]))sfx.play('hop',hopSlots[j]);
 if(cross(10))sfx.play('selected');
 const revealStart=11,revealEnd=Math.max(revealStart+6,duration-4.8),step=(revealEnd-revealStart)/7;
 const regular=(Array.isArray(data.slots)?data.slots:[]).filter(s=>!s.gold);
 for(let i=0;i<7;i++)if(cross(revealStart+i*step)){
   const box=regular.find(x=>x.order===i);sfx.play(box&&slotIsEmpty(box)?'empty':(data.reveal_style==='cards'?'flip':'open'),box?Number(box.slot):i);
 }
 // Only the FINAL gold box rattles. No shake sound at idle or during countdown.
 const shakeStart=duration-3.5;
 for(let at=shakeStart;at<duration-.25;at+=.34)if(cross(at))sfx.play(at>duration-1.7?'shake-hard':'shake');
 if(cross(duration))sfx.play('win');
 for(let seconds=5;seconds>=1;seconds--)if(cross(duration+30-seconds))sfx.play('claim-tick');
 if(phase!==sfxPhase){if(phase==='claimed')sfx.play('claimed');else if(phase==='unclaimed')sfx.play('unclaimed')}
 sfxPrevious=elapsed;sfxPhase=phase;
}

function el(tag,klass,text){const node=document.createElement(tag);if(klass)node.className=klass;if(text!==undefined)node.textContent=text;return node}
function img(cls){const wrap=el('div','crate '+cls);wrap.appendChild(el('img'));return wrap}
for(let i=0;i<8;i++){
 const card=el('div','case unopened');card.dataset.slot=String(i);
 const inside=el('div','inside'),base=img('base'),top=img('lid'),whole=img('full');
 const plate=el('div','nameplate');
 card.append(inside,base,top,whole,plate);board.append(card);cases.push(card)
}
function resetCards(){cases.forEach((c,i)=>{c.className='case unopened';c.style.removeProperty('order');c.querySelector('.nameplate').textContent='';c.querySelectorAll('img').forEach(x=>{if(x.getAttribute('src')!==srcBlue)x.src=srcBlue})});$('flare').replaceChildren();sparked=false}
resetCards();
function particles(){if(sparked)return;sparked=true;for(let i=0;i<65;i++){
 const p=el('i','star');p.style.left=(33+Math.random()*34)+'%';p.style.top=(40+Math.random()*20)+'%';p.style.setProperty('--x',((Math.random()-.5)*1200)+'px');p.style.setProperty('--y',((Math.random()-.5)*760)+'px');$('flare').append(p);setTimeout(()=>p.remove(),1750)
}}
function setBanner(line,hint,gold){
  $('status').textContent=line;
  $('hint').textContent=hint;
  const visible=/^(WINNER:|WINNER CONFIRMED!|WINNER DID NOT RESPOND|ANIMATION NOT AVAILABLE|CONNECTION LOST)/.test(line);
  const claiming=line.startsWith('WINNER:');
  $('banner').classList.toggle('gold',!!gold);
  $('banner').classList.toggle('claiming',claiming);
  $('banner').classList.toggle('urgent',claiming&&Number($('claim-seconds').textContent)<=5);
  $('banner').style.display=visible?'flex':'none';
  $('show').classList.toggle('claim-visible',visible);
}
function setClaimBanner(winner,remaining,claimTotal){
  const secs=Math.max(0,Math.ceil(remaining));
  const total=Math.max(1,Number(claimTotal)||30);
  $('claim-seconds').textContent=String(secs);
  $('claim-fill').style.width=(Math.min(1,secs/total)*100).toFixed(2)+'%';
  setBanner('WINNER: '+String(winner||'').slice(0,36),
    'WRITE IN KICK CHAT TO CLAIM YOUR PRIZE!',true);
  $('banner').classList.toggle('urgent',secs<=5);
}
function tick(){requestAnimationFrame(tick);if(!demo&&Date.now()-lastPoll>8000){document.body.classList.add('live-hidden');document.body.classList.add('awaiting-reveal');if(data)setBanner('CONNECTION LOST','CHECK THE CURRENT OBS LINK',true);return;}if(!data||!data.visible){document.body.classList.add('live-hidden');return}document.body.classList.remove('live-hidden');const logo=$('community-logo');if(data.has_logo){if(!logo.getAttribute('src'))logo.src='/live-logo/'+encodeURIComponent(token);logo.hidden=false}else logo.hidden=true;document.documentElement.style.setProperty('--community-color',data.color||'#018DFF');const t=performance.now()/1000+offset;
 if(!['cases','cards','slots'].includes(data.reveal_style)){document.body.classList.add('awaiting-reveal');setBanner('ANIMATION NOT AVAILABLE','UPDATE GIVEAWAY ENGINE AND REFRESH OBS',true);return;}
 if(data.round_number!==seenRound){seenRound=data.round_number;resetCards();resetCardTiles();resetReel();lastPhase=''}
 setRevealStyle(data.reveal_style);
 syncSfx(t);
 $('prize').textContent=String(data.prize||'LIVE COMMUNITY GIVEAWAY').slice(0,110);
 const phase=data.phase||'collecting',start=Number(data.started_at||0),end=Number(data.ends_at||0),slots=Array.isArray(data.slots)?data.slots:[];
 const elapsed=t-start, duration=Number(data.duration||45),active=start>0&&phase!=='cancelled';
 $('countdown').style.display='none';
 if(activeRevealStyle==='slots'){tickSlotMode(t);return}
 $('heading').querySelector('h1').textContent=activeRevealStyle==='cards'?'EIGHT CARD GIVEAWAY':'EIGHT CASE GIVEAWAY';
 if(activeRevealStyle==='cards'){tickCardMode(t);return}
 if(!active||phase==='collecting'){
   resetIfNeeded('idle');setBanner('WAITING FOR ADMIN TO START', '8 LOCKED CASES');$('sub').textContent='8 CASES · 1 GOLDEN WINNER';return
 }
 if(phase==='unclaimed'){resetIfNeeded('case-unclaimed');setBanner('WINNER DID NOT RESPOND','ADMIN: PRESS DRAW WINNER TO DRAW AGAIN',true);$('sub').textContent='30-SECOND RESPONSE WINDOW EXPIRED';return;}
 if(phase==='claimed'&&data.claimed_at&&t>=Number(data.claimed_at)+3){
   resetIfNeeded('closed');setBanner('PRIZE CLAIMED · GIVEAWAY COMPLETE','ALL CASES LOCKED');$('sub').textContent='WINNER CONFIRMED IN CHAT';return
 }
 if(phase==='claimed'&&data.claimed_at&&t<Number(data.claimed_at)+3){
   setBanner('WINNER CONFIRMED!','LOCKING ALL CASES…',true)
 }
 if(t<end){
   const gold=slots.find(s=>s.gold),target=gold?Number(gold.slot):0;
   const setGoldCase=(slot,mode)=>{cases.forEach((c,i)=>{
     const selected=i===slot;c.classList.toggle('gold',selected);
     c.classList.toggle('gold-hopping',selected&&mode==='hop');
     c.classList.toggle('gold-selected',selected&&mode==='selected');
     c.classList.remove('final-shake','shake-hard');
     const wanted=selected?srcGold:srcBlue;
     c.querySelectorAll('img').forEach(x=>{if(x.getAttribute('src')!==wanted)x.src=wanted});
   })};
   if(elapsed<5){
     resetIfNeeded('countdown');setGoldCase(-1,'');
     $('countdown').style.display='block';$('countdown').textContent=String(Math.max(1,Math.ceil(5-elapsed)));
     setBanner('DRAW STARTING','GET READY');return
   }
   if(elapsed<10){
     // Golden color hops across the CLOSED boxes, slows down and lands on the server-picked target.
     const hopMarks=[0,.18,.37,.58,.8,1.05,1.34,1.67,2.04,2.45,2.9,3.42,4.0,4.52,5];
     const cycle=[3,0,6,2,7,1,5,4,0,7,2,6,1,4,target];
     const h=elapsed-5;let j=0;while(j<hopMarks.length-1&&h>=hopMarks[j+1])j++;
     setGoldCase(cycle[j],'hop');
     setBanner('GOLDEN CASE SELECTION','THE GOLDEN LIGHT IS MOVING');return
   }
   setGoldCase(target,'selected');
   const revealStart=11;
   if(elapsed<revealStart){setBanner('GOLDEN CASE SELECTED','GET READY FOR CASE OPENING');return}
   const nonGold=slots.filter(s=>!s.gold),shakeStart=duration-3.5;
   const revealEnd=Math.max(revealStart+6,duration-4.8),step=(revealEnd-revealStart)/7;
   const revealed=Math.min(7,Math.max(0,Math.floor((elapsed-revealStart)/step)+1));
   for(const s of nonGold){const c=cases[s.slot];if(!c)continue;
     const opened=s.order<revealed;c.classList.toggle('open',opened);c.classList.toggle('unopened',!opened);
     c.querySelector('.nameplate').textContent=slotDisplayName(s);
     c.classList.toggle('empty',slotIsEmpty(s)&&opened);
   }
   if(gold&&cases[target]){
     const c=cases[target];c.classList.remove('open','gold-hopping');c.classList.add('unopened');
     const shaking=elapsed>=shakeStart;
     c.classList.toggle('final-shake',shaking);
     c.classList.toggle('shake-hard',shaking&&elapsed>=duration-1.65);
     if(shaking)c.classList.remove('gold-selected');
   }
   if(elapsed>=shakeStart){setBanner('GOLDEN CASE FINALE','FINAL SHAKE BEFORE WINNER REVEAL',true)}
   else if(revealed>=6){setBanner('TOP 2','FINAL CASE STILL LOCKED',true)}
   else{setBanner('OPENING CASES','NAMES REVEAL ONE AT A TIME')}
   return
 }
 // Final reveal, followed by 30-second claim window.
 for(const s of slots.filter(x=>!x.gold)){
   const c=cases[s.slot];if(!c)continue;c.classList.add('open');c.classList.remove('unopened');
   c.querySelector('.nameplate').textContent=slotDisplayName(s);c.classList.toggle('empty',slotIsEmpty(s));
 }
 const gold=slots.find(s=>s.gold);
 if(gold&&cases[gold.slot]){const c=cases[gold.slot];c.classList.add('gold','open');c.classList.remove('unopened','final-shake','shake-hard','gold-selected','gold-hopping');
   c.querySelectorAll('img').forEach(x=>{if(x.getAttribute('src')!==srcGold)x.src=srcGold});c.querySelector('.nameplate').textContent=data.winner||gold.name||'WINNER'
 }
 if(phase==='claimed'){
   setBanner('WINNER CONFIRMED!','CLOSING THE CASES…',true);if(!sparked)particles();return
 }
 if(phase==='unclaimed'){
   setBanner('WINNER DID NOT RESPOND','ADMIN: PRESS DRAW WINNER TO DRAW AGAIN',true);$('sub').textContent='30-SECOND RESPONSE WINDOW EXPIRED';return
 }
 particles();const remaining=Math.max(0,Math.ceil(end+Number(data.claim_seconds||30)-t));
 setClaimBanner(data.winner,remaining,data.claim_seconds||30);
 $('sub').textContent='30-SECOND CLAIM WINDOW · THE WINNER MUST RESPOND';
 }
 function resetIfNeeded(key){if(lastPhase===key)return;lastPhase=key;resetCards();resetCardTiles()}
 let polling=false;
 async function poll(){if(demo||polling)return;polling=true;
   try{const url='/public/live-reveal/'+encodeURIComponent(token);const r=await fetch(url,{credentials:'omit',cache:'no-store'});if(!r.ok)throw Error('API unavailable: '+r.status);const val=await r.json();if(val.reveal_build!==revealBuild)throw Error('Overlay version mismatch');const clock=Number(val.server_time)-performance.now()/1000;offset=data?offset+Math.max(-.08,Math.min(.08,clock-offset))*.25:clock;data=val;lastPoll=Date.now()}catch(e){if(Date.now()-lastPoll>8000){setBanner('CONNECTION LOST','CHECK YOUR OBS BROWSER SOURCE');}}finally{polling=false;}
 }
 if(demo){const began=Date.now()/1000+3;const demoStyle=['cards','slots'].includes(params.get('style'))?params.get('style'):'cases';data={reveal_style:demoStyle,round_number:1,phase:'running',duration:45,started_at:began,ends_at:began+45,claim_seconds:30,prize:'COMMUNITY MERCH',reel_names:['NINA','MAX','KICKKING','LUCAS','PLAYER24','MIRA','ZABAJABA'],slots:[
   {slot:0,order:2,name:'NINA',gold:false},{slot:1,order:6,name:'MAX',gold:false},{slot:2,order:0,name:'KICKKING',gold:false},{slot:3,order:4,name:'LUCAS',gold:false},{slot:4,order:3,name:'PLAYER24',gold:false},{slot:5,order:1,name:'MIRA',gold:false},{slot:6,order:5,name:'ZABAJABA',gold:false},{slot:7,order:7,name:null,gold:true}
 ],winner:null};offset=Date.now()/1000-performance.now()/1000;setInterval(()=>{if(Date.now()/1000>=data.ends_at-5)data.reel_stop_name='MIRA';if(Date.now()/1000>=data.ends_at)data.winner='MIRA'},250)}
 else {poll();setInterval(poll,700)}
 requestAnimationFrame(tick);
})();
