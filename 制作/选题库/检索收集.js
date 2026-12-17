// 运行于带公开网页搜索的 Codex 会话。只向搜索服务发公开词，不发本地标题、名单原档或账号信息。
// 不落原始搜索结果。只传标题首句、作品网址及其页面明确标注的发布时间。
(async function collectPublicIndex(batch,run,web,options={}){
  const prefix='python -B 制作/选题.py ';
  const call=async(cmd,network=false,partial=false)=>{
    const r=await run({cmd,max_output_tokens:5000},network);
    if(r.exit_code!==0&&!(partial&&r.exit_code===2&&r.output.includes('参考批次')))throw Error('请检查批次与检索清单。'+r.output.slice(-260));
    return r.output;
  };
  if(batch===null){
    const days=options.days??14;
    if(!Number.isInteger(days)||days<1||days>90)throw Error('请检查时间窗');
    const output=await call(prefix+'collect --days '+days,true,true);
    batch=output.match(/参考批次 (\d{8}-\d{6})/)?.[1];
  }
  if(!/^\d{8}-\d{6}$/.test(batch))throw Error('批次编号不符');
  const plan=JSON.parse(await call(prefix+'search-plan '+batch));
  const groups=[];
  for(const job of plan){
    const result={id:job.id,rows:[],read:0,hasReplies:[]};
    groups.push(result);
    let raw;
    try{raw=await web({search_query:[{q:job.q,recency:job.days}],response_length:'long'});}
    catch{result.error='检索不可用';continue}
    if(typeof raw!=='string'||!raw.includes('https://')){result.error='无可读索引';continue}
    for(const block of raw.split(/-{40,}\s*(?:\r?\n|$)/)){
      const s=block.trim(),line=s.split('\n')[0];
      if(!line)continue;
      result.read++;
      const dy=job.platform==='dy';
      const m=dy?line.match(/^(.+?) - 抖音 \(https:\/\/(?:www|jingxuan)\.douyin\.com\/(?:m\/)?video\/(\d{18,20})\/?\)$/):
        line.match(/^(.+?) \(https:\/\/www\.bilibili\.com\/(?:zh-Hans\/)?video\/(BV[A-Za-z0-9]{10})\/?\)$/);
      if(!m)continue;
      if(job.creator&&!s.split(/\s+|\.\.\./).some(x=>x===job.creator+'作者'))continue;
      const dates=Array.from(s.matchAll(dy?/发布时间[：:]\s*(20\d\d-\d\d-\d\d \d\d:\d\d)(?!\d)/g:
        /(?:^|\s)(20\d\d-\d\d-\d\d \d\d:\d\d:\d\d)(?=\s|$)/g),x=>x[1]);
      if(!dates.length||new Set(dates).size!==1)continue;
      let title=m[1].replace(/_哔哩哔哩(?:_bilibili)?.*$/i,'').trim();
      if(dy){
        title=title.split('#')[0].trim().replace(/\s+/g,' ');
        const lead=title.match(/^(.{6,46}?[？。！!?])(?:\s|$|[\u4e00-\u9fff])/u);
        if(lead&&lead[1].length>=15)title=lead[1];
      }
      if(title.length<4||/https?:|微信号|加群|@|(?:\d[\s-]*){9}|(?:sk[-_]|ghp_|github_pat_)[a-z0-9_-]{10}/i.test(title))continue;
      const chars=Array.from(title);
      if(chars.length>58)title=chars.slice(0,57).join('')+'…';
      result.rows.push({title,url:dy?'https://www.douyin.com/video/'+m[2]:'https://www.bilibili.com/video/'+m[2]+'/',
        published:dates[0].replace(' ','T')+(dy?':00':'')+'+08:00'});
      if(dy&&/\n\d+(?:秒|分钟|小时|天|周)前·/.test(s))result.hasReplies.push(result.rows[result.rows.length-1].url);
    }
    if(!result.rows.length)result.error='没有可核日期与作品编号的记录';
  }
  const encoded=encodeURIComponent(JSON.stringify(groups)).replaceAll("'","%27");
  if(encoded.length>190000)throw Error('检索批次过大，请分批导入。');
  let log='批次 '+batch+'\n';
  log+=await call(prefix+'import-search '+batch+" '"+encoded+"'");
  if(options.verify!==false){
    try{log+=await call(prefix+'check-bi '+batch,true)}
    catch(e){log+='未核到更多 B 站原作，保留检索记录。'+e.message+'\n'}
  }
  return log+await call(prefix+'replay '+batch,false,true);
})
