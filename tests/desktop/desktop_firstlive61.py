"""The one-time choice can go straight to real quotes and is remembered in both libraries."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "firstlive61",
    r"""
await until(()=>q('.welcome41'));
await click('[data-a=firstLive61]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
check(!q('.welcome41')&&visible().includes('获取行情'),'guided to the first download');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
check(!q('.welcome41'),'choice kept');
""",
    prepare=offline_libraries,
    welcome=True,
)
