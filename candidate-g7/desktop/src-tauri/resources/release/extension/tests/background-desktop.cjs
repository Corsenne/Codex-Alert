'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../background.js'),'utf8');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function harness(legacy={}) {
  const store={...legacy},handlers={},notifications=[],posts=[],badgeText=[],removedKeys=[],soundMessages=[];
  const tabRecords=new Map([
    [1,{id:1,windowId:9,url:'https://chatgpt.com/c/abcdefghij',title:'Chat A',active:false}],
    [2,{id:2,windowId:9,url:'https://chatgpt.com/c/xyzxyzxyz1',title:'Chat B',active:false}],
    [3,{id:3,windowId:9,url:'https://chatgpt.com/c/aabbccddzz',title:'Chat C',active:false}]
  ]);
  let desktopOnline=true,port=null,focused=false;
  function getStore(arg) {
    if(typeof arg==='string')return {[arg]:store[arg]};
    if(Array.isArray(arg))return Object.fromEntries(arg.map(k=>[k,store[k]]));
    return Object.assign({},arg,store);
  }
  const chrome={
    runtime:{onInstalled:{addListener:f=>handlers.installed=f},onStartup:{addListener:f=>handlers.startup=f},
      onMessage:{addListener:f=>handlers.message=f},getURL:p=>'chrome-extension://mock/'+p,
      getContexts:async()=>[{documentUrl:'chrome-extension://mock/offscreen.html'}],
      sendMessage:async msg=>{soundMessages.push(msg);return {ok:true};},
      connectNative:()=>{
        if(!desktopOnline)throw Error('Native host not found');
        const x={onMessage:{addListener:f=>x.message=f},onDisconnect:{addListener:f=>x.disconnected=f},
          postMessage:msg=>{posts.push(msg);queueMicrotask(()=>x.message({type:'delivery.ack',eventId:msg.event.eventId,ok:true}));},
          disconnect:()=>{}};
        port=x;return x;
      }},
    storage:{local:{get:async arg=>getStore(arg),set:async data=>Object.assign(store,data),
      remove:async keys=>{removedKeys.push(...keys);for(const k of keys)delete store[k];}}},
    action:{setBadgeText:async v=>badgeText.push(v.text),setBadgeBackgroundColor:async()=>{},setTitle:async()=>{}},
    notifications:{create:async(id,opts)=>{notifications.push({id,opts});return id;},clear:async()=>{},
      getPermissionLevel:async()=> 'granted',onClicked:{addListener:f=>handlers.notificationClicked=f}},
    offscreen:{createDocument:async()=>{}},
    tabs:{onActivated:{addListener:f=>handlers.activated=f},onUpdated:{addListener:f=>handlers.updated=f},
      get:async id=>({...tabRecords.get(id)}),query:async({windowId})=>[...tabRecords.values()].filter(t=>t.windowId===windowId&&t.active),
      update:async(id,update)=>{for(const t of tabRecords.values())if(t.windowId===tabRecords.get(id).windowId&&update.active)t.active=false;
        Object.assign(tabRecords.get(id),update);},create:async opts=>{handlers.createdTab=opts;}},
    windows:{WINDOW_ID_NONE:-1,onFocusChanged:{addListener:f=>handlers.focusChanged=f},
      get:async()=>({focused,state:'normal'}),update:async()=>{focused=true;}}
  };
  let counter=0;
  const ctx={chrome,crypto:{randomUUID:()=>`00000000-0000-4000-8000-${String(++counter).padStart(12,'0')}`},
    URL,Map,Date,console,String,Number,Object,Promise,Set,setTimeout,clearTimeout};
  vm.runInNewContext(source,ctx);
  const send=(msg,sender={})=>new Promise((resolve,reject)=>{
    if(handlers.message(msg,sender,resolve)!==true)reject(Error('async listener expected'));
  });
  const sender=(tabId,doc)=>({tab:{...tabRecords.get(tabId)},documentId:doc});
  const complete=(tabId,cycleId,docId,chatTitle)=>send({type:'COMPLETE',cycleId,chatTitle},sender(tabId,docId));
  const status=()=>send({type:'GET_STATUS'});
  const activate=(id,focus=true)=>{
    focused=focus;
    for(const x of tabRecords.values())if(x.windowId===9)x.active=false;
    tabRecords.get(id).active=true;
    handlers.activated({tabId:id,windowId:9});
  };
  return {store,handlers,notifications,posts,badgeText,removedKeys,soundMessages,tabRecords,
    send,complete,status,sender,activate,windowFocus:(focus)=>{focused=focus;handlers.focusChanged(focus?9:-1);},
    updateTab:(id,url)=>{tabRecords.get(id).url=url;handlers.updated(id,{url},{...tabRecords.get(id)});},
    offline:()=>{desktopOnline=false;if(port)port.disconnected();},
    nativeOpen:id=>port.message({type:'notification.open',eventId:id})};
}
(async()=>{
  const h=harness({events:[{eventId:'00000000-0000-4000-8000-000000001234',tabId:3,
      conversationUrl:'https://chatgpt.com/c/aabbccddzz',read:false}],
    completedCount:999,lastEvent:{status:'old'},lastCompletion:{status:'old'},sound:true,onlyWhenAway:true});
  let s=await h.status();
  assert.equal(s.hasUnread,true,'legacy unread must migrate');
  assert.equal(h.store.events,undefined,'old history removed');
  assert.equal(h.store.completedCount,undefined,'old total removed');
  assert.equal(h.store.sound,undefined,'old sound toggle removed');
  assert.equal(h.badgeText.at(-1),'●','badge shows presence, not count');
  h.activate(3);await wait(20);
  assert.equal((await h.status()).hasUnread,false,'legacy unseen chat clears when opened');
  assert.equal(h.badgeText.at(-1),'');
  await h.complete(1,'cycleA','docA','JARVIS Stage 4 - ChatGPT');
  await h.complete(2,'cycleB','docB','IAMO audit');
  s=await h.status();
  assert.equal(s.hasUnread,true);assert.equal(h.store.pendingChats.length,2);
  assert.equal(h.badgeText.at(-1),'●','two chats still show only the dot');
  assert.equal(h.posts.length,2);
  assert.equal(h.posts[0].soundId,'holo');assert.equal(h.posts[0].event.chatTitle,'JARVIS Stage 4');
  assert.equal(h.notifications.length,0);
  await h.complete(2,'cycleB','docB','IAMO audit');
  assert.equal(h.posts.length,2,'same cycle suppressed');
  // Completing another response in the same chat replaces the pending marker.
  await h.complete(2,'cycleB2','docB','IAMO audit');
  assert.equal(h.store.pendingChats.length,2,'no history / count per repeated completion');
  h.activate(1);await wait(20);
  assert.equal(h.store.pendingChats.length,1,'opening Chat A clears only A');
  assert.equal(h.store.pendingChats[0].tabId,2,'Chat B remains unseen');
  h.windowFocus(false);
  h.activate(2,false);await wait(20);
  assert.equal(h.store.pendingChats.length,1,'activation in unfocused Chrome must not mark read');
  h.windowFocus(true);await wait(20);
  assert.equal(h.store.pendingChats.length,0,'returning focus to Chat B clears remaining unread');
  assert.equal(h.badgeText.at(-1),'');
  await h.complete(1,'cycleA2','docA','JARVIS Stage 4');
  const id=h.posts.at(-1).event.eventId;
  h.nativeOpen(id);await wait(20);
  assert.equal(h.handlers.createdTab,undefined,'native click focuses existing tab');
  assert.equal(h.store.pendingChats.length,0);
  await h.send({type:'PREVIEW_SOUND',soundId:'soft'});
  assert.equal(h.soundMessages.at(-1).soundId,'soft','audio preview follows choice');
  await h.send({type:'PREVIEW_SOUND',soundId:'pulse'});
  assert.equal(h.soundMessages.at(-1).soundId,'pulse');
  await h.complete(2,'cycleB3','docB','new sound');
  await h.send({type:'UNKNOWN_TEST'}).then(x=>assert.equal(x.ok,false));
  await h.send({type:'PREVIEW_SOUND',soundId:'invalid'});
  assert.equal(h.soundMessages.at(-1).soundId,'holo','unexpected sound uses safe default');
  h.offline();
  await h.complete(1,'cycleA3','docC','Fallback chat');
  assert.equal(h.notifications.length,1,'Chrome fallback preserved');
  assert.equal(h.soundMessages.at(-1).type,'PLAY_SOUND','fallback audio played');
  h.handlers.notificationClicked(h.notifications[0].id);await wait(30);
  assert.equal(h.store.pendingChats.some(p=>p.tabId===1),false,'Chrome notification click marks Chat A as read');
  const disabled=harness({enabled:false});
  await disabled.complete(1,'disabled','docD','Disabled');
  assert.equal(disabled.posts.length,0);assert.equal(disabled.store.pendingChats.length,0);
  assert.equal(Object.keys(h.store).includes('lastEvent'),false,'no diagnostic event storage');
  assert.equal(Object.keys(h.store).includes('completedCount'),false,'no cumulative count storage');
  console.log('PASS background Lite: migration, multi-chat boolean, auto-read, focus, native ACK, sound selection, fallback, no history');
})().catch(e=>{console.error(e);process.exitCode=1;});
