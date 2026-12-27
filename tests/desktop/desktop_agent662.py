"""Exercise the floating assistant, including the real worker hub and a synthetic SSE route."""

from threading import Event
from unittest.mock import patch

from radar.ai import agent as research_agent
from radar.ai import providers
from tests.support.desktop_kit import offline_libraries, run
from tests.support.planfixture662 import MODEL, Routes, connected, http, stream
from tests.unit.test_tools662 import STRATEGY, SYMBOLS, conclusion, raw

SCRIPT = r"""
const errors=[];
window.addEventListener('error',ev=>errors.push(ev.message));
window.addEventListener('unhandledrejection',ev=>errors.push(String(ev.reason)));
const pane=()=>q('#s51guide').innerText;
const action=async k=>{
  await click('[data-r662="'+k+'"]');
  // A cached result can appear before the bridge releases the editor.
  await until(()=>!q('#r662body[aria-busy=true]'),'ready after '+k);
  if(k==='clear')await until(()=>q('#r662question')?.offsetHeight&&!q('#r662question').disabled,'new question');
  if(k==='preview'||k==='exercise')await until(()=>q('#r662preview [data-r662=start]')?.offsetHeight,'review '+k);
};
const status=()=>RadarUI.call('agent662');
const sec=()=>{
  check(!/fixture-|client_test_662|urn:uuid:|invalid.test|undefined|NaN|\[object Object\]/.test(pane()),'private or invalid output');
  for(const el of all('#s51guide,#r662body,.r662-scroll,.r662-foot,.r662-progress,.r662-presets,.r662-model,.r662-line,.r662-evidence,.r662-values')){
    if(el.clientWidth)check(el.scrollWidth<=el.clientWidth+2,'overflow '+el.className+' '+el.scrollWidth+' / '+el.clientWidth);
  }
  check(!errors.length,errors.join(' | '));
};
await click('#s51launch');
field('#s51ask','保留这行中文');
await action('research');
await until(()=>q('#r662model').innerText.includes('ChatGPT'));
check(!q('#s51ask').offsetHeight&&q('#r662question').offsetHeight,'wrong editor');
await action('idea');
const input=q('#r662question');
check(input.value.includes('成交额'),'preset');
input.focus();input.setSelectionRange(4,6);
for(let i=0;i<40;i++)RadarUI.Guide51.sync();
check(document.activeElement===input&&input.selectionStart===4&&input.selectionEnd===6,'selection replaced');
input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',ctrlKey:true,isComposing:true,bubbles:true}));
check(q('#r662preview').hidden,'IME started a preview');
await action('chat');
check(q('#s51ask').value==='保留这行中文','lost chat text');
await action('research');
check(input===q('#r662question')&&input.value.includes('成交额'),'lost draft');
sec();await shot('editor');
await action('exercise');check(pane().includes('无需登录'),'exercise consent');
await action('start');
await until(()=>q('#r662summary .r662-cite'));
check(pane().includes('演练小结'),'exercise report');
await action('cite');check(q('#r662evE1').open,'citation');
sec();await shot('exercise');
await action('clear');
check(!input.value&&!q('#r662holdings').checked,'scopes persist');
field('#r662question','比较 600519、002463 和 300750，拟定策略后回测，分析数据的局限。');
field('#r662holdings',true);
await action('preview');
check(q('#r662preview').innerText.includes('确认这一次')&&pane().includes('5 轮'),'preview');
check(!(await status()).task,'preview submitted');
await action('edit');
check(q('#r662holdings').checked,'edited scope lost');
field('#r662holdings',false);await action('preview');
check(!q('#r662preview .r662-private'),'stale private data');
sec();await shot('preview');
await action('start');
await until(()=>pane().includes('模型正在选择'));
await action('pause');await until(()=>q('[data-r662=resume]'));
check((await status()).task.status==='paused','pause');
await click('[data-g51=min]');
check(q('#s51launch').innerText.includes('暂停'),'hidden progress');
await open('runtime60');await act('agent662');
check(q('#r662items').childElementCount===0,'premature tool execution');
await action('resume');
await until(()=>q('#r662summary .r662-cite')||q('#r662turn')?.innerText.includes('未完成'),'final citations');
const state=await status();
check(state.task.status==='done'&&state.task.items.length===3,'bad research state '+JSON.stringify(state.task));
check(state.task.usage.reports===4,'unknown usage');
check(q('#r662summary [role=note]')?.innerText.includes('没有覆盖 300750'),'missing comparison warning');
check(q('#r662bar').position===1&&pane().includes('共 4 轮'),'early completion');
await until(()=>q('#runtime60View')&&!q('#runtime60View [data-do=agent662]'),'finished research still marked active');
check(q('#r662summary .r662-cite')&&pane().includes('共 4 轮'),'task refresh replaced the report');
sec();await shot('report');
await action('cite');
check(q('#r662evE3').open&&pane().includes('108508.77'),'backtest detail');
sec();await shot('evidence');
await action('review');check(q('#r662save details').open,'draft details');
field('#r662name','自主研究草案测试');
await action('save');
await until(()=>pane().includes('已另存'));
check((await status()).task.saved,'missing saved rule');
const assistant=q('#s51guide');
Object.assign(assistant.style,{width:'338px',height:'354px'});
await delay(70);sec();await shot('small');
await action('clear');
await action('paper');sec();
check(pane().includes('演示库')&&!q('[data-r662=pausePaper]'),'unexpected authority');
Object.assign(assistant.style,{width:'432px',height:'576px'});
await shot('paper');
await action('research');
field('#r662question','新问题');
await action('preview');await action('start');
await until(()=>pane().includes('模型正在选择'));
await action('stop');
await until(()=>q('[data-r662=clear]'));
check((await status()).task.status==='stopped'&&!q('#r662summary .r662-cite'),'late summary');
await action('clear');
RadarUI.navigate('replay23');await until(()=>q('#r662tabs').hidden,'blind tools');
check(!q('#r662body').offsetHeight&&!q('#r662question').value&&!q('#s51ask').value,'foreign inputs');
RadarUI.navigate('home');await until(()=>!q('#r662tabs').hidden);
await click('[data-g51=min]');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await click('#s51launch');await action('paper');
await until(()=>q('[data-r662=useplan]'));
check(pane().includes('独立设置')&&!(await status()).task,'authority survived mode change');
sec();await shot('live');
await action('useplan');
await until(()=>q('[data-m29=plan-login]'));
check(!(await RadarUI.call('model29',{purpose:'cloud50'})).enabled,'trading model auto-enabled');
check(!errors.length,errors.join(' | '));
"""


if __name__ == "__main__":
    routes = Routes()
    pause_observed = Event()
    desks = []
    messages = [
        raw("quote", dict(codes=SYMBOLS)),
        raw("strategy", STRATEGY),
        raw("backtest", dict(codes=SYMBOLS, rule="draft", sessions=60)),
        raw("finish", conclusion("回测期末权益为 108508.77元。", "E3")),
    ]

    def configure(win):
        desk = win.bridge.plus.desks[providers]
        agent = win.bridge.plus.desks[research_agent]
        desks.append(agent)
        control = agent.control

        def observe(action):
            state = control(action)
            if action == "pause":
                pause_observed.set()
            return state

        agent.control = observe
        plan = desk.access.plan = connected()
        desk.request(
            "saveModel29",
            dict(
                provider="chatgpt", model=MODEL, session=plan.id, enabled=True, cloud=True, consent=True
            ),
        )

    def submissions():
        # A pause during TLS can leave an empty connection in the fixture.
        # Only a posted request consumes an answer in this synthetic conversation.
        return sum(bool(buf) for _, buf in routes.sent)

    def response(host, data):
        assert host == "api.openai.com" and data.startswith(b"POST /v1/responses ")
        index = submissions() - 1
        if index == 0:
            # Resume may already have cleared the worker's current pause flag.
            assert pause_observed.wait(9)
        if index >= 4:
            token = desks[0].b.jobs.get(research_agent.JOB)
            if token:
                token.wait(3)
        return http(stream(messages[index % 4]))

    routes.hook = response
    with (
        routes.stub(),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("public network")),
        patch("radar.ai.transport.chat", side_effect=AssertionError("API fallback")) as fallback,
    ):
        run("agent662", SCRIPT, offline_libraries, configure)
        fallback.assert_not_called()
        assert 4 <= submissions() <= 5
