/* Delegate desktop events once. Keep native capture for the IME, validation,
   activity tracking and library changes, before target controls can run. */
(() => {
  'use strict';
  const streams = new Map();
  const stopped = new WeakSet();

  function stop(event) {
    stopped.add(event);
    event.stopImmediatePropagation();
  }

  function stream(target, type, capture, passive) {
    const key = (capture ? 'capture.' : target === window ? 'window.' : 'document.') + type;
    if (streams.has(key)) return streams.get(key);
    const handlers = new Set(), routes = new Map();
    function dispatch(event) {
      if (capture && event.target === window) return;
      // A click can navigate synchronously. Only its originating page and shared
      // controls can handle the event. Preserve registration order within a page.
      const page = RadarUI.here?.();
      let route = routes.get(page);
      if (!route) {
        route = [...handlers].filter(h => !h.pages || h.pages.includes(page));
        routes.set(page, route);
      }
      for (const item of route) {
        if (!handlers.has(item)) continue;
        try {
          item.handle(event);
        } catch (error) {
          // A failed control must not suppress independent handlers.
          reportError(error);
        }
        if (event.cancelBubble && stopped.delete(event)) break;
      }
    }
    target.addEventListener(type, dispatch, {capture, passive});
    function subscribe(pages, handle) {
      const item = {pages, handle};
      handlers.add(item);
      routes.clear();
      return () => {
        if (!handlers.delete(item)) return;
        routes.clear();
        if (!handlers.size) {
          target.removeEventListener(type, dispatch, capture);
          streams.delete(key);
        }
      };
    }
    streams.set(key, subscribe);
    return subscribe;
  }

  function listen(pages, type, handle, options = {}) {
    const capture = options === true || !!options.capture;
    return stream(capture ? window : document, type, capture, !!options.passive)(pages, handle);
  }

  RadarUI.events = {
    stop,
    on: (type, handle, options) => listen(null, type, handle, options),
    onPage: (key, type, handle, options) => listen([].concat(key), type, handle, options),
    onWindow: (type, handle) => stream(window, type, false, false)(null, handle)
  };
})();
