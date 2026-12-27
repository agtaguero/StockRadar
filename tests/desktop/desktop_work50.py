"""Operate the new overview cards, paged market and daily screens on an isolated desktop."""

from contextlib import ExitStack
from time import sleep
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import flow_evidence as flow50
from radar.market import inputs as research50
from radar.market import listings as listings50
from radar.market import peer_valuation as value50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import company_profile as dossier50
from tests.support.desktop_kit import offline_libraries, run
from tests.unit.test_cloud50 import SYMBOLS
from tests.unit.test_daily50 import DATE, D, P, S, flow, quote, report, series, snapshot
from tests.unit.test_value50 import valuation

STOCKS = {c: "示例股票" + c for c in SYMBOLS}
STOCKS.update({S: "贵州茅台", P: "平安银行", "600000": "浦发银行", "600010": "包钢股份"})
DEPTH = {
    side: [dict(price=round(10.3 + sign * (i + 1) / 100, 2), qty=1100 * (i + 1)) for i in range(5)]
    for side, sign in (("bids", -1), ("asks", 1))
}
FIGURES = dict(
    revenue=235.4e8,
    parentProfit=15.2e8,
    coreProfit=-0.3e8,
    coreGrowth=-115.7,
    basicEps=0,
    bookPerShare=7.265,
)
PUBLIC = dict(
    names=STOCKS,
    day=DATE,
    complete=True,
    warning="",
    source=listings50.SOURCE,
    profiles={
        **{c: dict(industry="制造业", listed="2010-01-01") for c in SYMBOLS[10:25]},
        **{c: dict(industry="J 金融业", listed="2010-01-01") for c in SYMBOLS[30:80]},
        S: dict(industry="制造业", listed="2001-08-27"),
        P: dict(industry="J 金融业", listed="1991-04-03"),
    },
)


def market(*args):
    return dict(
        snapshot(*(quote(c, name=n) for c, n in STOCKS.items())),
        complete=True,
        source=listings50.SOURCE,
    )


def part(k, c, *_):
    if k == "quote":
        return quote(c, name=STOCKS[c], depth=DEPTH)
    if k == "finance":
        rows = [report(c, **FIGURES)]
        if c == "601208":
            for i in range(1, 12):
                year, quarter = divmod(2026 * 4 + 2 - i, 4)
                period = f"{year}-" + ("03-31", "06-30", "09-30", "12-31")[quarter]
                notice = (
                    f"{year + 1}-03-22"
                    if quarter == 3
                    else f"{year}-" + ("04-25", "07-25", "10-25")[quarter]
                )
                rows.append(
                    report(c, period=period, notice=notice, **dict(FIGURES, revenue=(250 - i) * 1e8))
                )
        return dict(rows=rows, partial=[])
    if k == "company":
        sleep(0.4)  # several independent bridge messages arrive while the query is being typed
        return dict(
            code=c,
            full="沪深示例公司",
            business="测试 <script>坏标题</script>",
            source="示例",
            observed=DATE + " 15:00:00",
            industry="食品饮料",
        )
    if k == "news":
        return dict(
            code=c,
            time=DATE + " 15:00:00",
            rows=[
                dict(
                    code=c,
                    date=DATE,
                    at=DATE + " 14:00:00",
                    source="东方财富 · AN202612111832628858",
                    title="演示公告 <img src=x>",
                    kind="公司公告",
                )
            ],
        )
    if k == "stock":
        return [flow(c)]
    if k == "bars":
        return series()
    raise feeds.FeedError("本项暂时无法连接")


with ExitStack() as stack:
    browser = stack.enter_context(patch("PySide6.QtGui.QDesktopServices"))
    browser.openUrl.return_value = True
    for m in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", return_value=D))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network")))
    stack.enter_context(patch.object(flow50, "_batch", return_value=[]))
    stack.enter_context(
        patch.object(
            research50,
            "period_reports",
            side_effect=lambda codes, period: [
                report(c, period=period, notice=period[:4] + "-10-25", profitGrowth=2.3, **FIGURES)
                for c in codes
            ],
        )
    )
    stack.enter_context(patch.object(feeds, "fetch_history", side_effect=lambda *a, **kw: series(n=100)))
    stack.enter_context(patch.object(market50, "discover", return_value=PUBLIC))
    stack.enter_context(patch.object(market50, "fetch", side_effect=market))
    stack.enter_context(patch.object(dossier50, "_part", side_effect=part))
    value_rows = [
        valuation(c, PE_TTM=i + 9, SECURITY_NAME_ABBR=STOCKS[c])
        for i, c in enumerate((P, "600000", "600010", S))
    ]
    stack.enter_context(
        patch.object(value50, "_read", return_value=dict(pages=1, count=4, data=value_rows))
    )
    stack.enter_context(
        patch.object(
            research50,
            "enrich",
            side_effect=lambda codes, *a, **kw: {c: report(c, **FIGURES) for c in codes},
        )
    )
    run(
        "work50",
        r"""
await until(()=>RadarUI.state().workBadge50?.close?.n,'demo review');
const checkSources=label=>check(!q('main').innerHTML.includes('模拟行情'),label+' should only display 示例数据');
await shot('home');checkSources('home');
const chosen=q('#workbench50 [data-v=ideas50] small');
check(chosen.innerText==='入选 短5 波5 长5'&&chosen.scrollWidth<=chosen.clientWidth+1,'true shortlist count fits '+chosen.innerText);
for(const id of ['market50','review50','ideas50','cloud50'])check(q('#workbench50 [data-v="'+id+'"]'),id);
await click('#workbench50 [data-v=review50]');await ready('review50');await shot('demo-review');checkSources('review');
await open('ideas50');
const ideasReport=(await RadarUI.call('review50',{})).report;
const groupPicks=k=>all('.ideas65 [data-kind="'+k+'"] .w50-pick');
for(const k of ['short','swing','long']){
  await act('horizon',k);
  check(visible().includes('示例数据固定在')&&!visible().includes('补算，当时')&&!visible().includes('生成于'),'synthetic date '+k);
  const picks=groupPicks(k),codes=picks.map(el=>el.dataset.value);
  check(codes.length===5&&codes.join()===ideasReport.groups[k].picks.map(p=>p.code).join(),'publication order '+k);
  q('main').scrollTop=0;await shot('demo-'+k);checkSources('ideas '+k);
  check(picks.every(p=>p.getBoundingClientRect().bottom<=q('main').getBoundingClientRect().bottom+2),'first screen '+k);
  const fourth=codes[3];
  picks[3].click();
  await until(()=>q('#ideaCard-'+fourth)===document.activeElement,'focus stock '+k);
  const card=q('#ideaCard-'+fourth);
  check(all('.w50-candidate').length===1&&visible().includes('主要风险'),'demo ideas '+k);
  check(groupPicks(k)[3].innerText.includes(card.querySelector('strong').innerText),'closing price '+k);
  check(card.getBoundingClientRect().top>=q('main').getBoundingClientRect().top-2,'stock visible');
  await act('ideaBack',fourth);
  await until(()=>document.activeElement===groupPicks(k)[3],'focus list '+k);
  if(k==='long'){
    await click('main button[data-do=go][data-value*=codes]');await ready('profile50');
    check(visible().includes('返回每日推荐')&&visible().includes('最近可得资料'),'compare scope');
    check(codes.join()===all('.w50-compare th .w50-name').map(el=>el.dataset.v).join(),'same five in order');
    await shot('compare-picks');await click('.w50-back');await ready('ideas50');
    check(q('main [data-do=horizon].on').dataset.value===k,'same horizon');
  }
  groupPicks(k)[0].click();
  await until(()=>q('#ideaCard-'+codes[0]),'first idea '+k);
  await act('ideaPrice');
  const cue=q('[data-idea-price]');
  check(cue&&((cue.elements.value.value==='')===(k==='long')),'level '+k+' '+cue?.innerText);
  await click('[data-idea-price] [data-a=close]');
}
{
  const root=()=>q('#ideas50View'),cards=()=>all('main .w50-candidate');
  const code=el=>el.querySelector('.w50-name').dataset.v;
  // Build a synthetic stack to keep exercising old reading positions with reordered or missing peers.
  const original=[];
  for(const [i,p] of ideasReport.groups.long.picks.entries()){
    groupPicks('long')[i].click();await until(()=>cards().length===1&&code(cards()[0])===p.code);
    original.push(cards()[0].outerHTML);
  }
  groupPicks('long')[1].click();
  const second=ideasReport.groups.long.picks[1].code;
  await until(()=>cards().length===1&&code(cards()[0])===second);
  cards()[0].outerHTML=original.join('');
  const score=card=>card.querySelector('details summary'),expanded=()=>cards().find(c=>c.querySelector('details[open]'));
  const target=score(cards()[1]);
  target.click();target.focus({preventScroll:true});target.scrollIntoView({block:'center'});
  await delay(90);
  const y=target.getBoundingClientRect().top;
  const reorder=order=>RadarUI.Work50.preserve(root,()=>{
    cards().forEach((item,i)=>{if(i>=order.length)item.remove();else item.outerHTML=original[order[i]];});
  });
  reorder([1,0,2,3,4]);await delay(90);
  check(code(expanded())===second&&score(cards()[0])===document.activeElement,'keyboard follows stock');
  check(Math.abs(score(cards()[0]).getBoundingClientRect().top-y)<7,'stock stays in view');
  await click('main .w50-candidate .w50-name');await ready('profile50');
  await click('.w50-back');await ready('ideas50');
  await until(()=>expanded()&&code(expanded())===second,'return after list order changed');
  check(cards().length===1&&code(cards()[0])===second&&groupPicks('long')[1].dataset.value===second,'actual report order restored');
  cards()[0].outerHTML=original.join('');
  cards()[1].querySelector('details').open=true;
  reorder([0,2,3,4]);check(!expanded(),'missing pick never opens its neighbour');
}
await act('history');check(visible().includes('一个合成收盘日')&&visible().includes('250 个交易日'),'demo horizon');
await act('today');check(q('.w50-candidate')&&visible().includes('示例数据固定在'),'return demo');
await open('profile50',{code:'600519'});await shot('demo-profile');checkSources('profile');
const inspect=async(label)=>{
  const field=q('.w50-field');
  field.scrollIntoView({block:'center'});field.focus();
  const press=key=>field.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key}));
  press('Home');check(field.getAttribute('aria-valuenow')==='1','first '+label);
  press('ArrowRight');check(field.getAttribute('aria-valuenow')==='2','second '+label);
  press('End');check(field.getAttribute('aria-valuenow')===field.getAttribute('aria-valuemax'),'last '+label);
  const rect=field.getBoundingClientRect();
  field.dispatchEvent(new PointerEvent('pointermove',{clientX:rect.left+rect.width/2,bubbles:true}));
  const v=+field.getAttribute('aria-valuenow');
  check(Math.abs(v*2-field.getAttribute('aria-valuemax'))<=2,'pointer '+label);
};
await inspect('daily');
await act('span','minute');
await until(()=>q('.w50-count')?.innerText.includes('240'),'minute graph');
await inspect('intraday');
check(q('#w50-graph .avg')&&visible().includes('累计成交均价'),'known volume');
await shot('minute-demo');
await act('span','d60');
await act('kind','report');await shot('demo-report');
await open('market50');check(q('main tbody tr'),'demo market');checkSources('quotes and hover text');
check(q('#marketRows50 tbody tr').cells[7].innerText!=='—'&&q('[data-quote-sort=volume]'),'volume visible');
await click('[data-market-fields=value]');
check(q('#marketMeta50').innerText.includes('本页报价没有'),'no fake quote extensions');
await click('[data-market-fields=tape]');
await click('main [data-compare50="300308"]');
await click('main [data-compare50="300502"]');
await act('compare');await ready('profile50');
check(visible().includes('横向对照'),'compare');await shot('compare');
check(all('.w50-compare th .w50-name').length===2&&!visible().includes('<button'),'clickable stock names');
await click('.w50-compare th .w50-name');await until(()=>q('.w50-mast')&&visible().includes('300308'),'compare shortcut');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await open('review50');check(!q('.w50-candidate'),'no demo bleed');await shot('empty');
await act('schedule','full');check(q('main [data-do=accept]'),'network opt-in');
await act('accept');check(RadarUI.state().workBadge50.config.network,'auto enabled');
await open('market50');await act('wide');
await until(()=>all('main tbody tr').length===30,'quote page');
check(RadarUI.state().quotes.length<10,'bulk list stays out of the core state');
await shot('market');
await until(()=>RadarUI.state().workBadge50.close?.n,'wait for close');
RadarUI.navigate('home');
await until(()=>q('#homePicks471 [data-a=homeIdea50]'));
check(visible().includes('沪深快照')&&!q('#home471.home-unloaded')&&!q('#footer').innerText.includes('等待数据'),'wide only overview');
check(q('.w50-idea')&&q('#homeHeat471 .w50-name'),'daily leaders and market rows');
await shot('snapshot-home');
for(const [op,term,code] of [['rule','浦发','600000'],['position','BGGF','600010'],['watch','示例股票600002','600002']]){
  const add=q('main [data-a="'+op+'"][data-v=""]');check(add&&!add.disabled,'cached add '+op);
  add.click();await until(()=>q('#overlay [data-stock-input]'));
  field('#overlay [data-stock-input]',term);
  const picker=q('#overlay [data-stock-input]');
  if(op==='position')picker.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
  else await click('.stock-menu [role=option]');
  await until(()=>picker.value===code,'select market row '+term+' '+q('#toast').innerText);
  if(op==='position')check(Number(picker.form.elements.cost.value)===10.3,'cached price for position');
  await click('#overlay [data-a=close]');await until(()=>!q('#overlay form'));
}
check(RadarUI.state().quotes.length<10,'adopt only chosen quotes');
await click('[data-a=homeIdea50][data-v=long]');await ready('ideas50');
check(q('[data-do=horizon].on').dataset.value==='long','right time horizon');
await open('market50');
await act('page','174');check(all('main tbody tr').length===20,'last page');
enter('to','２');await submit('jump');check(q('main [name=to]').value==='2','typed jump');
const jumpInput=q('main [name=to]'),scroll=q('#marketRows50 .tablewrap'),checkBox=q('#marketRows50 input');
checkBox.click();scroll.scrollTop=130;
jumpInput.focus();jumpInput.value='126';
const rawCall=RadarUI.call;
try{
  RadarUI.call=async(op,body)=>{
    const data=await rawCall(op,body);
    if(op==='market50')data.rows[0].price=10.82;
    return data;
  };
  RadarUI.Studio.pages.market50.receive({viewportChanged50:true});
  await until(()=>q('#marketRows50 .w50-price').innerText==='10.82','in-place paint');
  check(checkBox.isConnected&&checkBox.checked&&scroll.scrollTop===130,'tick preserved checkbox and scroll');
  check(document.activeElement===jumpInput&&jumpInput.value==='126','tick preserved draft page number');
}finally{RadarUI.call=rawCall;}
await act('clear');
enter('range50','watch');
await until(()=>visible().includes('当前范围内没有'),'filter watch without leaking demo');
enter('range50','all');await until(()=>all('main tbody tr').length===30);
await act('page','174');
const input=q('main [name=search50]');
input.focus();enter('search50','gzmt');
await until(()=>all('main tbody tr').length===1&&q('main tbody').innerText.includes('贵州茅台'));
check(document.activeElement===input,'search field stable');await shot('matches');
await click('main [data-op=star]');await until(()=>visible().includes('已自选'),'watch saved');
await click('main [data-op=position]');await until(()=>q('form[data-form=position]'));
field('#overlay [name=cost]','9');field('#overlay [name=qty]','500');
await click('#overlay .primary');await until(()=>RadarUI.state().positions.some(p=>p.code==='600519'));
enter('search50','');enter('range50','held');
await until(()=>all('main tbody tr').length===1&&q('main tbody').innerText.includes('贵州茅台')&&q('main [name=range50]').value==='held');
await shot('held');
RadarUI.navigate('market50');
check(!q('#marketRows50 tbody tr'),'do not paint stale rows ahead of a new market query');
await ready('market50');
check(q('main [name=range50]').value==='held','preserve scope across reentry');
RadarUI.navigate('profile50',{code:'000001'});
RadarUI.navigate('profile50',{code:'600519'});
check(!q('.w50-inner'),'do not paint a previous company while switching stocks');
await ready('profile50');
check(visible().includes('贵州茅台'),'newest profile request owns the page');
await act('all');
const lookup=q('main [name=term]');lookup.focus();enter('term','浦发');
await until(()=>!RadarUI.state().jobs.includes('detail50'),'progress');
await delay(400);
check(lookup.isConnected&&lookup.value==='浦发','draft survives section refreshes');
check(all('.w50-level').length===10,'five levels on each side');
await shot('book');
await act('kind','funds');check(visible().includes('本项暂时无法连接'),'degraded data');await shot('funds');
await act('kind','news');
check(!q('.w50-news img')&&!q('.w50-copy script')&&visible().includes('<img src=x>'),'escaped data');
check(q('main [data-do=detailSource]')&&q('main [data-do=sourcePDF]'),'fixed verified links');
await shot('company');
await act('detailSource');await act('sourcePDF');
await act('section','news');await until(()=>!RadarUI.state().jobs.includes('detail50'),'targeted refresh');
await until(()=>q('main [data-do=sourcePDF]'),'public source after refresh');
enter('term','浦发');await submit('lookup');check(visible().includes('浦发银行'),'lookup in full list');
RadarUI.navigate('home');await until(()=>q('#home-position-search'));
const top=q('#query');top.focus();field('#query','payh');
await until(()=>q('#popup [data-a=cached50]'),'global abbreviation');
await click('#popup [data-a=cached50]');await ready('profile50');check(visible().includes('平安银行'),'top lookup');
RadarUI.navigate('home');
check(q('#homeHeat471').innerText.includes('贵州茅台'),'watch list on home');await shot('live-home');
await click('[data-w51=tab][data-id="mine.position"]');
field('#home-position-search','包钢');
await click('[data-home-card=position] [data-choose-home="600010"]');
await until(()=>q('form[data-inline-home] [name=qty]'),'use snapshot in overview');
check(q('form[data-inline-home] [name=code]').value==='600010','correct draft');
await click('[data-cancel-home]');
await until(()=>!RadarUI.state().jobs.includes('close50'),'daily supplement');
await open('review50');await shot('review');check(visible().includes('5,210'),'full close');
await click('[data-more65=breadth] summary');
await act('segment','sectors');
check(visible().includes('J 金融业')&&visible().includes('C 制造业'),'same-day exchange groups');
q('main [data-do=segment]').scrollIntoView({block:'center'});await shot('groups');
await open('ideas50');
for(const k of ['short','swing','long']){
  await act('horizon',k);
  groupPicks(k)[0].click();await until(()=>q('.w50-candidate'),'show '+k);
  check(visible().includes('下一步观察'),'live ideas '+k);
  await shot(k);
  await click('.w50-candidate .w50-evidence summary');
  check(q('.w50-candidate .w50-evidence').innerText.includes('分项尾差'),'score breakdown '+k);
  if(k!=='long')check(!q('.w50-annual'),'only compare financial reports on the long list');
}
await click('.w50-annual summary');
check(q('.w50-annual').innerText.includes('2024-09-30')&&q('.w50-annual').innerText.includes('3 / 3 期'),'same periods on long candidates');
check(q('.w50-annual').innerText.includes('扣非归母净利润')&&q('.w50-annual').innerText.includes('扣除非经常性损益后为负'),'same revisions in annual');
q('.w50-annual').scrollIntoView({block:'center'});await shot('annual');
check(visible().includes('候选跟踪'),'term observations');
await act('history');
await until(()=>visible().includes('120 个交易日')&&visible().includes('观察期'),'history long');
await act('duration','1');
await until(()=>visible().includes('2026-12-15 收盘后届满'),'calendar verified');
check(visible().includes('最近 60')&&visible().includes('未扣费'),'scope and disclaimers');
await shot('performance');
await act('today');check(visible().includes('候选跟踪'),'return to published day');
await act('period','250');check(visible().includes('等待 2027-12-23'),'date in the verified next year');
await act('period','1');check(visible().includes('等待 2026-12-15'),'pending one day');
await act('recalc');await until(()=>!RadarUI.state().jobs.includes('close50'),'recalculate');
await until(()=>all('[name=version50] option').length>=2,'version list');
enter('version50','1');await until(()=>q('[name=version50]')?.value==='1'&&!q('.studio[aria-busy]'));
await shot('revision');
await click('[data-more65=data] summary');
await act('bars');check(visible().includes('仅自选与持仓'),'explicit scope');
q('#main').scrollTop=q('#main').scrollHeight;await shot('supply');
await act('supply','personal');await until(()=>visible().includes('日线新增'),'resumable history');
await until(()=>!RadarUI.state().jobs.includes('close50'),'supplement revision');
await act('bars');await act('supply','next');
await until(()=>q('[data-do="stop50"][data-value="studyBars50"]'),'can stop');
await act('stop50','studyBars50');
await until(()=>!RadarUI.state().jobs.includes('studyBars50')&&visible().includes('已停止'),'cancel download');
await open('review50');
await click('[data-more65=activity] summary');
check(visible().includes('持仓手工修改')&&visible().includes('当日操作'),'personal close');
await click('[data-more65=data] summary');
await act('deep');
check(all('[data-do="collect"]').length===3,'explicit choice of supplements');
q('[data-do="collect"]').scrollIntoView({block:'center'});await shot('fill-options');
await act('collect','values');
await until(()=>visible().includes('行业估值补齐')&&!RadarUI.state().jobs.includes('close50'),'apply valuations');
await until(()=>visible().includes('4 只取得同日估值表'),'same day values counted');
check(visible().includes('只同时有 PE 和 PB'),'quote and same-day valuation coverage shown separately');
await open('profile50',{code:'600519'});await act('kind','report');
check(visible().includes('同行估值 · 测试行业')&&visible().includes('100.0%'),'comparable valuation');
const samples=all('main details').find(x=>x.innerText.includes('查看同行样本'));
check(!!samples,'examples readily available');
samples.open=true;samples.scrollIntoView({block:'center'});await shot('industry-table');
{
  const root=()=>q('#profile50View');
  const input=q('main [name=term]');input.focus();enter('term','查询草稿');
  RadarUI.Work50.preserve(root,()=>{
    samples.insertAdjacentHTML('beforebegin','<details><summary>新增资料</summary></details>');
    samples.open=false;
  });
  check(samples.open&&!samples.previousElementSibling.open,'new panel does not borrow expansion');
  check(input===document.activeElement&&input.value==='查询草稿','focus stays with draft');
}
await open('review50');
await act('deep');await act('collect','reports');
await until(()=>q('[data-do="stop50"][data-value="reports50"]'),'report cancel');
await act('stop50','reports50');
await until(()=>!RadarUI.state().jobs.includes('reports50'),'stopped');
await act('deep');await act('collect','all');
await until(()=>q('[data-do="stop50"][data-value="reports50"]'),'all cancel');
await act('stop50','reports50');
await until(()=>!RadarUI.state().jobs.includes('reports50'),'all stopped');
await click('[data-more65=plan] summary');
await act('schedule','off');
check(!RadarUI.state().workBadge50.config.enabled,'schedule off');
await open('profile50',{code:'600519',kind:'trend'});
const sector=q('main .w50-peers');
check(sector?.innerText.includes('C 制造业')&&sector.innerText.includes('15 家'),'peers excluding stock');
sector.querySelector('details').open=true;
sector.scrollIntoView({block:'end'});await shot('peers');
await click('main .w50-peers [data-do=go]');await ready('market50');
const filter=q('[name=sector50]');
check(filter.value==='C'&&all('#marketRows50 tbody tr').length===16,'industry deep link');
enter('range50','held');
await until(()=>all('#marketRows50 tbody tr').length===1,'intersection of category and holdings');
enter('range50','all');enter('sector50','J');
await until(()=>all('#marketRows50 tbody tr').length===30&&q('#sectorHint50').innerText.includes('51 只'),'switch category');
await shot('industry');
await act('allSectors');
check(!q('[name=sector50]').value&&!q('#sectorHint50').textContent.trim(),'clear sector');
await open('profile50',{code:'688981',kind:'trend'});
check(q('#w50-graph [data-do=section]')&&q('.w50-open-rate'),'empty state with manual controls');
check(!RadarUI.state().workBadge50.autoProfile,'no implied fetching');
await click('main [data-a=position][data-v="688981"]');
await until(()=>q('form[data-form=position] [name=manualCode50]')?.value==='688981','record without fetching');
await click('#overlay [data-a=close]');
await shot('missing-bars');
await open('profile50',{code:'601207',kind:'trend'});
await click('#w50-graph [data-do=section]');
await until(()=>q('#w50-graph .w50-field')&&all('.w50-level').length===10,'manual daily bars');
await open('profile50',{code:'601208',kind:'trend'});
const toggleColumn=async v=>{
  await click('main .w50-open-rate');
  await click('#overlay [data-v="profile.'+v+'"]');
  await until(()=>RadarUI.state().workBadge50.autoProfile===(v==='yes'),'toggle column');
  await click('#overlay [data-a=close]');
};
await toggleColumn('yes');
await until(()=>q('#w50-graph .w50-field')&&all('.w50-level').length===10,'auto bars after close');
check(visible().includes('打开时更新本栏'),'current preference');
await shot('auto-column');
await act('kind','report');
await until(()=>visible().includes('2026-09-30'),'settled finance query');
await click('main .w50-figures summary');
const figures=q('.w50-figures');
check(visible().includes('扣除非经常性损益后为负')&&figures.innerText.includes('-0.30')&&
  figures.innerText.includes('基本每股收益')&&figures.innerText.includes('0.00')&&
  figures.querySelector('[title="23540000000 元"]'),'amounts, conflicting signs and zero disclosures');
figures.scrollIntoView({block:'center'});await shot('figures');
await click('.w50-figures details summary');
check(figures.innerText.includes('2023-12-31')&&figures.innerText.includes('2024-03-22')&&
  figures.querySelectorAll('table').length===3&&figures.innerText.includes('239.00'),'older disclosures in place');
await toggleColumn('no');
await open('profile50',{code:'601209',kind:'trend'});
await delay(950);
check(!q('#w50-graph .w50-field')&&!all('.w50-level').length,'stopped at next ticker');
""",
        prepare=offline_libraries,
        configure=lambda win: win.updater.timer.stop(),
        timeout=120000,
    )
    assert [call.args[0].toString() for call in browser.openUrl.call_args_list] == [
        "https://data.eastmoney.com/notices/detail/600519/AN202612111832628858.html",
        "https://pdf.dfcfw.com/pdf/H2_AN202612111832628858_1.pdf",
    ]
