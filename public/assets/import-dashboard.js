(()=>{'use strict';
const root=document.getElementById('import-dashboard');if(!root)return;
const status=document.getElementById('import-live-status');
const previous=new Map();
let timer, busy=false;
async function update(){
 if(busy)return;
 if(document.hidden){timer=setTimeout(update,3000);return;}
 busy=true;
 try{
  const url=new URL('/imports',location.origin);url.searchParams.set('live','1');
  const page=new URL(location.href).searchParams.get('finance_page');if(page)url.searchParams.set('finance_page',page);
  const controller=new AbortController();const deadline=setTimeout(()=>controller.abort(),10000);
  let res;try{res=await fetch(url,{signal:controller.signal,credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}});}finally{clearTimeout(deadline);}
  if(!res.ok||res.redirected)throw Error('status');
  const data=await res.json();if(!data.ok||!data.parts)throw Error('data');
  for(const [key,html] of Object.entries(data.parts)){
   const target=root.querySelector('[data-import-fragment="'+key+'"]');
   if(!target||previous.get(key)===html)continue;
   // Never remove a focused control or open review while the operator is using it.
   if(target.contains(document.activeElement)||target.querySelector('details[open]'))continue;
   target.innerHTML=html;previous.set(key,html);
  }
  status.textContent='زنده · آخرین به‌روزرسانی '+new Date().toLocaleTimeString('fa-IR');
  root.classList.remove('import-stale');
 }catch(e){status.textContent='ارتباط آمار قطع است؛ تلاش مجدد…';root.classList.add('import-stale');}
 finally{busy=false;timer=setTimeout(update,3000);}
}
for(const target of root.querySelectorAll('[data-import-fragment]'))previous.set(target.dataset.importFragment,target.innerHTML);
timer=setTimeout(update,3000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!busy){clearTimeout(timer);update();}});
})();
