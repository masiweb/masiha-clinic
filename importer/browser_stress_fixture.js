async page => {
 const timelineReader = __TIMELINE_READER__;
 const readCells = __PATIENT_READER__;
 const context = page.context();
 await context.route('**/*', route => route.abort());
 const count = 600;
 const html = '<style>main{height:400px;overflow:auto}.ehr-date-card{content-visibility:auto;contain-intrinsic-size:auto 155px;min-height:155px}</style>'
  + '<table><tr><td>1</td><td><span class="patient-name">Synthetic #A</span><span class="hashtags">#Tag</span></td><td></td><td></td><td>09000000001</td><td></td></tr></table>'
  + '<main><div class="ehrFilterCont"><md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span></div></md-checkbox>'
  + '<md-checkbox><div class="_md-label"><span>نوبت ها</span><b>'+count+'</b></div></md-checkbox></div>'
  + Array.from({length:count}, (_,i)=>'<section class="ehr-date-card"><div class="ehr-date-card-dateLink">1405/09/04</div>'
   + '<div class="content"><div class="ehr-appointment-block"><p>کد نوبت: '+(i+1)+'</p><p>09:00</p></div></div></section>').join('')+'</main>';
 const tabs=[page,await context.newPage()];
 const metrics=[];
 const inspect = async (tab, iterations) => {
  const session=await context.newCDPSession(tab);
  try {
   await session.send('Performance.enable');
   await tab.setContent(html);
   const heap=async()=>Object.fromEntries((await session.send('Performance.getMetrics')).metrics.map(m=>[m.name,m.value])).JSHeapUsedSize;
   await session.send('HeapProfiler.collectGarbage');
   const start=await heap();
   const inline=()=>tab.locator('.ehr-date-card').evaluateAll(cards=>cards.map(c=>c.getAttribute('style')));
   const initialStyles=await inline();
   let peak=start;
   for(let iteration=0;iteration<iterations;iteration++){
    const snapshot=await tab.locator('main').evaluate(timelineReader,iteration%2===0);
    const codes=snapshot.cards.flatMap(c=>c.appointments.map(a=>a.code));
    if(codes.length!==count||new Set(codes).size!==count||codes.at(-1)!==String(count))throw Error('timeline lost cards');
    peak=Math.max(peak,await heap());
   }
   await session.send('HeapProfiler.collectGarbage');
   const end=await heap();
   if(end-start>8*1024*1024||peak-start>32*1024*1024)throw Error('renderer heap regression');
   if((await tab.locator('tr').evaluateAll(readCells))[0][1]!=='Synthetic #A')throw Error('tag contamination');
   const styles=await inline();
   if(JSON.stringify(styles)!==JSON.stringify(initialStyles))
    throw Error('timeline changed inline styles: '+JSON.stringify([initialStyles.at(-1),styles.at(-1)]));
   metrics.push({iterations,cards:count,start,peak,afterGC:end});
  } finally {await session.detach();}
 };
 await Promise.all(tabs.map(tab=>inspect(tab,18)));
 await tabs[1].close();
 if(page.isClosed()||context.pages().length!==1)throw Error('wrong tab closed');
 const replacement=await context.newPage();
 await inspect(replacement,3);
 await replacement.close();
 return {chromium:await page.evaluate(()=>navigator.userAgent), metrics, recovery:'replacement tab verified'};
}
