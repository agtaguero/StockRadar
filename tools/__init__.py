"""Offline benchmarks and long-running simulations. Launch one module per process.

The six soak scenarios cover distinct paths. Choose the matching entry point.

python -m tools.soak_quant47          Local models and reference portfolios at the 50-symbol limit.
python -m tools.soak_cloud50          Five simulated desk sessions with a deterministic provider.
python -m tools.soak_ledger50         Independent fee, FIFO lot and rejected-order calculations.
python -m tools.soak_desktop50        Qt event loop and worker lifecycle across trading sessions.
python -m tools.soak_transport50      Loopback TLS, slow replies, rate limits and partial exits.
python -m tools.soak_subscription662  Subscription refresh, SSE receipts and daily settlement.

See each module for replay options. Desktop runs can take several hours at real time.
"""
