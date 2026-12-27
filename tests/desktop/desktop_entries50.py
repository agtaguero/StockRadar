"""Paste spreadsheet data without a network request, an order or an accidental overwrite."""

from unittest.mock import patch

from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
        market50.save(
            c.db.connection,
            "directory",
            dict(
                names={"000001": "平安银行", "600519": "贵州茅台", "600036": "招商银行"},
                source="示例名录",
                day="2026-12-14",
                complete=False,
            ),
        )
        c.db.watch("600000", "黑名单", "保留")
    finally:
        c.db.close()


SCRIPT = r"""
const state=()=>RadarUI.state();
const errors=[];
window.addEventListener('error',e=>errors.push(e.message));
window.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
const form=()=>q('#entries50'), raw='#rawEntries50';
const actOn=async a=>click('[data-batch50="'+a+'"]');
const start=async p=>{RadarUI.navigate(p);await click('[data-a=bulkPersonal50]');await until(form)};
const preview=async()=>{await actOn('preview');await until(()=>q('.batch-list50'),'preview '+form()?.innerText);};
const extra=()=>form().scrollWidth>form().clientWidth+2||form().closest('.modal').scrollWidth>form().closest('.modal').clientWidth+2;
await until(()=>RadarUI.live()&&q('#home-position-search')&&!state().jobs.includes('cache50'));
await start('star');
check(document.activeElement===q(raw),'focus on text area');
field('#entries50 [name=group]','重点关注');
field(raw,'备注\t证券名称\t证券代码\n留意 <em>现金</em>\t平安银行\t000001\n核对\t名称错误\t600036\n保留\t浦发银行\t600000\n错误\t缺零\t1');
await preview();
check(!q('.batch-list50 em')&&form().innerText.includes('留意 <em>现金</em>'),'note escaped');
check(form().innerText.includes('名称与本地不符')&&form().innerText.includes('已在黑名单')&&q('[data-batch50=save]').innerText.includes('1 只'),'only safe matches selected '+form().innerText);
check(!extra(),'review overflow');
await shot('watch');
await actOn('cancel');
check(!form()&&state().watch.length===1,'cancel');
await start('star');
field('#entries50 [name=group]','重点关注');
field(raw,'000001，600519');await preview();
await click('[data-pick50="600519"]');await actOn('save');
await until(()=>!form()&&state().watch.length===2);
check(state().watch.some(w=>w.group==='重点关注'&&w.code==='000001'),'watch added');
check(state().watch.some(w=>w.group==='黑名单'&&w.note==='保留'),'blacklist preserved');
await start('wallet');
await actOn('header');
check(q(raw).value.includes('每股成本'),'header');
field(raw,'股数\t证券代码\t成本价(元)\n200\t000001\t10.207\n500\t600519\t1385.45\n0\t600036\t10\n100\t600000\t20\n300\t600018\t5.24');
const old=q(raw).value;
await shot('paste');
await preview();
check(!extra(),'held overflow');
check(q('[data-batch50=save]').innerText.includes('2 只'),'only valid lots '+form().innerText);
await actOn('edit');
check(q(raw).value===old,'edit preserves input');
await preview();await actOn('verify');
check(all('[data-pick50]').length===1&&!q('[data-pick50]').checked,'manual check required');
await click('[data-pick50]');await actOn('all');await click('#chooseReady50');
check(q('[data-batch50=save]').innerText.includes('1 只'),'unknown stays selected');
await click('#chooseReady50');
check(q('[data-batch50=save]').innerText.includes('3 只'),'bulk selection');
await shot('positions');
await actOn('save');await until(()=>!form()&&state().positions.length===3);
check(state().positions.some(p=>p.code==='000001'&&p.qty===200&&p.cost===10.207),'exact lot');
check(!state().quotes.length&&visible().includes('3 只待补行情'),'no quotes fabricated');
await start('wallet');field(raw,old);await preview();
check(form().innerText.includes('已有持仓')&&q('[data-batch50=save]').disabled,'no overwrite');
await actOn('edit');field(raw,'代码\t成本价\n600000\t10.08');await actOn('preview');
check(form().querySelector('[role=alert]').innerText.includes('股数'),'missing quantity');
await actOn('cancel');
await start('star');
field(raw,Array.from({length:94},(_,i)=>String(601000+i)).join('\n'));
await preview();
check(all('[data-pick50]').length===30,'pager');
await click('[data-pick50]');await actOn('next');await click('[data-pick50]');await actOn('prev');
check(q('[data-pick50]').checked&&q('[data-batch50=save]').innerText.includes('2 只'),'selections retained');
q(raw).value='601888';await actOn('save');
check(form()?.innerText.includes('预览已失效')&&state().watch.length===2,'stale receipt');
await actOn('cancel');
check(!errors.length,errors.join(','));
"""

with patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network")) as net:
    run("entries50", SCRIPT, prepare=prepare, configure=lambda win: win.updater.timer.stop())
    net.assert_not_called()
