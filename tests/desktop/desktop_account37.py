from radar.portfolio import plans
from tests.support.desktop_kit import run


def configure(win):
    c = win.bridge.core
    item = plans.request(c, "draft19", dict(code="600036", strategy="自定义"))["plan"]
    item.update(
        zoneLow=41.5,
        zoneHigh=42,
        entry=41.8,
        target=46,
        stop=40,
        days=5,
        confirm="复盘样例",
        risks="波动",
    )
    plans.request(c, "savePlan19", dict(plan=item))


run(
    "account37",
    r"""
await open('account37');
check(visible().includes('期初资金'),'empty');
await act('sample');check(visible().includes('待入账'),'preview');
await shot('preview');
await submit('confirm');check(q('.sr-alert').innerText.includes('确认'),'explicit');
enter('confirm',true);await submit('confirm');
check(visible().includes('151,432.32')&&visible().includes('840.90'),'balance');
await shot('summary');
await act('tab','flow');await act('detail',0);await shot('detail');
await act('tab','daily');await act('period','quarter');check(visible().includes('2025 Q4'),'quarter');
await act('period','daily');await shot('daily');
await act('tab','plans');await act('ask');await shot('plans');
// A delayed lock response must not be treated as an unlocked or a failed plan.
const original=RadarUI.call;
let locks=0;
RadarUI.call=async (...args)=>{
  const result=await original(...args);
  if(args[0]==='lock37'){locks++;await delay(200);}
  return result;
};
try{await act('seal');}finally{RadarUI.call=original;}
check(locks===1&&!q('main [data-do=seal]')&&visible().includes('有效'),'sealed');
const saved=()=>all('main [data-do=release]');
check(saved().length===1,'one active lock');
const version=saved()[0].dataset.value;
await act('refresh');
check(version&&saved().length===1&&saved()[0].dataset.value===version&&visible().includes('有效'),'saved lock');
await act('tab','import');await act('sample');
check(visible().includes('没有可写入')&&!q('form[data-submit=confirm]'),'duplicate');
await act('cancel');enter('amount','2000');await submit('manual');
enter('confirm',true);await submit('confirm');
check(visible().includes('153,432.32'),'cash');
await act('tab','batches');await act('remove',2);await act('undo');
check(visible().includes('已撤回'),'undo');await shot('batches');
await open('cockpit35');check(visible().includes('累计 10 笔'),'connected');
""",
    configure=configure,
)
