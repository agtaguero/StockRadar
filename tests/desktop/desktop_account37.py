from radar.portfolio import plans as plan19
from tests.support.desktop_kit import run


def configure(win):
    c = win.bridge.core
    item = plan19.request(c, "draft19", dict(code="600036", strategy="自定义"))["plan"]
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
    plan19.request(c, "savePlan19", dict(plan=item))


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
await act('tab','plans');await click('[data-do=ask]');await shot('plans');
await click('[data-do=seal]');check(visible().includes('有效'),'sealed');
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
