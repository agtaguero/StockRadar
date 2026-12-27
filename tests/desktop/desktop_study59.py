"""Use the same completed local case through training, restart and review."""

from tests.support.desktop_kit import run


def prepare(path):
    from radar.app import core
    from tests.unit.test_study59 import experiment, statement

    c = core.Core(path)
    try:
        statement(c)
        experiment(c)
    finally:
        c.db.close()


run(
    "study59",
    r"""
await open('challenge59');await shot('start');
await submit('prepare59');await until(()=>q('[data-submit=advance59]'),'preparation');
check(!visible().includes('202')&&!visible().includes('600036'),'hidden');
await shot('trade');
enter('note','观察趋势后试仓');enter('tag','trend');
const id=q('[data-do=buy59]').dataset.value;
enter('size','7');await act('buy59',id);
check(q('main [name=note]').value==='观察趋势后试仓'&&visible().includes('7%'),'persist inputs');
await act('undo59',id);enter('term',id);await submit('search59');
check(all('[data-do=buy59]').length===1,'filter');
await act('buy59',id);await submit('advance59');check(visible().includes('开盘撮合'),'match');
await act('back59');await act('open59',1);check(visible().includes('第 2 /'),'progress');
if(q('[data-do=sell59]'))await act('sell59');
for(let j=0;j<10&&q('[data-submit=advance59]');j++)await submit('advance59');
check(visible().includes('已揭晓')&&visible().includes('观察趋势后试仓'),'trail');
await shot('finish');await act('ledgerTab','curve');await act('retry59');
check(!all('[data-do=buy59]').some(b=>b.dataset.value===id),'new aliases');
await act('back59');await open('habits59');await submit('calc59');
await until(()=>visible().includes('事前计划核对'),'statement');
check(visible().includes('591.42')&&visible().includes('已结算'),'closed');
await shot('review');
enter('source','history');
check(!visible().includes('591.42'),'separated');
await submit('calc59');await until(()=>visible().includes('未成交原因'),'account');
await shot('ledger');
await open('review50');
await click('[data-more65=activity] summary');
await until(()=>q('[data-do=detail59]'),'close');
for(const k of ['watch','holdings','trades']){
 await act('detail59',k);
 q('.s59-personal').scrollIntoView({block:'start'});
 check(visible().includes('收起'),'versioned page');
 await shot('archive-'+k);
}
await act('detail59','hide');
await click('[data-more65=notes] summary');
await click('main [data-do=go][data-value*="habits59"]');await ready('habits59');
""",
    prepare=prepare,
)
