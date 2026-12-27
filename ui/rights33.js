(() => {
  'use strict';
  const {api,e,n,note,btn,go,form,field,line,block,status,submit,pageTable,register,delta,stats,table}=RadarUI.Studio;
  const modes={off:'原始口径',known:'当时已知',published:'按公告重建'};
  const dateFields={notice:'实施公告日',register:'股权登记日',ex:'除权除息日',paid:'现金到账日',listed:'送转可卖日'};
  const amounts={cash:'派息（税前元）',bonus:'送股（股）',transfer:'转增（股）'};
  function editor(x){
    const fields=Object.entries(dateFields).map(([k,label])=>field(k,label,x[k]||'','date',['notice','register','ex'].includes(k)?'required':'')).join('');
    const nums=Object.entries(amounts).map(([k,label])=>field(k,label,x[k]??0,'number','min="0" max="10000" step="0.000001"')).join('');
    const locked=x.version?'readonly':'required';
    return block(x.version?'修订第 '+e(x.version)+' 版':'新增已实施方案',
      form('save','<div class="sr-grid">'+field('code','证券代码',x.code,'text',locked+' pattern="[0-9]{6}"')+
        fields+nums+field('source','公告来源或编号',x.source,'text','maxlength="100" required')+'</div>'+
        line(note('金额和股数均为每 10 股分配额。派息填写到账日，送转填写可卖日。'),btn('cancel','取消')+submit('保存为新版本')),'stack'),
      status('分配基数 · 10 股'));
  }
  register('rights33',{
    load:async(s,p)=>{
      s.data=await api().call('rights33',{code:p.code??s.data?.code??''});
      s.edit=s.pending=s.show=null;s.pages={};
    },
    view(s){
      const d=s.data,schemes=d.rows.filter(a=>a.latest&&!a.void);
      const search=form('search',field('code','股票代码',d.code,'text','placeholder="全部或输入代码" pattern="[0-9]{6}"')+submit('查询')+btn('all','查看全部')+btn('new','新增方案','btn','',false,'plus'));
      const rows=pageTable(s,'items',['证券 / 版本','登记 → 除权','每 10 股派息','送股 / 转增','到账 / 可卖','纳入口径','操作'],d.rows,(r,i)=>[
        '<b>'+e(r.code)+' '+e(r.name)+'</b>'+note('第 '+r.version+' 版 · '+r.source),e(r.register)+note(r.ex),
        n(r.cash,4),n(r.bonus)+' / '+n(r.transfer),e(r.paid||'—')+note(r.listed||'—'),
        status(r.void?'已撤销':!r.latest?'旧版本':r.eligible?'当时已知':'事后补录',r.eligible&&!r.void&&r.latest?'good':'wait')+note('首见 '+r.seen.slice(0,19)),
        btn('show',s.show===i?'收起':'依据','link',i)+(r.latest?btn('edit','修订','link',i):'')+(r.latest&&!r.void?btn('void','撤销','link',i):'')
      ],'还没有已核对的分配方案。可先按代码查询已有资料，或点「新增方案」。');
      const x=d.rows[s.show],v=d.rows[s.pending];
      const drafts=d.drafts.length?block('个股详情中的分红资料',note('来自个股「同步复权资料」或旧版手工记录。核对缺失的日期后保存，才会进入回测。')+
        pageTable(s,'draft',['除权日','来源','派息','送转',''],d.drafts,(r,i)=>[e(r.ex),e(r.source),n(r.cash),n(r.bonus+r.transfer),btn('draft','带入补录','link',i)])):'';
      return line(status(d.demo?'示例库 · 示例数据':'联网库 · 本机记录',d.demo?'wait':'good')+note('保留公告和采集版本，原始行情不会改写。'),
        btn('replay','按当时资料回测','primary')+go('ledger32','查日线版本','btn',{tab:'bars',code:d.code||undefined}))+
        block('分配方案',search,status(schemes.length+' 项有效 · '+d.rows.length+' 个版本'),'sr-tint')+
        (s.edit?editor(s.edit):'')+
        (v?block('确认撤销 '+v.code+' · '+v.ex, note('会增加一条撤销记录，保留旧版来源及历史报告。'),btn('cancel','取消')+btn('confirm','确认撤销','primary')):'')+
        (x?block('第 '+x.version+' 版 · '+x.code+' · '+x.source,line(Object.entries(dateFields).map(([k,t])=>status(t+' '+(x[k]||'—'))).join(''))+note('首次入库 '+x.seen+'。除权当日 09:25 之后补录的版本只能用于事后重建。')):'')+
        block('权益记录',rows)+drafts+
        note('历史池回测按前一交易日收盘持股登记，现金到账前列为应收，送转股份到可卖日解冻。未核实的旧方案请先补录。');
    },
    async action(s,key,v){
      const a=s.data.rows[v];
      if(key==='show'){s.show=s.show===Number(v)?null:Number(v);return;}
      if(key==='replay'){
        const p=await api().call('replay32');if(api().here()==='rights33')api().navigate('replay32',{draft:{...p.defaults,rights:'known'}});return false;
      }
      if(key==='cancel'){s.edit=s.pending=null;return;}
      if(key==='void'){s.pending=Number(v);s.edit=null;return;}
      if(['edit','new','draft'].includes(key)){
        s.pending=null;s.edit=key==='new'?{code:s.data.code}:key==='draft'?{...s.data.drafts[v],code:s.data.code}:a;return;
      }
      if(key==='save'){
        if(s.edit.version&&(v.ex!==s.edit.ex||v.code!==s.edit.code))throw Error('修订不能更换证券或除权日。如日期有误，请撤销后重新登记。');
        s.data=await api().call('saveRights33',{...v,version:s.edit.version});
      } else if(key==='confirm')s.data=await api().call('voidRights33',s.data.rows[s.pending]);
      else s.data=await api().call('rights33',key==='all'?{}:v);
      s.edit=s.pending=s.show=null;s.pages={};
    }
  });
  RadarUI.rightsDisplay={
    modes,
    picker:p=>line(RadarUI.Studio.select('rights','公司行动',modes,p.rights||'off'),btnLink())+
      note(p.rights==='published'?'事后研究 · 允许使用补录或更正的分红方案。':p.rights==='known'?'按除权日 09:25 前已采集的方案复权，成交使用原价。':'沿用不复权历史口径，不计分红和送转。'),
    report(r){
      const z=r.run.rights;
      if(!z)return '';
      const m=z.rawMetrics;
      return block('权益对照 · '+modes[z.policy],stats([
        ['原始收益',m.filled?delta(m.totalReturn):'—','买入信号 '+z.rawSignals],
        ['调整后收益',r.run.metrics.filled?delta(r.run.metrics.totalReturn):'—','判断变化 '+z.changed+' 条'],
        ['已到账（元）',n(z.credited),'期末应收 '+n(z.receivable)+' 元'],
        ['新增股数',n(z.added,0),'实际享有 '+z.events.length+' 项']
      ])+table(['除权日 / 代码','登记股数','参考价','派息 / 到账','新增 / 可卖','调整成本','止盈止损基价'],
        z.events.map(a=>[e(a.ex)+note(a.code),n(a.qty,0),n(a.reference)+note(a.stale?'沿用旧估值':'原价 '+n(a.prior)),n(a.amount)+note(a.paid||'—'),n(a.added,0)+note(a.listed||'—'),n(a.unitCost,4),n(a.basis)]),
        '没有在登记日持有已纳入方案的证券。')+
        (z.policy==='published'?RadarUI.Studio.warn('本页含事后补录方案，只作重建对照。'):'')+
        `<details><summary>采用 ${z.schemes.length} 个方案，未纳入 ${z.skipped.length} 个版本</summary>${table(['代码','除权日','公告日','入库时间','版本 / 来源','处理'],[...z.schemes,...z.skipped].map(a=>[e(a.code),e(a.ex),e(a.notice),e(a.seen),e(a.version)+' · '+e(a.source),e(a.reason||'采用')]))}</details>`+
        note('派息按税前估算，到账前计入应收。送转不足 1 股的部分舍去，新增股份未解冻时整笔退出顺延。止盈止损基价最低按 0.01 元，实际单位成本单列。'),go('rights33','管理方案'));
    }
  };
  function btnLink(){return '<button type="button" class="link" data-r32="rights">查看分配方案</button>';}
})();
