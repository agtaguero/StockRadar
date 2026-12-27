"""Exercise the desktop's real opening transaction, including feature setup."""

import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app import core, library_setup
from radar.portfolio import workspace

# Keep the established setup order independent of the production registry.
FEATURES = """
radar.strategy.classic_archive
radar.strategy.session_factors
radar.strategy.ranking_archive
radar.backtest.daily
radar.backtest.daily_account
radar.market.data_center
radar.market.chart_adjustments
radar.app.intraday_monitor
radar.portfolio.plans
radar.research.review_archive
radar.portfolio.journal
radar.backtest.validation
radar.strategy.rules
radar.backtest.event_study
radar.portfolio.blind_replay
radar.ai.research_chat
radar.ai.audit
radar.ai.model_comparison
radar.research.close_review
radar.ai.experiment_replay
radar.market.event_review
radar.ai.historical_trials
radar.market.fundamentals
radar.market.capital_flows
radar.strategy.strategy_drafts
radar.backtest.walk_forward
radar.backtest.run_history
radar.market.snapshots
radar.ai.providers
radar.market.minute_archive
radar.market.etfs_and_bse
radar.strategy.formulas
radar.strategy.strategy_alerts
radar.backtest.strategy_grid
radar.market.watchlist_refresh
radar.backtest.joint
radar.market.history_versions
radar.market.dataset
radar.strategy.versions
radar.market.universe_versions
radar.backtest.historical_universe
radar.market.corporate_actions
radar.workers.collector
radar.market.security_status
radar.backtest.minute
radar.portfolio.event_calendar
radar.portfolio.account
radar.strategy.forward_records
radar.ai.quant_controller
radar.portfolio.workspace
radar.workers.monitor_worker
""".split()


class LibrarySetup(unittest.TestCase):
    def test_feature_order_and_shared_transaction_on_create_and_reopen(self):
        setup = library_setup.setup
        connection = None
        calls = []

        def observe(module, method):
            original = getattr(module, method)

            def check(db):
                self.assertIs(db, connection)
                self.assertTrue(db.in_transaction)
                calls.append(f"{module.__name__}.{method}")
                return original(db)

            return patch.object(module, method, check)

        def initialize(db, *, fresh):
            nonlocal connection
            self.assertIs(fresh, expected_fresh)
            connection = db
            self.assertTrue(db.in_transaction)
            # A commit followed by a new transaction would lose this savepoint.
            db.execute("SAVEPOINT feature_order")
            setup(db, fresh=fresh)
            db.execute("RELEASE feature_order")

        with TemporaryDirectory() as folder, ExitStack() as stack:
            Path(folder, "mode").write_text("live")
            stack.enter_context(patch.object(library_setup, "setup", initialize))
            for module in library_setup._FEATURES:
                stack.enter_context(observe(module, "setup"))
            stack.enter_context(observe(workspace, "start_layout"))

            for expected_fresh in (True, False):
                calls.clear()
                expected = [f"{name}.setup" for name in FEATURES]
                if expected_fresh:
                    expected.append("radar.portfolio.workspace.start_layout")
                with self.subTest(fresh=expected_fresh), closing(core.Core(folder).db) as store:
                    self.assertFalse(store.connection.in_transaction)
                    self.assertEqual(calls, expected)
