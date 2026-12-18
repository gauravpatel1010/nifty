import asyncio
from collections import deque
import tempfile
import unittest
import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from app import config
from app.automation import Automation, TrendSignal, SPOT
from app.candles import CandleBuilder
from app.paper_exec import PaperExecution, IST

class ReportTests(unittest.TestCase):
    def test_daily_excel_schedule_and_exit_update(self):
        from app.reports import DailyReports
        from unittest.mock import Mock
        from zipfile import ZipFile
        from xml.etree import ElementTree
        account = {'equity': 500000, 'position': None, 'closed_trades': []}
        engine = Mock()
        engine.snapshot.return_value = {'account': dict(account), 'second_account': dict(account)}
        with tempfile.TemporaryDirectory() as directory:
            reports = DailyReports(engine, directory)
            now = datetime(2026, 12, 16, 15, 27, tzinfo=IST)
            self.assertIsNone(reports.generate(now))
            path = reports.generate(now.replace(minute=28))
            with ZipFile(path) as book:
                for name in book.namelist():
                    ElementTree.fromstring(book.read(name))
                self.assertIn('All positions flat', book.read('xl/worksheets/sheet1.xml').decode())
            before = path.stat().st_mtime_ns
            reports.generate(now.replace(minute=29))
            self.assertEqual(before, path.stat().st_mtime_ns)
            engine.snapshot.return_value['account']['position'] = {'instrument_key': 'CE_KEY'}
            reports.generate(now.replace(minute=30))
            with ZipFile(path) as book:
                self.assertIn('Pending fresh quote exit', book.read('xl/worksheets/sheet1.xml').decode())
            self.assertEqual(len(list(Path(directory).glob('*.xlsx'))), 1)
            reports.generate(now.replace(day=17, minute=28))
            self.assertEqual(len(list(Path(directory).glob('*.xlsx'))), 2)


class PaperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = datetime(2026, 12, 15, 10, 0, tzinfo=IST)
        self.path = Path(self.temp.name) / 'paper.sqlite3'
        self.settings = patch.multiple(config, MODE='paper', INITIAL_CAPITAL=50000., RISK_PER_TRADE=.01,
                                       DAILY_LOSS_LIMIT=.02, MAX_DRAWDOWN=.1, MAX_TRADES_PER_DAY=3,
                                       SLIPPAGE=.5, ORDER_COST=20.)
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.paper = PaperExecution(self.path, lambda: self.now)

    def enter(self):
        return self.paper.enter_long_option('CE_KEY', 'CE', 50, 65)

    def test_breakout_requires_closed_range_and_trend(self):
        engine = Automation.__new__(Automation)
        engine.breakout_paper = PaperExecution(self.path, lambda: self.now, account_id=2)
        engine.enabled = True
        engine.events = deque()
        engine.strategy = TrendSignal()
        engine.strategy.values[15] = [100] * config.EMA_SLOW
        engine.strategy.averages[15] = (102, 100)
        engine.contracts = {'CE': {'instrument_key': 'CE_KEY', 'lot_size': 65}}
        engine.fresh = lambda key: {'ltp': 50}
        prior = [{'date': f'2026-12-15T09:{m}:00+05:30', 'high': 101, 'low': 99} for m in ('30', '35', '40')]
        bar = {'date': '2026-12-15T09:45:00+05:30', 'close': 100}
        engine.bars = {5: prior + [bar]}
        with patch.object(config, 'BREAKOUT_ADX_FILTER', False):
            engine.breakout_entry(bar)
            self.assertIsNone(engine.breakout_paper.position)
            bar['close'] = 102
            engine.breakout_entry(bar)
        self.assertEqual(engine.breakout_paper.position['strategy'], '5m trend breakout')
        self.assertIsNone(self.paper.position)

    def test_independent_strategy_accounts(self):
        second = PaperExecution(self.path, lambda: self.now, account_id=2)
        self.enter()
        result = second.enter_long_option('PE_KEY', 'PE', 50, 65, strategy='5m trend breakout')
        self.assertEqual(result['status'], 'open')
        second.on_price('PE_KEY', 60)
        self.assertEqual(self.paper.trades_today, 1)
        self.assertEqual(self.paper.equity, 50000)
        restored = PaperExecution(self.path, lambda: self.now, account_id=2)
        self.assertEqual(restored.closed[0]['strategy'], '5m trend breakout')
        self.assertEqual(PaperExecution(self.path, lambda: self.now).position['option_type'], 'CE')

    def test_entry_exit_persistence(self):
        self.assertEqual(self.enter()['status'], 'open')
        self.assertEqual(PaperExecution(self.path, lambda: self.now).position['qty'], 65)
        self.assertEqual(self.enter()['status'], 'rejected')
        result = self.paper.on_price('CE_KEY', 60)
        self.assertEqual(result['reason'], 'TARGET')
        self.assertAlmostEqual(result['net_pnl'], (59.5 - 50.5) * 65 - 40)
        restored = PaperExecution(self.path, lambda: self.now)
        self.assertIsNone(restored.position)
        self.assertEqual(len(restored.closed), 1)

    def test_risk_and_cash(self):
        self.assertEqual(self.paper.enter_long_option('CE_KEY', 'CE', 300, 65)['status'], 'rejected')
        self.enter()
        p = self.paper.position
        risk = (p['entry'] - p['stop'] + config.SLIPPAGE) * p['qty'] + 2 * config.ORDER_COST
        self.assertLessEqual(risk, 500)

    def test_limits_and_invalid_inputs(self):
        for price in (float('nan'), float('inf'), -1, 0):
            self.assertEqual(self.paper.enter_long_option('x', 'CE', price, 65)['status'], 'rejected')
        self.paper.day_pnl = -1000
        self.paper.equity = 49000
        self.assertEqual(self.enter()['reason'], 'Daily loss limit')
        self.paper.day_pnl = 0
        self.paper.equity = 44000
        self.assertEqual(self.enter()['reason'], 'Drawdown halt')
        self.paper.equity = 50000
        self.paper.trades_today = 3
        self.assertEqual(self.enter()['reason'], 'Daily trade limit')

    def test_mode_time_and_day_reset(self):
        with patch.object(config, 'MODE', 'live'):
            self.assertEqual(self.enter()['reason'], 'Paper mode lock')
        self.now = self.now.replace(hour=15)
        self.assertEqual(self.enter()['status'], 'rejected')
        self.now += timedelta(days=1)
        self.paper.trades_today, self.paper.day_pnl = 3, -1000
        self.now = self.now.replace(hour=10)
        self.assertEqual(self.enter()['status'], 'open')
        self.assertEqual(self.paper.trades_today, 1)

    def test_session_exit_and_no_fabricated_kill_fill(self):
        self.enter()
        self.assertEqual(self.paper.kill_switch()['status'], 'rejected')
        self.now = self.now.replace(hour=15, minute=27)
        self.assertEqual(self.paper.on_price('CE_KEY', 50)['status'], 'holding')
        self.now = self.now.replace(minute=28)
        self.assertEqual(self.paper.on_price('CE_KEY', 50)['reason'], 'SESSION_EXIT')

    def test_stop_and_unrealized_loss_halt(self):
        self.enter()
        self.assertEqual(self.paper.on_price('CE_KEY', 45)['reason'], 'STOP_LOSS')
        self.paper.day_pnl = -950
        self.paper.equity = 49050
        self.assertEqual(self.enter()['status'], 'rejected')

class SignalTests(unittest.TestCase):
    def test_warmup_and_bullish_crossover(self):
        signal = TrendSignal()
        def bar(price): return {'date': '2026-12-15T10:00:00+05:30', 'close': price}
        for i in range(21): signal.add(15, bar(100 + i))
        for i in range(30): self.assertIsNone(signal.add(5, bar(100 - i)))
        outputs = [signal.add(5, bar(75 + i * 2)) for i in range(30)]
        self.assertIn('CE', outputs)
        self.assertEqual(outputs.count('CE'), 1)

    def test_bearish_and_new_session(self):
        signal = TrendSignal()
        def bar(price): return {'date': '2026-12-15T10:00:00+05:30', 'close': price}
        for i in range(21): signal.add(15, bar(150 - i))
        for i in range(30): signal.add(5, bar(100 + i))
        self.assertIn('PE', [signal.add(5, bar(125 - i * 2)) for i in range(30)])
        self.assertIsNone(signal.add(5, {'date': '2026-12-16T09:20:00+05:30', 'close': 150}))
        self.assertEqual(len(signal.values[15]), 21)

    def test_candles_ignore_out_of_order(self):
        builder = CandleBuilder(5)
        ts = datetime(2026, 12, 15, 10, 0, tzinfo=IST)
        builder.add_tick(SPOT, 100, ts)
        bars = builder.add_tick(SPOT, 101, ts + timedelta(minutes=5))
        self.assertEqual(len(bars), 1)
        self.assertEqual(builder.add_tick(SPOT, 999, ts), [])
        self.assertEqual(len(builder.current), 1)

class FeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_quotes_cannot_enter_or_close(self):
        real_client = httpx.AsyncClient
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            await engine.on_tick({'instrument_key': SPOT, 'ltp': 25000., 'exchange_ts_ms': 1000})
            self.assertIsNone(engine.fresh(SPOT))
            self.assertEqual(len(engine.bars[5]), 0)
            engine.paper.position = {'instrument_key': 'option'}
            self.assertEqual(engine.close_position()['status'], 'rejected')
            self.assertIsNotNone(engine.paper.position)
            self.assertFalse(engine.enabled)

    async def test_full_signal_to_order_pipeline(self):
        """Spot ticks -> 5m close -> EMA5/13 cross -> signal -> fresh CE quote -> paper fill."""
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            engine.enabled = True
            engine.contracts = {'CE': {'instrument_key': 'CEK', 'lot_size': 65, 'strike_price': 25800}}
            engine.paper.clock = lambda: datetime(2026, 12, 15, 10, 30, tzinfo=IST)
            engine.fresh = lambda key: engine.quotes.get(key)
            # Seed: EMA5 fast below slow, 15m uptrend (fast > slow), warmup met
            engine.strategy.averages[5] = (90., 100.)
            engine.strategy.averages[15] = (110., 100.)
            engine.strategy.values[5] = [100.] * config.EMA_SLOW
            engine.strategy.values[15] = [100.] * config.EMA_SLOW
            t0 = datetime(2026, 12, 14, 10, 0, tzinfo=IST)
            ms = lambda m: int(t0.timestamp() * 1000) + m * 60000
            now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
            engine.quotes['CEK'] = {'ltp': 50., 'exchange_ts_ms': now_ms}
            await engine.on_tick({'instrument_key': SPOT, 'ltp': 100., 'exchange_ts_ms': ms(0)})
            await engine.on_tick({'instrument_key': SPOT, 'ltp': 160., 'exchange_ts_ms': ms(1)})
            await engine.on_tick({'instrument_key': SPOT, 'ltp': 150., 'exchange_ts_ms': ms(6)})
            self.assertIsNotNone(engine.paper.position)
            self.assertEqual(engine.paper.position['instrument_key'], 'CEK')
            statuses = [e['status'] for e in engine.events]
            self.assertIn('signal', statuses)
            self.assertIn('open', statuses)
            self.assertEqual(engine.snapshot()['account']['position']['option_type'], 'CE')

    async def test_bars_persist_across_engine_restarts(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                e1 = Automation()
                ts = int(datetime.now(IST).timestamp()*1000)
                e1.save_bar(5, {'instrument_key': SPOT, 'date': '2026-12-15T10:00:00+05:30',
                                'open': 100, 'high': 102, 'low': 99, 'close': 101, 'volume': 10})
                e2 = Automation()
            self.assertTrue(any(b['date'] == '2026-12-15T10:00:00+05:30' for b in e2.bars[5]))
            self.assertEqual(e1.events.__len__(), 0)

    async def test_auto_enable_on_live_tick_and_manual_override(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            tick = {'instrument_key': SPOT, 'ltp': 25000., 'exchange_ts_ms': int(datetime.now(IST).timestamp()*1000)}
            with patch.object(config, 'AUTO_ENTRIES', True):
                await engine.on_tick(dict(tick))
                self.assertTrue(engine.enabled)
                self.assertEqual(engine.events[0]['status'], 'auto_enabled')
                engine.manual_stop = True
                engine.enabled = False
                await engine.on_tick(dict(tick, exchange_ts_ms=tick['exchange_ts_ms']+1))
                self.assertFalse(engine.enabled)

    async def test_signal_event_logged_when_paused(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            engine.enabled = False
            engine.contracts = {'CE': {'instrument_key': 'CEK', 'lot_size': 65, 'strike_price': 25000},
                                'PE': {'instrument_key': 'PEK', 'lot_size': 65, 'strike_price': 25000}}
            engine.handle_signal('CE', {'date': '2026-12-15T10:05:00+05:30', 'close': 25010})
            engine.handle_signal('PE', {'date': '2026-12-15T10:10:00+05:30', 'close': 24980})
            signals = list(engine.events)
            self.assertEqual([s['signal'] for s in signals], ['PE', 'CE'])
            self.assertTrue(all(s['status'] == 'signal' and s['action'] == 'paused' for s in signals))
            self.assertEqual(signals[0]['strike'], 25000)
            self.assertIsNone(engine.paper.position)

    async def test_pair_uses_common_strike_and_current_lot(self):
        import httpx
        rows = [dict(expiry='2099-01-01', strike_price=s, instrument_type=t, instrument_key=t+str(s), lot_size=75)
                for s,t in [(25000,'CE'),(25050,'CE'),(25050,'PE')]]
        def handler(request):
            data = {'data': {'spot': {'last_price': 25001}}} if request.url.path.endswith('/ltp') else {'data': rows}
            return httpx.Response(200, json=data)
        real_client = httpx.AsyncClient
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            make_client = lambda *a, **k: real_client(transport=httpx.MockTransport(handler))
            with patch('app.automation.headers', return_value={}), patch('app.automation.httpx.AsyncClient', side_effect=make_client):
                await engine.select_contracts()
            self.assertEqual(engine.contracts['CE']['strike_price'], 25050)
            self.assertEqual(engine.contracts['PE']['lot_size'], 75)

    async def test_chain_filters_pick_liquid_strike(self):
        import httpx
        rows = [dict(expiry='2099-01-01', strike_price=s, instrument_type=t, instrument_key=t+str(s), lot_size=75)
                for s,t in [(25000,'CE'),(25000,'PE'),(25050,'CE'),(25050,'PE')]]
        def leg(key, bid, ask, oi, delta):
            return {'instrument_key': key, 'market_data': {'bid_price': bid, 'ask_price': ask, 'oi': oi},
                    'option_greeks': {'delta': delta}}
        chain = [
            {'strike_price': 25000, 'call_options': leg('CE25000', 10, 60, 99999, .5), 'put_options': leg('PE25000', 10, 11, 99999, -.5)},
            {'strike_price': 25050, 'call_options': leg('CE25050', 100, 101, 50000, .48), 'put_options': leg('PE25050', 90, 91, 50000, -.52)},
        ]
        def handler(request):
            if request.url.path.endswith('/ltp'): data = {'data': {'s': {'last_price': 25010}}}
            elif request.url.path.endswith('/chain'): data = {'data': chain}
            else: data = {'data': rows}
            return httpx.Response(200, json=data)
        real_client = httpx.AsyncClient
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            make_client = lambda *a, **k: real_client(transport=httpx.MockTransport(handler))
            with patch('app.automation.headers', return_value={}), patch('app.automation.httpx.AsyncClient', side_effect=make_client):
                await engine.select_contracts()
            self.assertEqual(engine.contracts['CE']['instrument_key'], 'CE25050')
            self.assertIn('chain-filtered', engine.selection_reason)

    async def test_history_warms_without_replaying_orders(self):
        import httpx
        now = datetime.now(IST)
        start = now - timedelta(days=2)
        candles = [[(start + timedelta(minutes=i*15)).isoformat(), 100+i, 102+i, 99+i, 101+i, 0] for i in range(30)]
        candles.append([(now + timedelta(minutes=5)).isoformat(), 999, 999, 999, 999, 0])
        def handler(request):
            return httpx.Response(200, json={'data': {'candles': list(reversed(candles))}})
        real_client = httpx.AsyncClient
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            make_client = lambda *a, **k: real_client(transport=httpx.MockTransport(handler))
            with patch('app.automation.headers', return_value={}), patch('app.automation.httpx.AsyncClient', side_effect=make_client):
                await engine.warm_history()
            self.assertEqual(len(engine.bars[15]), 30)
            self.assertEqual(len(engine.strategy.values[15]), 30)
            self.assertEqual(engine.paper.trades_today, 0)
            self.assertFalse(engine.events)
            self.assertNotEqual(engine.bars[15][-1]['close'], 999)

class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def test_dashboard_controls_and_price_injection_block(self):
        import httpx
        from app.main import app
        real_client = httpx.AsyncClient
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution', lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            with patch('app.main.engine', engine), patch('app.main.paper', engine.paper):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as client:
                    page = await client.get('/')
                    self.assertEqual(page.status_code, 200)
                    self.assertIn('PAPER ONLY', page.text)
                    state = (await client.get('/dashboard/state')).json()
                    self.assertFalse(state['enabled'])
                    self.assertNotIn('ACCESS_TOKEN', str(state))
                    self.assertEqual((await client.post('/automation/start')).status_code, 409)
                    self.assertEqual((await client.post('/automation/stop', headers={'Origin': 'https://other.invalid'})).status_code, 403)
                    result = await client.post('/paper/tick', json={'instrument_key': SPOT, 'ltp': 25000})
                    self.assertEqual(result.status_code, 409)
                    engine.quotes[SPOT] = {'ltp': 25000, 'exchange_ts_ms': int(datetime.now(IST).timestamp()*1000)}
                    self.assertTrue((await client.post('/automation/start')).json()['enabled'])
                    self.assertFalse((await client.post('/automation/stop')).json()['enabled'])


class MultiStrategyTests(unittest.TestCase):
    def test_four_independent_accounts_are_exposed_in_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch('app.automation.PaperExecution',
                       lambda **kwargs: PaperExecution(Path(temp) / 'state.db', **kwargs)):
                engine = Automation()
            state = engine.snapshot()
            self.assertEqual([a['account_id'] for a in state['strategy_accounts']], [1, 2, 3, 4])
            self.assertEqual(len(engine.accounts()), 4)
            self.assertEqual([a['strategy'] for a in state['strategy_accounts']],
                             ['EMA crossover + momentum', '5m trend breakout',
                              'Trend + Pullback', 'VWAP + EMA'])


if __name__ == '__main__':
    unittest.main()
